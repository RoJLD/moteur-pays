"""Tax accounts: returns, interest, corrections, claims, waivers. The administration's own examples are in `epreuves.py`."""

import tomllib
from datetime import date

import pytest

from lancer import main
from modules.dette_publique.scenarios import RACINE
from modules.fiscalite.commande import EXEMPLES, jouer
from modules.fiscalite.compte import Compte, flux
from modules.fiscalite.epreuves import epreuves
from modules.fiscalite.impots import IMPOTS, lire_impot
from modules.reglement import Irregularite
from socle.grand_livre import Jeu
from socle.institutions import lire_institutions

FRANCE = {"tva": "fr-tva", "is": "fr-impot-societes", "ir": "fr-impot-revenu"}
SEUL = {"couple": False, "personnes": [{"naissance": date(1988, 5, 2), "enfant": False, "salaire": 3300}]}
A, B = "Agente A", "Agent B"


def compte() -> Compte:
    return Compte("inventé", {code: lire_impot(IMPOTS / f"{f}.toml") for code, f in FRANCE.items()})


def tva(c, jour, ventes, periode="2026-01", **autres):
    return c.declarer(jour, "tva", periode, {"ventes_20": ventes} | autres)


@pytest.mark.parametrize("e", epreuves(), ids=lambda e: e.nom)
def test_the_examples_that_administrations_publish_are_found_again(e):
    assert e.tenu, f"published {e.publie}, found {e.obtenu}"


# --- Returns and payments


def test_a_tax_declared_and_paid_in_time_costs_nothing_more():
    c = compte()
    tva(c, date(2026, 2, 24), 1000)
    c.payer(date(2026, 2, 24), "tva", "2026-01", 200)
    s = c.situation("C-1", date(2027, 2, 24))
    assert (s.majorations, s.interets, s.reste) == (0, 0, 0)


def test_a_due_day_on_a_sunday_moves_to_monday():
    impot = lire_impot(IMPOTS / "fr-tva.toml")
    assert impot.a_payer("2026-04") == date(2026, 5, 25)


def test_a_tax_paid_late_bears_a_surcharge_and_interest_by_the_month():
    c = compte()
    tva(c, date(2026, 2, 20), 100000)
    c.payer(date(2026, 4, 2), "tva", "2026-01", 1000 + 80 + 20000)  # 5 %, then March and April at 0.2 % each
    s = c.situation("C-1", date(2026, 12, 31))
    assert (s.majorations, s.interets, s.reste) == (1000, 80, 0)


def test_whoever_pays_can_ask_that_the_tax_goes_first():
    restes = []
    for principal in (False, True):
        c = compte()
        tva(c, date(2026, 2, 20), 100000)
        c.payer(date(2026, 4, 2), "tva", "2026-01", 20000, principal=principal)
        restes.append(c.situation("C-1", date(2027, 4, 2)))
    assert restes[0].principal == 1080 and restes[0].interets > 80
    assert restes[1].principal == 0 and restes[1].interets == 80 and restes[1].reste == 1080


def test_a_late_return_paid_in_part_bears_the_surcharge_for_late_payment_on_everything():
    c = compte()
    tva(c, date(2026, 5, 20), 75000)
    c.payer(date(2026, 5, 20), "tva", "2026-01", 14000)
    assert c.situation("C-1", date(2026, 5, 20)).majorations == 1500
    assert c.situation("C-1", date(2026, 5, 21)).majorations == 1500 + 750


def test_a_mistake_corrected_unasked_bears_half_the_interest_if_paid_at_once():
    interets = []
    for paye in (True, False):
        c = compte()
        tva(c, date(2026, 2, 20), 1000)
        c.payer(date(2026, 2, 20), "tva", "2026-01", 200)
        tva(c, date(2026, 6, 10), 101000)
        if paye:
            c.payer(date(2026, 6, 10), "tva", "2026-01", 20000)
        interets.append(c.situation("C-2", date(2026, 6, 30)).interets)
    assert interets == [80, 160]  # March to June


def test_a_credit_is_given_back_above_a_threshold_and_carried_forward_below():
    c = compte()
    tva(c, date(2026, 2, 20), 0, tva_payee=759)
    assert c.demander_remboursement("tva", "2026-01") == 0
    tva(c, date(2026, 3, 20), 0, "2026-02", tva_payee=1, credit_reporte=759)
    assert c.demander_remboursement("tva", "2026-02") == 760
    c.rembourser(date(2026, 4, 1), "tva", "2026-02", 760, A, credit=True)
    assert c.demander_remboursement("tva", "2026-02") == 0
    with pytest.raises(Irregularite):
        c.rembourser(date(2026, 4, 2), "tva", "2026-02", 760, A, credit=True)


def test_a_small_company_pays_the_reduced_rate_first():
    impot = lire_impot(IMPOTS / "fr-impot-societes.toml")
    petite = {"benefice": 100000, "chiffre_affaires": 1e6, "capital_personnes": True}
    assert impot.calculer(petite, "2025").montant == 42500 * 0.15 + 57500 * 0.25
    assert impot.calculer(petite | {"capital_personnes": False}, "2025").montant == 25000
    grande = impot.calculer({"benefice": 1e7, "chiffre_affaires": 5e7, "capital_personnes": True}, "2025").montant
    assert grande == 2.5e6 + round(0.033 * (2.5e6 - 763000))


# --- A tax asked for by a notice


def test_an_income_tax_waits_for_its_notice_and_counts_what_was_withheld():
    c = compte()
    c.payer(date(2025, 12, 31), "ir", "2025", 1200)
    du = c.declarer(date(2026, 5, 10), "ir", "2025", SEUL)
    assert c.creances() == []
    assert c.emettre(date(2026, 7, 31), "ir", "2025") == "C-1"
    assert c.creance("C-1").limite == date(2026, 9, 15)
    s = c.situation("C-1", date(2026, 9, 15))
    assert s.reste == du - 1200 and s.majorations == 0
    s = c.situation("C-1", date(2027, 9, 16))
    assert s.majorations == round(0.1 * (du - 1200)) and s.interets == 0
    assert c.emettre(date(2027, 9, 16), "ir", "2025") is None


def test_what_was_withheld_in_excess_is_given_back():
    c = compte()
    c.payer(date(2025, 12, 31), "ir", "2025", 5000)
    du = c.declarer(date(2026, 5, 10), "ir", "2025", SEUL)
    c.emettre(date(2026, 7, 31), "ir", "2025")
    assert c.trop_verse("ir", "2025", date(2026, 7, 31)) == 5000 - du
    c.rembourser(date(2026, 8, 1), "ir", "2025", 5000 - du, A)
    assert c.trop_verse("ir", "2025", date(2026, 8, 1)) == 0 == c.reste(date(2026, 8, 1))


def test_a_return_still_missing_after_a_formal_notice_costs_four_times_more():
    taux = []
    for jour in (date(2026, 7, 30), date(2026, 7, 31)):
        c = compte()
        assert c.mettre_en_demeure(date(2026, 6, 30), "ir", "2025") == date(2026, 7, 30)
        c.declarer(jour, "ir", "2025", SEUL)
        c.emettre(date(2026, 8, 31), "ir", "2025")
        taux.append(c.creance("C-1").majoration)
    assert taux == [0.10, 0.40]


# --- Corrections


def rectifiee(ventes=60000, **autres):
    c = compte()
    tva(c, date(2026, 2, 20), 40000)
    c.payer(date(2026, 2, 20), "tva", "2026-01", 8000)
    c.proposer(date(2027, 4, 15), "tva", "2026-01", {"ventes_20": ventes}, "Ventes omises", A, **autres)
    return c


def test_a_correction_asks_for_nothing_before_the_time_to_answer_is_over():
    c = rectifiee()
    with pytest.raises(Irregularite, match="court jusqu'au 15/05/2027"):
        c.recouvrer(date(2027, 5, 15), "R-1", B)
    assert c.proroger(date(2027, 5, 15), "R-1") == date(2027, 6, 14)
    c.observer(date(2027, 6, 14), "R-1", "Ces ventes sont annulées")
    with pytest.raises(Irregularite, match="attendent une réponse"):
        c.recouvrer(date(2027, 7, 1), "R-1", B)
    c.repondre_observations(date(2027, 7, 1), "R-1", "Annulations prouvées", B, {"ventes_20": 40000})
    assert c.recouvrer(date(2027, 7, 2), "R-1", B) is None and c.reste(date(2027, 7, 2)) == 0


def test_silence_drops_a_correction_for_those_the_law_protects():
    c = rectifiee(reponse_garantie=True)
    c.observer(date(2027, 5, 3), "R-1", "Non")
    with pytest.raises(Irregularite):
        c.recouvrer(date(2027, 7, 2), "R-1", B)
    assert c.recouvrer(date(2027, 7, 3), "R-1", B) is None
    assert c.evenements[-1]["genre"] == "abandon"


def test_an_old_period_can_no_longer_be_corrected():
    c = compte()
    tva(c, date(2026, 2, 20), 40000)
    with pytest.raises(Irregularite, match="31/12/2029"):
        c.proposer(date(2030, 1, 1), "tva", "2026-01", {"ventes_20": 60000}, "Ventes omises", A)


def test_a_small_good_faith_mistake_bears_no_interest():
    interets = []
    for benefice, manquement in ((105000, None), (106000, None), (105000, "manquement délibéré")):
        c = compte()
        fiche = {"benefice": 100000, "chiffre_affaires": 5e7, "capital_personnes": False}
        c.declarer(date(2026, 5, 15), "is", "2025", fiche)
        c.payer(date(2026, 5, 15), "is", "2025", 25000)
        c.proposer(date(2027, 1, 10), "is", "2025", fiche | {"benefice": benefice}, "Charge refusée", A, manquement)
        c.recouvrer(date(2027, 3, 1), "R-1", B)
        interets.append(c.situation("C-2", date(2027, 3, 1)).interets)
    assert interets[0] == 0 and interets[1] == pytest.approx(1500 * 0.002 * 8) and interets[2] > 0


def test_a_tax_is_set_without_a_return_only_after_a_formal_notice():
    c = compte()
    with pytest.raises(Irregularite, match="mise en demeure"):
        c.proposer(date(2026, 7, 1), "ir", "2025", SEUL, "Salaires connus", A)
    c.mettre_en_demeure(date(2026, 7, 1), "ir", "2025")
    with pytest.raises(Irregularite, match="mise en demeure"):
        c.proposer(date(2026, 7, 31), "ir", "2025", SEUL, "Salaires connus", A)
    c.proposer(date(2026, 8, 1), "ir", "2025", SEUL, "Salaires connus", A)
    with pytest.raises(Irregularite, match="31/08/2026"):
        c.recouvrer(date(2026, 8, 31), "R-1", B)
    c.recouvrer(date(2026, 9, 1), "R-1", B)
    assert c.creance("C-1").majoration == 0.40 and c.creance("C-1").origine == "taxation d'office"


# --- Recovering, contesting, waiving


def en_retard():
    c = compte()
    tva(c, date(2026, 2, 20), 100000)
    return c


def test_recovery_goes_step_by_step_and_stops_during_a_claim():
    c = en_retard()
    with pytest.raises(Irregularite):
        c.relancer(date(2026, 2, 24), "C-1")
    assert c.relancer(date(2026, 3, 2), "C-1") == date(2026, 4, 1)
    with pytest.raises(Irregularite, match="encore du temps"):
        c.commander(date(2026, 4, 1), "C-1")
    assert c.commander(date(2026, 4, 2), "C-1") == date(2026, 4, 10)
    c.reclamer(date(2026, 4, 5), "C-1", 20000, "Rien n'est dû", sursis=True)
    with pytest.raises(Irregularite, match="suspendu"):
        c.commander(date(2026, 5, 2), "C-1")


def test_a_claim_adds_its_time_to_what_is_left_to_recover():
    c = en_retard()
    assert c.prescription("C-1") == date(2030, 2, 20)
    c.reclamer(date(2026, 3, 1), "C-1", 20000, "Rien n'est dû", sursis=True)
    assert c.decider(date(2026, 3, 11), "L-1", 0, "Tout est dû", B) == date(2026, 5, 11)
    assert c.prescription("C-1") == date(2030, 3, 2)


def test_what_was_never_owed_takes_its_interest_and_surcharges_away():
    c = en_retard()
    c.payer(date(2026, 4, 2), "tva", "2026-01", 21080)
    c.reclamer(date(2026, 5, 1), "C-1", 20000, "Entreprise exonérée")
    assert c.decider(date(2026, 6, 1), "L-1", 20000, "Exonération prouvée", B) is None
    assert c.trop_verse("tva", "2026-01", date(2026, 5, 31)) == 0
    assert c.trop_verse("tva", "2026-01", date(2026, 6, 1)) == 21080


def test_a_claim_comes_before_the_end_of_the_second_year():
    c = en_retard()
    assert c.limite_reclamation("C-1") == date(2028, 12, 31)
    with pytest.raises(Irregularite):
        c.reclamer(date(2029, 1, 1), "C-1", 1, "Trop tard")


def test_vat_itself_is_never_waived_but_its_surcharges_can_be():
    c = en_retard()
    with pytest.raises(Irregularite, match="pénalités"):
        c.remettre(date(2026, 4, 2), "C-1", 100, "Difficultés", A, droits=True)
    c.remettre(date(2026, 4, 2), "C-1", 1080, "Difficultés", A)
    assert c.reste(date(2026, 4, 2)) == 20000
    with pytest.raises(Irregularite, match="auteur"):
        c.remettre(date(2026, 4, 3), "C-1", 1, "Difficultés", " ")


def test_a_large_waiver_is_decided_higher_up():
    c = compte()
    tva(c, date(2026, 2, 20), 100_000_000)
    with pytest.raises(Irregularite, match="plus haut"):
        c.remettre(date(2026, 4, 2), "C-1", 300001, "Difficultés", A)


def test_a_payment_plan_holds_as_long_as_it_is_kept():
    c = en_retard()
    reste = c.reste(date(2026, 4, 2))
    c.etaler(date(2026, 4, 2), "C-1", [(date(2026, 5, 2), 1000), (date(2026, 8, 2), reste - 1000)], A)
    assert c.plan("C-1", date(2026, 5, 2))
    assert not c.plan("C-1", date(2026, 5, 3))
    c.payer(date(2026, 5, 3), "tva", "2026-01", 1000)
    with pytest.raises(Irregularite, match="échéancier"):
        c.relancer(date(2026, 5, 4), "C-1")


# --- The whole


@pytest.mark.parametrize("nom", ["entreprise", "foyer"])
def test_every_euro_asked_for_is_paid_waived_or_owed(nom):
    fiche = tomllib.loads((EXEMPLES / f"{nom}.toml").read_text(encoding="utf-8"))
    c = jouer(fiche)
    for jour in (date(2026, 7, 6), date(2026, 12, 31), fiche["jour"], date(2031, 1, 1)):
        for s in c.situations(jour):
            assert s.droits + s.majorations + s.interets == pytest.approx(s.paye + s.remis + s.reste, abs=0.011)
        entrees = sum(m for j, _, m in c.mouvements() if j <= jour)
        cles = {e["cle"] for e in c.evenements if "cle" in e and e["jour"] <= jour}
        assert entrees == pytest.approx(sum(s.paye for s in c.situations(jour)) + sum(c.trop_verse(*k, jour) for k in cles))
    livre = Jeu("essai", "essai", "execute", flux([c]))
    assert livre.erreurs(lire_institutions(RACINE / "packs/fr/institutions.toml")) == []


def test_events_cannot_go_back_in_time():
    c = en_retard()
    with pytest.raises(Irregularite, match="avant le précédent"):
        c.payer(date(2026, 2, 19), "tva", "2026-01", 1)


def test_another_country_is_only_another_file(tmp_path):
    (tmp_path / "procedures").mkdir()
    communs = (IMPOTS / "procedures" / "fr.toml").read_text(encoding="utf-8")
    (tmp_path / "procedures" / "ailleurs.toml").write_text(communs.replace("interet = 0.002", "interet = 0.01"), encoding="utf-8")
    fiche = (IMPOTS / "fr-tva.toml").read_text(encoding="utf-8").replace('procedure = "fr"', 'procedure = "ailleurs"')
    (tmp_path / "taxe.toml").write_text(fiche.replace('periode = "mois"', 'periode = "trimestre"'), encoding="utf-8")
    c = Compte("inventé", {"taxe": lire_impot(tmp_path / "taxe.toml")})
    c.declarer(date(2026, 4, 20), "taxe", "2026-T1", {"ventes_20": 1000})
    assert c.situation("C-1", date(2026, 6, 30)).interets == 200 * 0.01 * 2


def test_a_tax_file_with_a_mistake_is_refused(tmp_path):
    (tmp_path / "procedures").mkdir()
    (tmp_path / "procedures" / "fr.toml").write_bytes((IMPOTS / "procedures" / "fr.toml").read_bytes())
    fiche = (IMPOTS / "fr-tva.toml").read_text(encoding="utf-8")
    for avant, apres in (
        ("credit_tva", "credit_inconnu"),
        ("majoration_paiement", "majorasion"),
        ('etabli = "spontane"', 'etabli = "avis"'),
    ):
        (tmp_path / "taxe.toml").write_text(fiche.replace(avant, apres), encoding="utf-8")
        with pytest.raises(ValueError):
            lire_impot(tmp_path / "taxe.toml")


@pytest.mark.parametrize("option", ["", "entreprise", "foyer", "colis", "tirage", "controles"])
def test_the_command_runs(option, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["lancer.py", "fiscalite", *([option] if option else [])])
    assert main() == 0
    assert capsys.readouterr().out
