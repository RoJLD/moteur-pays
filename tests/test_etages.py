from dataclasses import replace
from pathlib import Path

import pytest

from modules.circuit.modele import Etat
from modules.dette_publique.scenarios import RACINE
from modules.etages.commande import afficher_essai, lancer_etages
from modules.etages.controles import controler
from modules.etages.essai import DEFAUT, fiche, lancer, lire_essai, membres
from modules.etages.etage import Membre, additionner, couper, effort, lire, marge, marge_de_hausse, perte, relever, rendre
from modules.etages.reforme import appliquer, part_de_tva
from modules.etages.reforme import lire as lire_reforme

A = Membre("a", 100.0, 80.0, 15.0, {"dotations": 20.0, "impot": 40.0})
B = Membre("b", 50.0, 49.0, 5.0, {"dotations": 30.0, "impot": 0.0})
ESSAI = lire_essai(DEFAUT)


def test_a_cut_takes_its_share_of_one_kind_of_transfer_and_nothing_else():
    apres = couper(A, {"dotations": 0.5})
    assert apres.recettes == 90.0 and apres.recus == {"dotations": 10.0, "impot": 40.0} and apres.depenses == A.depenses
    assert perte(A, apres) == pytest.approx(0.1) and couper(A, {}) == A
    with pytest.raises(ValueError, match="no transfer called lune"):
        couper(A, {"lune": 0.1})


def test_the_rule_reads_operating_balance_then_the_principal():
    assert lire(A) == lire(couper(A, {"dotations": 0.25})) and lire(A).capital_couvert
    serre = lire(couper(A, {"dotations": 0.5}))
    assert serre.fonctionnement_couvert and not serre.capital_couvert
    assert not lire(couper(B, {"dotations": 0.1})).fonctionnement_couvert
    assert effort(A) == 0 and effort(couper(A, {"dotations": 0.5})) == 5.0


def test_the_margin_is_the_cut_that_brings_net_savings_to_zero():
    assert marge(A, ("dotations",)) == pytest.approx(0.25) and marge(A, ("dotations", "impot")) == pytest.approx(5 / 60)
    assert marge(replace(A, recus={"dotations": 0.0}), ("dotations",)) is None
    assert lire(couper(A, {"dotations": 0.25})).capital_couvert and couper(A, {"dotations": 0.25}).epargne_nette == 0


def test_members_add_up_kind_by_kind():
    tout = additionner([A, B], "tout")
    assert (tout.recettes, tout.depenses, tout.remboursement) == (150.0, 129.0, 20.0) and tout.recus["dotations"] == 50.0


def test_the_layer_names_no_country_and_no_grant():
    texte = (Path(__file__).parent.parent / "modules" / "etages" / "etage.py").read_text(encoding="utf-8").lower()
    assert not any(mot in texte for mot in ("france", "région", "region", "tva", "dotation", "etat", "état", "union", "europ"))


def test_fourteen_regions_are_read_and_their_share_of_vat_dwarfs_their_grants():
    regions = membres(ESSAI.etage)
    tout = additionner(regions, "")
    assert len(regions) == 14 and {"Bretagne", "Guadeloupe"} <= {m.nom for m in regions}
    assert tout.recettes == pytest.approx(31.4e9, rel=0.01) and tout.recus["tva"] > 10 * tout.recus["dotations"]
    assert all(m.epargne > 0 and m.remboursement > 0 for m in regions)


def test_three_checks_pass_and_the_mirror_names_what_is_not_published():
    etats = {c.nom: c.etat for c in controler(ESSAI)}
    assert etats == {"Addition": "ok", "Miroir": "partiel", "Sans baisse": "ok", "Autre membre": "ok"}


def test_a_tenth_off_grants_breaks_no_region_and_costs_overseas_ones_most():
    avant, apres = lancer(ESSAI)
    pertes = {a.nom: perte(a, b) for a, b in zip(avant, apres, strict=True)}
    # Written before the run: nobody under the rule, under 1 % in mainland France, more overseas.
    assert all(lire(m).fonctionnement_couvert and lire(m).capital_couvert for m in apres)
    outre_mer = {"Guadeloupe", "Reunion"}
    assert all((x > 0.01) == (nom in outre_mer) for nom, x in pertes.items())


def test_the_share_of_vat_is_the_lever_that_would_break_the_rule():
    marges = {m.nom: marge(m, ("tva",)) for m in membres(ESSAI.etage)}
    assert min(marges, key=marges.get) == "Hauts De France" and marges["Hauts De France"] < 0.1
    assert all(marge(m, ("dotations",)) > 0.5 for m in membres(ESSAI.etage))


def test_a_scenario_needs_its_hypothesis_a_known_level_and_transfers_of_its_own(tmp_path):
    texte = DEFAUT.read_text(encoding="utf-8")
    for avant, apres, message in (
        ('etage = "fr/etages/regions"', 'etage = "fr/etages/lune"', "no level described"),
        ("dotations = 10.0", "lune = 10.0", "no transfer called lune"),
        ("dotations = 10.0", "dotations = 110.0", "between 0 and 100"),
        ('hypothese = "Si', 'hypothese = ""  # "Si', "write the hypothesis"),
    ):
        faux = tmp_path / "faux.toml"
        faux.write_text(texte.replace(avant, apres, 1), encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            lire_essai(faux)


PAYS = Membre("p", 480.0, 500.0, 0.0, {}, {"quote": 10.0, "droits": 2.0}, 1000.0)


def test_a_rise_adds_its_share_of_one_kind_of_payment_to_spending():
    apres = relever(PAYS, {"quote": 0.5})
    assert apres.depenses == 505.0 and apres.verses == {"quote": 15.0, "droits": 2.0} and apres.recettes == PAYS.recettes
    assert relever(PAYS, {}) == PAYS
    with pytest.raises(ValueError, match="no payment called lune"):
        relever(PAYS, {"lune": 0.1})


def test_a_rule_that_allows_a_deficit_is_read_against_the_member_s_size():
    # A deficit of 2 % of its size, 3 % allowed: 10 more of spending is the edge, which is the whole of the quota again.
    assert lire(PAYS, 0.03).fonctionnement_couvert and not lire(PAYS).fonctionnement_couvert
    assert marge_de_hausse(PAYS, ("quote",), 0.03) == pytest.approx(1.0)
    assert lire(relever(PAYS, {"quote": 1.0}), 0.03).fonctionnement_couvert
    assert not lire(relever(PAYS, {"quote": 1.01}), 0.03).fonctionnement_couvert
    assert effort(relever(PAYS, {"quote": 2.0}), 0.03) == pytest.approx(10.0)


def test_a_tenth_off_the_share_of_vat_breaks_one_region_and_more_than_a_quarter_of_departments():
    for nom, non_couverts, deficits in (("tva-moins-10", 1, 0), ("departements-tva-moins-10", 28, 1)):
        _, apres = lancer(lire_essai(DEFAUT.parent / f"{nom}.toml"))
        lectures = [lire(m) for m in apres]
        assert sum(not x.capital_couvert for x in lectures) == non_couverts
        assert sum(not x.fonctionnement_couvert for x in lectures) == deficits
    assert len(apres) == 95 and 28 / 95 > 0.25  # written before the run: more than a quarter, fewer than five in deficit


def test_the_union_s_members_pay_what_its_budget_publishes_and_three_have_an_engine():
    essai = lire_essai(DEFAUT.parent / "ue-ressource-rnb-plus-10.toml")
    avant, apres = lancer(essai)
    assert len(avant) == 27 and [m.nom for m in avant if m.taille] == ["Allemagne", "France", "Italie"]
    assert {c.nom: c.etat for c in controler(essai)} == {
        "Addition": "ok", "Miroir": "partiel", "Sans baisse": "ok", "Autre membre": "partiel",
    }  # fmt: skip
    cout = {a.nom: (b.depenses - a.depenses) / a.taille for a, b in zip(avant, apres, strict=True) if a.taille}
    # Written before the run: 0.06 to 0.08 point of GDP each, within 0.01 of each other.
    assert all(0.0006 < x < 0.0008 for x in cout.values()) and max(cout.values()) - min(cout.values()) < 0.0001
    italie = next(m for m in avant if m.nom == "Italie")
    assert lire(next(m for m in apres if m.nom == "Italie"), 0.03).fonctionnement_couvert  # written before: it stays under 3 %
    assert 0.1 < marge_de_hausse(italie, ("rnb",), 0.03) < 0.2  # written before: more than 50 %. It did not hold.


def test_what_a_cut_saves_goes_back_through_one_payment_and_nobody_else_s_money_moves():
    a = Membre("a", 100.0, 100.0, 0.0, {"aide": 30.0}, {"part": 10.0})
    b = Membre("b", 100.0, 100.0, 0.0, {"aide": 10.0}, {"part": 30.0})
    rendu = rendre([a, b], {"aide": 0.1}, "part")
    assert rendu == {"part": pytest.approx(-0.1)}
    apres = [relever(couper(m, {"aide": 0.1}), rendu) for m in (a, b)]
    assert [m.net - n.net for m, n in zip(apres, (a, b), strict=True)] == pytest.approx([-2.0, 2.0])
    with pytest.raises(ValueError, match="nobody pays autre"):
        rendre([replace(a, verses={"autre": 0.0})], {"aide": 0.1}, "autre")


def test_the_union_spending_less_and_handing_it_back_moves_money_between_members_only():
    essai = lire_essai(DEFAUT.parent / "ue-depenses-moins-10.toml")
    avant, apres = lancer(essai)
    ecarts = {a.nom: (b.net - a.net) / 1e6 for a, b in zip(avant, apres, strict=True)}
    assert len(avant) == 27 and all(m.recus["depenses"] > 0 and m.reperes["gni"] > 0 for m in avant)
    assert sum(ecarts.values()) == pytest.approx(0.0, abs=1e-3)
    assert sum(x > 0 for x in ecarts.values()) == 10
    assert max(ecarts, key=ecarts.get) == "Allemagne" and min(ecarts, key=ecarts.get) == "Belgique"
    parts = {a.nom: ecarts[a.nom] * 1e6 / a.reperes["gni"] for a in avant}
    assert sorted(parts, key=parts.get)[:3] == ["Luxembourg", "Lettonie", "Lituanie"]
    assert all(b.recus["relance"] == a.recus["relance"] for a, b in zip(avant, apres, strict=True))


def test_a_scenario_hands_back_only_through_a_payment_it_does_not_raise(tmp_path):
    texte = (DEFAUT.parent / "ue-depenses-moins-10.toml").read_text(encoding="utf-8")
    inconnu = texte.replace('rendu = "rnb"', 'rendu = "impot"')
    releve = texte.replace("[baisse]", "[hausse]\nrnb = 1.0\n\n[baisse]")
    for faux in (inconnu, releve):
        chemin = tmp_path / "s.toml"
        chemin.write_text(faux, encoding="utf-8")
        with pytest.raises(ValueError, match="rendu"):
            lire_essai(chemin)


def test_fifty_states_are_read_and_welfare_is_two_thirds_of_what_the_federal_government_hands_them():
    etats = membres("us/etages/etats")
    tout = additionner(etats, "tout")
    assert len(etats) == 50 and all(m.taille > 0 and m.remboursement == 0 for m in etats)
    assert sum(tout.recus.values()) / tout.recettes == pytest.approx(0.36, abs=0.005)
    assert tout.recus["aide_sociale"] / sum(tout.recus.values()) == pytest.approx(0.65, abs=0.005)


def test_a_tenth_off_welfare_transfers_costs_arizona_most_and_wyoming_least():
    avant, apres = lancer(lire_essai(DEFAUT.parent / "us-aide-sociale-moins-10.toml"))
    pertes = {a.nom: perte(a, b) for a, b in zip(avant, apres, strict=True)}
    assert max(pertes, key=pertes.get) == "Arizona" and min(pertes, key=pertes.get) == "Wyoming"
    assert perte(additionner(avant, "t"), additionner(apres, "t")) == pytest.approx(0.0236, abs=0.0001)
    assert [m.nom for m in avant if not lire(m).fonctionnement_couvert] == ["California", "New Hampshire"]
    assert sum(not lire(m).fonctionnement_couvert for m in apres) == 5


def test_the_states_check_says_where_two_files_of_the_same_survey_disagree():
    par_nom = {c.nom: c for c in controler(lire_essai(DEFAUT.parent / "us-aide-sociale-moins-10.toml"))}
    assert par_nom["Addition"].etat == "echec" and "California ; reçus, Idaho" in par_nom["Addition"].lignes[0].note
    assert par_nom["Sans baisse"].etat == "ok" and par_nom["Miroir"].etat == "partiel"


def test_a_level_that_repays_nothing_prints_no_column_for_principal(capsys):
    afficher_essai(lire_essai(DEFAUT.parent / "us-aide-sociale-moins-10.toml"))
    sortie = capsys.readouterr().out
    assert "capital" not in sortie.split("Règle lue")[0] and "en % du PIB" in sortie and "Census Bureau" in sortie


def test_local_governments_are_read_by_kind_from_files_alone_and_add_up_to_the_file_s_own_total():
    from packs.etages_par_fiche import ecarts_au_total

    tailles = {k: len(membres(f"us/etages/{k}")) for k in ("collectivites", "comtes", "villes", "districts_scolaires")}
    assert tailles == {"collectivites": 51, "comtes": 48, "villes": 51, "districts_scolaires": 45}
    for k in tailles:
        assert max(abs(v) for v in ecarts_au_total(f"us/etages/{k}").values()) <= 1000
    districts = additionner(membres("us/etages/districts_scolaires"), "tout")
    assert districts.recus["etat"] / districts.recettes == pytest.approx(0.55, abs=0.005)
    assert "Hawaii" not in {m.nom for m in membres("us/etages/districts_scolaires")}


def test_a_tenth_off_state_aid_costs_school_districts_twice_what_it_costs_counties():
    pertes = {}
    for nom in ("us-districts-scolaires-etat-moins-10", "us-comtes-etat-moins-10"):
        avant, apres = lancer(lire_essai(DEFAUT.parent / f"{nom}.toml"))
        pertes[nom] = perte(additionner(avant, "t"), additionner(apres, "t"))
        if "districts" in nom:
            par_etat = {a.nom: perte(a, b) for a, b in zip(avant, apres, strict=True)}
            assert max(par_etat, key=par_etat.get) == "Vermont" and min(par_etat, key=par_etat.get) == "Rhode Island"
            assert [sum(not lire(m).fonctionnement_couvert for m in x) for x in (avant, apres)] == [7, 10]
    assert pertes == pytest.approx({"us-districts-scolaires-etat-moins-10": 0.0550, "us-comtes-etat-moins-10": 0.0262}, abs=1e-4)


def test_the_mirror_sets_what_states_say_they_pay_school_districts_against_what_districts_say_they_get():
    par_nom = {c.nom: c for c in controler(lire_essai(DEFAUT.parent / "us-districts-scolaires-etat-moins-10.toml"))}
    assert par_nom["Miroir"].etat == "echec" and "7 membres sur 45" in par_nom["Miroir"].lignes[0].obtenu
    assert "Nevada" in par_nom["Miroir"].lignes[0].note
    assert [par_nom[k].etat for k in ("Addition", "Sans baisse", "Autre membre")] == ["ok", "ok", "ok"]
    comtes = {c.nom: c for c in controler(lire_essai(DEFAUT.parent / "us-comtes-etat-moins-10.toml"))}
    assert comtes["Miroir"].etat == "partiel" and "cette sorte de collectivité" in comtes["Miroir"].lignes[0].note


CHAINE = DEFAUT.parent.parent / "chaines" / "us-aide-sociale-descend.toml"


def test_what_is_lost_at_the_top_is_what_all_levels_bear_once_it_has_come_down():
    from modules.etages.chaine import lancer_chaine, lire_chaine

    etats = lancer_chaine(lire_chaine(CHAINE))
    haut, districts, comtes = (etats[f"us/etages/{k}"] for k in ("etats", "districts_scolaires", "comtes"))
    assert sum(haut.recu_en_moins.values()) == pytest.approx(sum(sum(e.garde.values()) for e in etats.values()))
    assert haut.garde["Hawaii"] == pytest.approx(0.8 * haut.recu_en_moins["Hawaii"])  # no school districts: it keeps that half
    assert haut.garde["Wyoming"] == pytest.approx(0.3 * haut.recu_en_moins["Wyoming"])
    pertes = [sum(e.garde.values()) / sum(m.recettes for m in e.avant) for e in (districts, comtes)]
    assert pertes == pytest.approx([0.0451, 0.0250], abs=1e-4)
    par_etat = {a.nom: districts.garde[a.nom] / a.recettes for a in districts.avant}
    assert max(par_etat, key=par_etat.get) == "Tennessee" and par_etat["Arizona"] == pytest.approx(0.088, abs=0.001)
    assert all(b.recus["etat"] >= 0 for b in districts.apres) and sum(b.recus["etat"] < 1 for b in districts.apres) == 3


def test_a_chain_s_checks_judge_the_calculation_and_name_what_files_cannot_link():
    from modules.etages.chaine import controler_chaine, lire_chaine

    par_nom = {c.nom: c for c in controler_chaine(lire_chaine(CHAINE))}
    assert [par_nom[k].etat for k in ("Conservation", "Parts à zéro", "Plancher")] == ["ok", "ok", "ok"]
    assert par_nom["Liens"].etat == "partiel" and "Hawaii" in par_nom["Liens"].lignes[0].note


def test_a_chain_refuses_a_level_that_does_not_hang_from_the_one_above_and_shares_over_the_whole_loss(tmp_path):
    from modules.etages.chaine import est_chaine, lire_chaine

    texte = CHAINE.read_text(encoding="utf-8")
    assert est_chaine(CHAINE) and not est_chaine(DEFAUT)
    faux = {
        "does not say it hangs": texte.replace('vers = "us/etages/comtes"', 'vers = "fr/etages/regions"'),
        "between 0 and 100": texte.replace("part = 50.0", "part = 90.0"),
        "before anything has come down": texte.replace(
            'de = "us/etages/etats"\nvers = "us/etages/comtes"', 'de = "us/etages/villes"\nvers = "us/etages/comtes"'
        ),
        "reached twice": texte.replace('vers = "us/etages/comtes"', 'vers = "us/etages/districts_scolaires"'),
    }
    for message, contenu in faux.items():
        chemin = tmp_path / "c.toml"
        chemin.write_text(contenu, encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            lire_chaine(chemin)


def test_the_chain_prints_every_level_top_first(capsys):
    from modules.etages.chaine import lire_chaine
    from modules.etages.commande import afficher_chaine

    afficher_chaine(lire_chaine(CHAINE))
    sortie = capsys.readouterr().out
    assert sortie.index("États des États-Unis, comptes") < sortie.index("Districts scolaires des États-Unis, par État, comptes")
    assert "50 % vers Districts scolaires" in sortie and "dernier niveau de la chaîne" in sortie


def test_a_loss_passed_on_in_proportion_mends_tennessee_and_not_states_whose_schools_belong_to_towns():
    from modules.etages.chaine import controler_chaine, lancer_chaine, lire_chaine

    chaine = lire_chaine(CHAINE.with_name("us-aide-sociale-descend-en-proportion.toml"))
    etats = lancer_chaine(chaine)
    haut, districts, comtes = (etats[f"us/etages/{k}"] for k in ("etats", "districts_scolaires", "comtes"))
    assert all(haut.garde[n] == pytest.approx(0.3 * haut.recu_en_moins[n]) for n in ("Hawaii", "Wyoming", "Tennessee"))
    pertes = {a.nom: districts.garde[a.nom] / a.recettes for a in districts.avant}
    assert pertes["Tennessee"] == pytest.approx(0.080, abs=0.001) and pertes["Connecticut"] == pytest.approx(0.389, abs=0.001)
    assert [b.nom for b in districts.apres if b.recus["etat"] < 1] == ["Connecticut", "Rhode Island"]
    # Within a state, districts and counties lose the same share of what the state hands them.
    parts = [{a.nom: e.garde[a.nom] / a.recus["etat"] for a in e.avant if a.recus["etat"]} for e in (districts, comtes)]
    assert parts[0]["Texas"] == pytest.approx(parts[1]["Texas"])
    assert [c.etat for c in controler_chaine(chaine)][:3] == ["ok", "ok", "ok"]


def test_a_level_gives_one_share_to_split_or_a_share_to_each_step_never_both(tmp_path):
    from modules.etages.chaine import lire_chaine

    texte = CHAINE.with_name("us-aide-sociale-descend-en-proportion.toml").read_text(encoding="utf-8")
    faux = {
        "not both": texte.replace('vers = "us/etages/comtes"', 'vers = "us/etages/comtes"\npart = 10.0'),
        "nothing comes down from": texte.replace('[repartit."us/etages/etats"]', '[repartit."us/etages/villes"]'),
    }
    for message, contenu in faux.items():
        chemin = tmp_path / "c.toml"
        chemin.write_text(contenu, encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            lire_chaine(chemin)


def test_with_cities_and_townships_in_the_chain_no_state_takes_everything_off_its_school_districts():
    from modules.etages.chaine import lancer_chaine, lire_chaine

    etats = lancer_chaine(lire_chaine(CHAINE.with_name("us-aide-sociale-descend-quatre-sortes.toml")))
    assert len(etats) == 5 and len(etats["us/etages/communes"].avant) == 20
    districts = etats["us/etages/districts_scolaires"]
    pertes = {a.nom: districts.garde[a.nom] / a.recettes for a in districts.avant}
    assert max(pertes, key=pertes.get) == "New Mexico" and max(pertes.values()) < 0.12
    assert pertes["Connecticut"] == pytest.approx(0.042, abs=0.001)
    assert all(b.recus["etat"] > 0 for e in etats.values() for a, b in zip(e.avant, e.apres, strict=True) if a.recus.get("etat"))
    assert sum(sum(e.garde.values()) for e in etats.values()) == pytest.approx(
        sum(etats["us/etages/etats"].recu_en_moins.values())
    )


def test_a_level_described_by_its_file_alone_is_read_with_no_code_of_its_own():
    from packs import etages_par_fiche

    assert fiche("us/etages/districts_speciaux")["lecteur"] == "packs.etages_par_fiche"
    speciaux = membres("us/etages/districts_speciaux")
    assert len(speciaux) == 51 and all(m.recettes > 0 for m in speciaux)
    assert max(abs(v) for v in etages_par_fiche.ecarts_au_total("us/etages/districts_speciaux").values()) <= 1000
    assert not hasattr(__import__("packs.us.etages", fromlist=["x"]), "miroir")


def test_the_file_driven_reader_reads_fixed_width_and_csv_alike(monkeypatch):
    from packs import etages_par_fiche as lecteur

    fixe = {"format": "largeur_fixe", "colonnes": {"membre": [1, 2], "groupe": [3, 3], "code": [5, 7], "montant": [9, 20]}}
    virgules = {"format": "csv", "colonnes": {"membre": "qui", "groupe": "g", "code": "c", "montant": "m"}}
    textes = {"largeur_fixe": "016 T01          120\n", "csv": "qui,g,c,m\n01,6,T01,120\n"}
    for lecture in (fixe, virgules):
        monkeypatch.setattr(lecteur, "_texte", lambda x: textes.get(x["format"], ""))
        assert lecteur._lignes(lecture) == [{"membre": "01", "groupe": "6", "code": "T01", "montant": "120"}]
    with pytest.raises(ValueError, match="unknown format"):
        lecteur._lignes(fixe | {"format": "xlsx"})
    e = {"formules": {"recettes": ["T[0-9][0-9]"], "hors": ["?9[0-4]"]}}
    assert lecteur._compte(e, "T01", ["T[0-9][0-9]"]) and not lecteur._compte(e, "T91", ["T[0-9][0-9]"])


def test_a_chain_comes_down_from_the_union_through_france_to_its_regions_and_departments():
    from modules.etages.chaine import controler_chaine, lancer_chaine, lire_chaine

    chaine = lire_chaine(CHAINE.with_name("ue-france-collectivites.toml"))
    etats = lancer_chaine(chaine)
    haut, regions, departements = (etats[k] for k in ("monde/etages/ue", "fr/etages/regions", "fr/etages/departements"))
    assert haut.garde["France"] == pytest.approx(0.3 * haut.recu_en_moins["France"])
    assert haut.garde["Allemagne"] == haut.recu_en_moins["Allemagne"]  # nothing hangs from it in the chain
    pertes = [sum(e.garde.values()) / sum(m.recettes for m in e.avant) for e in (regions, departements)]
    assert pertes == pytest.approx([0.0175, 0.0125], abs=1e-4)
    # Within one parent, every member and every kind of money loses the same share of what the parent hands.
    parts = {b.recus[k] / a.recus[k] for a, b in zip(regions.avant, regions.apres, strict=True) for k in a.recus if a.recus[k]}
    assert max(parts) == pytest.approx(min(parts))
    assert [sum(not lire(m).capital_couvert for m in x) for x in (departements.avant, departements.apres)] == [10, 18]
    assert all(lire(m).capital_couvert for m in regions.apres)
    assert [c.etat for c in controler_chaine(chaine)][:3] == ["ok", "ok", "ok"]


def test_communes_and_their_groupings_join_the_french_chain_as_members_added_up_by_department():
    from modules.etages.chaine import controler_chaine, lancer_chaine, lire_chaine
    from packs.fr.etages import ecarts_au_total

    chaine = lire_chaine(CHAINE.with_name("ue-france-quatre-niveaux.toml"))
    etats = lancer_chaine(chaine)
    bas = [etats[f"fr/etages/{k}"] for k in ("regions", "departements", "communes", "groupements")]
    assert [len(e.avant) for e in bas] == [14, 95, 101, 101]
    # Four levels share what the State passes on, so each loses less than when two did.
    assert sum(sum(e.garde.values()) for e in bas) == pytest.approx(0.7 * etats["monde/etages/ue"].recu_en_moins["France"])
    pertes = [sum(e.garde.values()) / sum(m.recettes for m in e.avant) for e in bas]
    assert pertes == pytest.approx([0.0094, 0.0067, 0.0029, 0.0071], abs=1e-4)
    assert [sum(not lire(m).capital_couvert for m in e.apres) for e in bas] == [0, 13, 0, 1]
    # Members added up by department add up to the total `packs/fr/local` froze for their kind, account by account.
    assert all(max(abs(v) for v in ecarts_au_total(k).values()) < 1 for k in ("communes", "groupements"))
    assert [c.etat for c in controler_chaine(chaine)][:3] == ["ok", "ok", "ok"]


def test_a_link_names_transfers_the_level_has(tmp_path, monkeypatch):
    from modules.etages import chaine

    monkeypatch.setattr(
        chaine, "fiche", lambda etage: {"transferts": {"a": []}, "liens": {"haut": {"sorte": "b", "parent": "X"}}}
    )
    with pytest.raises(ValueError, match="transfers the level does not have"):
        chaine.lien("haut", "bas")


def test_french_accounts_are_added_up_from_the_chart_s_rules_named_in_the_level_s_file():
    from packs.etages_par_fiche import membres_par_plan

    assert "plan" in fiche("fr/etages/regions") and fiche("fr/etages/regions")["plan"]["regles"] == "fr/local/comptes.toml"
    assert membres_par_plan("fr/etages/regions") == membres("fr/etages/regions")
    assert not hasattr(__import__("packs.fr.etages", fromlist=["x"]), "_flux")


def test_what_groupings_take_back_from_communes_is_capped_by_the_solidarity_grant_they_pay():
    from modules.etages.chaine import controler_chaine, lancer_chaine, lire_chaine

    chaine = lire_chaine(CHAINE.with_name("fr-groupements-communes.toml"))
    groupements, communes = lancer_chaine(chaine).values()
    perdu, repris = sum(groupements.recu_en_moins.values()), sum(communes.garde.values())
    assert perdu == pytest.approx(936.4e6, rel=1e-3) and repris == pytest.approx(343.0e6, rel=1e-3)
    assert sum(groupements.garde.values()) + repris == pytest.approx(perdu)
    for a, b in zip(communes.avant, communes.apres, strict=True):
        avant, apres = a.voisins["fr/etages/groupements"], b.voisins["fr/etages/groupements"]
        assert apres["solidarite"] >= min(0.0, avant["solidarite"]) - 1e-6
        assert {k: v for k, v in apres.items() if k != "solidarite"} == {k: v for k, v in avant.items() if k != "solidarite"}
        assert (
            a.recettes - b.recettes == pytest.approx(avant["solidarite"] - apres["solidarite"], abs=0.01) and a.recus == b.recus
        )
    assert [c.etat for c in controler_chaine(chaine)] == ["ok", "ok", "ok", "ok", "echec"]


def test_groupings_and_communes_agree_on_compensation_once_the_metropolis_of_lyon_is_counted():
    from packs.etages_par_fiche import miroir_voisins
    from packs.fr.local import DOSSIER

    paires = miroir_voisins("fr/etages/communes", "fr/etages/groupements")["compensation"]
    paye, recu = (sum(x[i] for x in paires.values()) for i in (0, 1))
    lyon = sum(float(x["d"]) for x in DOSSIER.lire_table("balances") if x["categ"] == "ML" and x["compte"] == "739211")
    assert recu - paye > 200e6 and recu - paye == pytest.approx(lyon, abs=1e6)


def test_a_link_on_another_level_s_money_names_kinds_that_are_current():
    from modules.etages import chaine

    e = {"transferts": {}, "voisins": {"haut": {"a": {"courant": False}}}, "liens": {"haut": {"sorte": "a", "parent": "X"}}}
    with pytest.MonkeyPatch.context() as m, pytest.raises(ValueError, match="transfers the level does not have"):
        m.setattr(chaine, "fiche", lambda etage: e)
        chaine.lien("haut", "bas")


@pytest.fixture(scope="module")
def un_a_un():
    from modules.etages.chaine import lancer_chaine, lire_chaine

    return tuple(lancer_chaine(lire_chaine(CHAINE.with_name("fr-groupements-communes-un-a-un.toml"))).values())


def test_a_grouping_without_a_solidarity_grant_keeps_its_whole_loss_and_villages_bear_the_most(un_a_un):
    groupements, communes = un_a_un
    perdu, repris = sum(groupements.recu_en_moins.values()), sum(communes.garde.values())
    assert perdu == pytest.approx(984.3e6, rel=1e-3) and repris == pytest.approx(263.0e6, rel=1e-3)
    assert sum(groupements.garde.values()) + repris == pytest.approx(perdu)
    verse: dict[str, float] = {}
    for m in communes.avant:
        verse[m.cle] = verse.get(m.cle, 0) + m.voisins["fr/etages/groupements_un_a_un"]["solidarite"]
    sans = [m for m in groupements.avant if verse.get(m.cle, 0) <= 0]
    assert len(sans) == 944
    assert all(groupements.garde[m.nom] == pytest.approx(groupements.recu_en_moins[m.nom], abs=1) for m in sans)
    assert sum(communes.garde[m.nom] > 0.02 * m.recettes for m in communes.avant) == 896


def test_one_by_one_greater_paris_and_lyon_pay_what_their_communes_receive():
    from packs.fr.un_a_un import miroir_voisins

    paires = miroir_voisins("communes_une_a_une", "fr/etages/groupements_un_a_un")["compensation"]
    for nom, millions in (("Metropole Du Grand Paris", 3371.7), ("Met De Lyon", 213.0)):
        paye, recu = paires[nom]
        assert paye == pytest.approx(millions * 1e6, rel=1e-3) and recu == pytest.approx(paye, rel=1e-3)


def test_communes_overseas_carry_the_codes_of_the_national_statistics_office():
    from packs.fr.un_a_un import _insee, dossier

    noms = {x["code"]: x["nom"] for x in dossier("communes_une_a_une").lire_table("membres")}
    assert noms["97302"] == "Cayenne" and noms["97209"] == "Fort-De-France"
    assert _insee("102", "302") == "97302" and _insee("103", "209") == "97209"


def test_a_level_with_thousands_of_members_prints_only_the_hardest_hit(capsys):
    from modules.etages.commande import lancer_etages

    assert fiche("fr/etages/groupements_un_a_un")["montrer"] == 15
    lancer_etages([str(CHAINE.with_name("fr-groupements-communes-un-a-un.toml"))])
    assert len(capsys.readouterr().out.splitlines()) < 120


def test_a_share_of_vat_follows_the_tax_a_year_later():
    etats = [Etat(), Etat(consommation=-1.0, prix_consommation=2.0, prix_tva=2.0), Etat(consommation=-1.0)]
    lu = part_de_tva((2027, 2028, 2029), (-0.7, -0.7, -0.7), etats, 7.0)
    assert [(round(x.mesure, 9), x.achats) for x in lu] == [(0.0, 0.0), (10.0, 0.0), (10.0, -1.0)]


def test_a_rise_of_vat_adds_to_every_level_what_it_adds_to_its_share():
    _, recettes, etages = lire_reforme(RACINE / "reformes" / "cotisations-contre-tva.toml")
    assert len(etages) == 4 and 10 < recettes[-1].total < recettes[-1].mesure
    avant, apres = appliquer(etages[0], recettes[-1])
    gagne = sum(b.recettes - a.recettes for a, b in zip(avant, apres, strict=True))
    assert gagne == pytest.approx(recettes[-1].total / 100 * sum(m.recus["tva"] for m in avant))


def test_the_command_reads_a_reform_or_says_why_not(capsys, monkeypatch):
    monkeypatch.chdir(RACINE)
    assert lancer_etages(["reforme=reformes/tva-contre-prime.toml"]) == 0
    assert "Régions" in capsys.readouterr().out
    assert lancer_etages(["reforme=nulle-part.toml"]) == 2 == lancer_etages(["reforme=x", "controles"])
