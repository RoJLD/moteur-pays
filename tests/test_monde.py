from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from modules.dette_publique.dynamique import projeter
from modules.dette_publique.scenarios import base, multiplicateurs
from modules.monde.boucle import Emprunt, Recu, Rendu, Union, relier
from modules.monde.capitaux import Creances
from modules.monde.commerce import RESTE, Matrice
from modules.monde.controles import controler, effet, miroirs
from modules.monde.essai import DEFAUT, calendrier, construire, creances, elasticite, emprunts, hypotheses, lancer, lire_essai
from modules.monde.regles_budgetaires import Regles, lire
from packs.monde import donnees

ESSAI = lire_essai(DEFAUT)
CENTRAL = multiplicateurs()["central"]["valeur"]
# An invented world: three countries the layer has never heard of.
MATRICE = Matrice.avec_reste(
    2000,
    {"a": {"b": 30.0, "c": 10.0}, "b": {"a": 20.0, "c": 5.0}, "c": {"a": 4.0, "b": 6.0}},
    {"a": 100.0, "b": 50.0, "c": 40.0},
    {"a": 60.0, "b": 90.0, "c": 30.0},
)


@dataclass(frozen=True)
class Jouet:
    """A country whose imports follow its own demand and what it sells abroad."""

    demande: tuple[float, ...]
    part: float

    def repondre(self, recu: Recu) -> Rendu:
        achats = tuple(d + self.part * x for d, x in zip(self.demande, recu.exportations, strict=True))
        return Rendu(achats, activite=achats)


JOUETS = {"a": Jouet((0.02, 0.0), 0.5), "b": Jouet((0.0, 0.0), 0.4), "c": Jouet((0.0, -0.01), 0.3)}


def test_every_sale_has_a_buyer_once_the_rest_of_the_world_takes_what_is_left():
    assert MATRICE.ventes["a"][RESTE] == 60.0 and MATRICE.ventes[RESTE] == {"a": 36.0, "b": 54.0, "c": 15.0}
    assert MATRICE.exportations("a") == 100.0 and MATRICE.importations("b") == 90.0
    assert sum(MATRICE.debouches("b").values()) == pytest.approx(1)


def test_partners_cannot_add_up_to_more_than_the_total():
    with pytest.raises(ValueError, match="a vers RDM"):
        Matrice.avec_reste(2000, {"a": {"b": 30.0}, "b": {"a": 1.0}}, {"a": 20.0, "b": 5.0}, {"a": 5.0, "b": 40.0})


def test_linked_countries_agree_and_the_world_balances():
    monde = relier(JOUETS, MATRICE, 2)
    assert 1 < monde.tours < 50
    assert max(map(abs, monde.ecarts)) < 1e-9
    # b sells to a, whose demand rose: its exports rise, and so do its own imports.
    assert monde.recus["b"].exportations[0] > 0 and monde.rendus["b"].importations[0] > 0
    for c in JOUETS:
        attendu = sum(part * monde.rendus[p].importations[0] for p, part in MATRICE.debouches(c).items() if p != RESTE)
        assert monde.recus[c].exportations[0] == pytest.approx(attendu)


def test_links_off_each_country_runs_once_and_imports_find_no_seller():
    monde = relier(JOUETS, MATRICE, 2, liens=False)
    assert monde.tours == 1
    assert monde.rendus["a"].importations == (0.02, 0.0) and monde.recus["b"].exportations == (0.0, 0.0)
    assert monde.ecarts[0] == pytest.approx(-(0.02 * 60.0 - 0.02 * 36.0))  # a's extra imports from b and c


def test_a_country_joins_without_any_change_to_the_layer():
    quatre = Matrice.avec_reste(
        2000,
        {
            c: v | {"d": 1.0}
            for c, v in {"a": {"b": 30.0, "c": 10.0}, "b": {"a": 20.0, "c": 5.0}, "c": {"a": 4.0, "b": 6.0}}.items()
        }
        | {"d": {"a": 2.0, "b": 2.0, "c": 2.0}},
        {"a": 100.0, "b": 50.0, "c": 40.0, "d": 10.0},
        {"a": 60.0, "b": 90.0, "c": 30.0, "d": 8.0},
    )
    monde = relier(JOUETS | {"d": Jouet((0.0, 0.0), 0.2)}, quatre, 2)
    assert max(map(abs, monde.ecarts)) < 1e-9 and monde.recus["d"].exportations[0] > 0


def test_the_loop_says_so_when_countries_never_agree():
    with pytest.raises(RuntimeError, match="did not agree"):
        relier({c: replace(p, part=40.0) for c, p in JOUETS.items()}, MATRICE, 2, tours_max=30)


def test_a_country_without_trade_is_refused():
    with pytest.raises(ValueError, match="no trade known for z"):
        relier(JOUETS | {"z": Jouet((0.0, 0.0), 0.1)}, MATRICE, 2)


def test_the_layer_names_no_country():
    mots = {x for code, fiche in donnees.registre().items() for x in (f'"{code}"', fiche["iso"], fiche["monnaie"])}
    for chemin in (Path(__file__).parents[1] / "modules" / "monde").glob("*.py"):
        texte = chemin.read_text(encoding="utf-8")
        assert not [m for m in mots if m in texte], chemin.name


def test_the_frozen_trade_table_is_balanced():
    assert max(map(abs, miroirs(replace(ESSAI, pays=tuple(donnees.registre()))).values())) < 0.001
    assert ESSAI.annee_commerce in donnees.annees_du_commerce()
    m = donnees.matrice(list(ESSAI.pays), ESSAI.annee_commerce)
    assert all(0 < x < 1 for c in ESSAI.pays for x in m.debouches(c).values())
    assert 0.3 < donnees.ouverture("fr", ESSAI.annee_commerce) < 0.4


@pytest.mark.parametrize("pays", ESSAI.pays)
def test_links_off_a_country_without_a_shock_gives_its_usual_baseline(pays):
    monde, _, _ = lancer(ESSAI, liens=False)
    if pays not in ESSAI.chocs:
        assert monde.rendus[pays].detail == projeter(*base(pays))


def test_the_trial_passes_its_five_checks_and_has_no_currency_for_the_sixth():
    etats = [c.etat for c in controler(ESSAI, CENTRAL)]
    assert etats == ["ok"] * 5 + ["partiel"], etats


def test_a_stimulus_reaches_partners_through_trade_only_when_linked():
    assert 0 < effet(ESSAI, CENTRAL) < ESSAI.reference.repere  # the hypothesis written before the run
    assert effet(replace(ESSAI, cas="bas"), CENTRAL) < effet(ESSAI, CENTRAL) < effet(replace(ESSAI, cas="haut"), CENTRAL)
    relie, seul = lancer(ESSAI)[0], lancer(ESSAI, liens=False)[0]
    assert relie.rendus["fr"].detail[-1].dette < seul.rendus["fr"].detail[-1].dette
    assert relie.rendus["de"].detail[1].pib > seul.rendus["de"].detail[1].pib  # what Germany's partners buy back


def test_members_of_a_union_share_one_rate_and_the_others_get_none():
    union = Union("u", {"a": 0.5, "b": 0.2, "z": 0.3}, 0.5)  # z is a member nobody models
    monde = relier(JOUETS, MATRICE, 2, unions=(union,))
    assert monde.recus["a"].taux == monde.recus["b"].taux and monde.recus["c"].taux == (0.0, 0.0)
    attendu = 0.5 * (0.5 * monde.rendus["a"].activite[0] + 0.2 * monde.rendus["b"].activite[0])
    assert monde.recus["a"].taux[0] == pytest.approx(attendu) and attendu > 0
    assert relier(JOUETS, MATRICE, 2, liens=False, unions=(union,)).recus["a"].taux == (0.0, 0.0)
    with pytest.raises(ValueError, match="two unions"):
        relier(JOUETS, MATRICE, 2, unions=(union, Union("v", {"a": 1.0}, 0.5)))


def test_a_country_projected_over_more_years_is_linked_on_the_shared_ones():
    six = lire_essai(DEFAUT.with_name("six-pays.toml"))
    assert calendrier(six) == base("fr")[1].annees and base("jp")[1].annees[0] == calendrier(six)[0] - 1
    relie, seul = lancer(six)[0], lancer(six, liens=False)[0]
    japon = relie.rendus["jp"].detail
    assert len(japon) == len(calendrier(six)) + 1 and japon[0] == seul.rendus["jp"].detail[0]  # its first year runs alone
    assert japon[2].pib > seul.rendus["jp"].detail[2].pib and len(relie.recus["jp"].exportations) == len(calendrier(six))
    assert max(map(abs, relie.ecarts)) <= 1e-9 * relie.commerce
    # The hypothesis written before the run: three more countries hardly change what reaches France.
    assert abs(effet(replace(six, reference=ESSAI.reference), CENTRAL) - effet(ESSAI, CENTRAL)) < 0.005


def test_an_american_stimulus_reaches_south_korea_most_and_france_least():
    essai = lire_essai(DEFAUT.with_name("relance-americaine.toml"))
    relie, seul = lancer(essai)[0], lancer(essai, liens=False)[0]
    gains = {c: 100 * (relie.rendus[c].detail[2].pib / seul.rendus[c].detail[2].pib - 1) for c in essai.pays if c != "us"}
    assert max(gains, key=gains.get) == "kr" and min(gains, key=gains.get) == "fr" and max(gains.values()) < 0.2


def test_the_shared_rate_costs_france_more_than_trade_brings():
    essai = lire_essai(DEFAUT.with_name("relance-allemande-zone-euro.toml"))
    commerce = lancer(replace(essai, canaux=("commerce",)))[0]
    relie, seul = lancer(essai)[0], lancer(essai, liens=False)[0]
    assert relie.recus["fr"].taux == relie.recus["de"].taux == relie.recus["it"].taux
    assert 0.001 < relie.recus["fr"].taux[1] < 0.002 and relie.recus["us"].taux[1] == 0  # about 0.14 point
    dette = {nom: m.rendus["fr"].detail[-1].ratio for nom, m in (("seul", seul), ("commerce", commerce), ("relie", relie))}
    assert dette["commerce"] < dette["seul"] < dette["relie"]
    assert max(map(abs, relie.ecarts)) <= 1e-9 * relie.commerce
    assert sum(donnees.poids("zone_euro", essai.annee_commerce).values()) == pytest.approx(0.63, abs=0.03)


def test_each_country_takes_the_study_s_import_reaction_or_the_value_for_all():
    valeurs = hypotheses()["elasticite_importations"]
    assert elasticite(ESSAI, "de") == valeurs["valeur"]["de"] and elasticite(ESSAI, "kr") == valeurs["valeur"]["defaut"]
    assert (
        elasticite(replace(ESSAI, cas="bas"), "fr")
        == 1.0
        < elasticite(ESSAI, "fr")
        < elasticite(replace(ESSAI, cas="haut"), "fr")
    )
    assert elasticite(replace(ESSAI, hypotheses={"elasticite_importations": 3.0}), "fr") == 3.0
    assert construire(ESSAI, CENTRAL)[0]["de"].elasticite == valeurs["valeur"]["de"]


def test_a_scenario_needs_its_hypothesis_and_known_settings(tmp_path):
    texte = DEFAUT.read_text(encoding="utf-8")
    (tmp_path / "sans.toml").write_text(texte.replace("hypothese =", "#hypothese ="), encoding="utf-8")
    (tmp_path / "trop.toml").write_text("surprise = 1\n" + texte, encoding="utf-8")
    (tmp_path / "ailleurs.toml").write_text(texte.replace("[choc.de.", "[choc.us."), encoding="utf-8")
    (tmp_path / "canal.toml").write_text('canaux = ["prix"]\n' + texte, encoding="utf-8")
    (tmp_path / "union.toml").write_text('unions = ["zone_dollar"]\n' + texte, encoding="utf-8")
    cas = (("sans", "hypothesis"), ("trop", "unknown settings"), ("ailleurs", "a country of `pays`"), ("canal", "unknown channels"),
           ("union", "unions missing"))  # fmt: skip
    for nom, message in cas:
        with pytest.raises(ValueError, match=message):
            lire_essai(tmp_path / f"{nom}.toml")


EMPRUNT = Emprunt((0.01, 0.0, 0.0), (0.05, 0.05, 0.05), {"a": 0.5, "b": 0.25}, {"a": 0.5, "b": 0.25}, {"a": 0.25, "b": 0.5},
                  {"a": (100.0, 100.0, 100.0), "b": (50.0, 55.0, 60.5)})  # fmt: skip


def test_a_common_loan_gives_each_member_its_money_then_its_part_of_the_interest_and_of_the_debt():
    a, b = EMPRUNT.recu("a"), EMPRUNT.recu("b")
    # Both receive their share of the union's GDP: 1 point of their own. Interest starts the year after.
    assert a.transferts == b.transferts == (0.01, 0.0, 0.0)
    assert a.contributions == pytest.approx((0.0, 0.00025, 0.00025))
    # b carries twice its weight, and its part weighs less as it grows by 10 % a year.
    assert EMPRUNT.part("a") == pytest.approx((0.005, 0.005, 0.005))
    assert EMPRUNT.part("b") == pytest.approx((0.02, 0.02 / 1.1, 0.02 / 1.21))
    assert b.contributions == pytest.approx((0.0, 0.001 / 1.1, 0.001 / 1.21))


def test_the_loop_hands_a_common_loan_to_members_only_and_not_with_links_off():
    jouets = JOUETS | {"a": Jouet((0.0,) * 3, 0.5), "b": Jouet((0.0,) * 3, 0.4), "c": Jouet((0.0,) * 3, 0.3)}
    monde = relier(jouets, MATRICE, 3, emprunts=(EMPRUNT,))
    assert monde.recus["a"].transferts == (0.01, 0.0, 0.0) and monde.recus["c"].transferts == (0.0,) * 3
    assert monde.recus["b"].contributions[1] > 0
    assert relier(jouets, MATRICE, 3, liens=False, emprunts=(EMPRUNT,)).recus["a"].transferts == (0.0,) * 3


def test_money_from_a_common_loan_lifts_activity_like_own_spending_and_leaves_the_country_s_debt_lower():
    national, commun = (lire_essai(DEFAUT.parent / f"{nom}.toml") for nom in ("relances-nationales", "emprunt-commun"))
    seul, annees, _ = lancer(national, multiplicateur=CENTRAL)
    ensemble = lancer(commun, multiplicateur=CENTRAL)[0]
    parts = {e_c: e.part(e_c)[-1] for e in emprunts(commun, construire(commun, CENTRAL)[0], annees) for e_c in e.pib}
    assert set(parts) == {"fr", "de", "it"}
    for c in parts:
        en_2027 = annees.index(2027) + (len(seul.rendus[c].detail) - len(annees))
        assert ensemble.rendus[c].detail[en_2027].pib == pytest.approx(seul.rendus[c].detail[en_2027].pib, rel=1e-4)
        assert ensemble.rendus[c].detail[-1].ratio < seul.rendus[c].detail[-1].ratio
    # The hypotheses written before the run: Italy gains and Germany loses, each by less than 0.2 point of GDP.
    ecart = {c: 100 * (ensemble.rendus[c].detail[-1].ratio + parts[c] - seul.rendus[c].detail[-1].ratio) for c in parts}
    assert ecart["it"] < 0 < ecart["de"] and max(map(abs, ecart.values())) < 0.2


def test_three_national_stimuli_cost_italy_most_but_less_than_the_two_points_first_written():
    national = lire_essai(DEFAUT.parent / "relances-nationales.toml")
    avec = lancer(national, multiplicateur=CENTRAL)[0]
    sans = lancer(replace(national, chocs={}), liens=False, multiplicateur=CENTRAL)[0]
    hausse = {c: 100 * (avec.rendus[c].detail[-1].ratio - sans.rendus[c].detail[-1].ratio) for c in ("fr", "de", "it")}
    assert hausse["it"] == max(hausse.values()) and 1.0 < hausse["it"] < 1.5


def test_budget_rules_count_the_years_in_deficit_and_ask_more_of_a_higher_debt():
    regles = Regles(0.03, ((0.6, 0.005), (0.9, 0.01)))
    haute = lire(regles, (1, 2, 3), (0.04, 0.03, 0.02), (1.0, 0.99, 0.97))
    assert haute.annees_en_deficit == (1,) and haute.baisse == pytest.approx(0.015) and haute.baisse_demandee == 0.01
    assert not haute.respecte
    moyenne = lire(regles, (1, 2, 3), (0.01, 0.01, 0.01), (0.8, 0.79, 0.79))
    assert moyenne.baisse_demandee == 0.005 and moyenne.respecte
    assert lire(regles, (1, 2), (0.0, 0.0), (0.5, 0.55)).respecte  # under the lowest threshold, the debt may rise
    with pytest.raises(ValueError, match="two years"):
        lire(regles, (1,), (0.0,), (0.5,))


def test_the_euro_area_s_rules_are_read_from_its_file():
    regles = donnees.regles("zone_euro")
    assert regles.deficit_max == 0.03 and dict(regles.paliers) == {0.9: 0.01, 0.6: 0.005}


def test_a_common_loan_must_name_a_union_of_the_scenario(tmp_path):
    texte = (DEFAUT.parent / "emprunt-commun.toml").read_text(encoding="utf-8")
    faux = tmp_path / "faux.toml"
    faux.write_text(texte.replace('unions = ["zone_euro"]', ""), encoding="utf-8")
    with pytest.raises(ValueError, match="common loan"):
        lire_essai(faux)


def test_interest_paid_to_a_holder_follows_its_share_of_the_debt_and_the_two_countries_sizes():
    c = Creances(2000, {"a": {"b": 0.1}}, {"a": 50.0, "b": 200.0}, {"a": 0.5, "b": 0.8})
    # b pays 2 % of its GDP in interest; a holds a tenth of b's debt, and b is four times as large.
    assert c.recu("a", "b", (0.02, 0.0)) == pytest.approx((0.008, 0.0))
    assert c.exposition("a", "b") == pytest.approx(0.32) and c.de_l_etranger("b") == 0.1 and c.de_l_etranger("a") == 0


def test_holdings_of_public_debt_are_known_for_four_holders_and_stay_small_shares():
    c = creances(lire_essai(DEFAUT.parent / "six-pays.toml"))
    # Japan and South Korea do not tell the IMF who issued what they hold: they have no line, and no estimate.
    assert c.annee == 2023 and set(c.parts) == {"fr", "de", "it", "us"}
    assert all(set(p) == set(c.tailles) - {d} for d, p in c.parts.items())
    assert all(0 < c.de_l_etranger(e) < 0.1 for e in c.tailles)
    assert c.parts["de"]["fr"] == pytest.approx(0.0323, abs=1e-4) and c.exposition("it", "fr") == pytest.approx(0.0349, abs=1e-4)
    assert donnees.change("us", 2023) == 1.0 and donnees.change("fr", 2023) == donnees.change("it", 2023)


def test_a_shared_rate_moves_little_interest_between_the_three_and_france_pays_more_than_it_receives():
    essai = lire_essai(DEFAUT.parent / "qui-detient-la-dette.toml")
    c = creances(essai)
    avec = lancer(essai, multiplicateur=CENTRAL)[0]
    sans = lancer(replace(essai, chocs={}), liens=False, multiplicateur=CENTRAL)[0]

    def surcroit(e: str) -> tuple[float]:
        return (avec.rendus[e].detail[-1].interets / avec.rendus[e].detail[-1].pib
                - sans.rendus[e].detail[-1].interets / sans.rendus[e].detail[-1].pib,)  # fmt: skip

    trois = ("fr", "de", "it")
    recu = {(d, e): c.recu(d, e, surcroit(e))[0] for d in trois for e in trois if d != e}
    assert 0 < min(recu.values()) and max(recu.values()) < 0.0002  # written before the run: under 0.02 % of GDP
    argent = {paire: x * c.tailles[paire[0]] for paire, x in recu.items()}
    assert argent["de", "fr"] > argent["fr", "de"]  # written before: France pays Germany more than it receives
    assert argent["it", "fr"] > argent["fr", "it"]  # written before: the reverse with Italy. It did not hold.


EURO = DEFAUT.with_name("euro-plus-10.toml")


def test_a_currency_that_rises_moves_trade_where_the_currency_changes_and_the_world_still_closes():
    from modules.monde.essai import changes

    essai = lire_essai(EURO)
    monde, annees, matrice = lancer(essai)
    en_jeu, i = changes(essai, annees), annees.index(2027)
    assert abs(max(monde.ecarts, key=abs)) < 1e-9 * monde.commerce
    # The three members see the whole rise against their partners outside; the others see the euro's share of their trade.
    assert [en_jeu.effectif(c, matrice, i) for c in ("fr", "de", "it")] == pytest.approx([0.10] * 3)
    assert -0.03 < en_jeu.effectif("us", matrice, i) < 0
    assert en_jeu.exportations("fr", matrice, 0) == 0 and monde.recus["fr"].prix[0] == 0  # 2026: the euro is on its path
    # France sells 40 % of its exports inside the euro area: prices take 0.18 % per % off the rest.
    assert 100 * en_jeu.exportations("fr", matrice, i) == pytest.approx(-1.08, abs=0.01)
    assert 100 * en_jeu.importations("fr", matrice, i) == pytest.approx(1.00, abs=0.01)
    assert monde.recus["fr"].prix[i] == pytest.approx(-0.004)
    activite = {c: 100 * monde.rendus[c].activite[i] for c in essai.pays}
    assert activite["de"] < activite["fr"] < activite["it"] < 0 < activite["us"] < 0.1
    assert activite["fr"] == pytest.approx(-0.719, abs=0.001)
    sans = lancer(replace(essai, cours={}))[0]
    dette = [100 * (r.rendus["fr"].detail[-1].ratio) for r in (sans, monde)]
    assert dette[1] - dette[0] == pytest.approx(4.81, abs=0.01)


def test_the_euro_scenario_passes_the_currency_check_and_reads_what_holders_lose():
    from modules.monde.essai import creances

    essai = lire_essai(EURO)
    etats = {c.nom: c.etat for c in controler(essai, CENTRAL)}
    assert etats["Une monnaie qui bouge ne touche que ce qui change de monnaie"] == "ok"
    assert "echec" not in etats.values()
    c = creances(essai)
    assert c.reevaluation("fr", "de", 0.1, 0.1) == 0
    perte = sum(c.reevaluation("fr", e, 0.1, 0.0) for e in ("us", "jp", "kr"))
    assert 100 * perte == pytest.approx(-0.479, abs=0.001)


def test_currencies_are_refused_without_their_channel_or_their_country(tmp_path):
    texte = EURO.read_text(encoding="utf-8")
    sans_canal = tmp_path / "a.toml"
    sans_canal.write_text(texte.replace('canaux = ["commerce", "changes"]', 'canaux = ["commerce"]'), encoding="utf-8")
    with pytest.raises(ValueError, match="only with the channel"):
        lire_essai(sans_canal)
    inconnue = tmp_path / "b.toml"
    inconnue.write_text(texte.replace("[change.EUR]", "[change.GBP]"), encoding="utf-8")
    with pytest.raises(ValueError, match="no country of `pays` uses GBP"):
        lire_essai(inconnue)


def test_a_flow_between_two_currencies_moves_once_from_the_buyer_s_side():
    from modules.monde.changes import Changes
    from modules.monde.commerce import Matrice

    m = Matrice.avec_reste(2000, {"a": {"b": 10.0}, "b": {"a": 20.0}}, {"a": 10.0, "b": 20.0}, {"a": 20.0, "b": 10.0})
    x = Changes({"a": "A", "b": "B"}, {"A": (0.1,)}, {}, {}, 0.5, 0.2)
    # a's currency gains 10 %: it buys 5 % more from b, and b buys 5 % less from a.
    assert (x.importations("a", m, 0), x.exportations("b", m, 0)) == pytest.approx((0.05, 0.05))
    assert (x.exportations("a", m, 0), x.importations("b", m, 0)) == pytest.approx((-0.05, -0.05))
    assert (x.prix("a", m, 0), x.prix("b", m, 0)) == pytest.approx((-0.02, 0.02))
    assert x.du_reste(m, ("a", "b"), 0) == 0


TAUX = DEFAUT.with_name("taux-americains-plus-1.toml")


def test_american_rates_lift_the_dollar_and_part_of_the_rise_reaches_the_others_long_rates():
    from modules.monde.essai import changes, contagions

    essai = lire_essai(TAUX)
    monde, annees, _ = lancer(essai)
    i = annees.index(2027)
    assert changes(essai, annees).cours == {"USD": (0.0, *[pytest.approx(0.036)] * 9)}
    (source,) = contagions(essai, annees)
    assert (source.source, source.recu("us")[i], source.recu("fr")[i]) == ("us", 0.0, pytest.approx(0.004))
    assert all(monde.recus[c].taux_long[i] == pytest.approx(0.004) for c in essai.pays if c != "us")
    assert abs(max(monde.ecarts, key=abs)) < 1e-9 * monde.commerce
    sans = lancer(replace(essai, chocs_taux={}))[0]

    def dette(resultat, c: str) -> float:
        return 100 * (resultat.rendus[c].detail[-1].ratio - sans.rendus[c].detail[-1].ratio)

    assert [dette(monde, c) for c in ("fr", "de", "it", "us")] == pytest.approx([1.66, 1.13, 1.64, 9.63], abs=0.01)
    # The long rates make the rise; the dearer dollar takes a little back through trade.
    assert dette(lancer(replace(essai, canaux=("commerce", "contagion")))[0], "fr") == pytest.approx(1.84, abs=0.01)
    assert dette(lancer(replace(essai, canaux=("commerce", "changes", "taux_change")))[0], "fr") == pytest.approx(-0.19, abs=0.01)
    activite = {c: monde.rendus[c].activite[i] for c in essai.pays}
    assert activite["us"] < 0 < activite["fr"] < 0.0005 and max(activite, key=activite.get) == "kr"
    assert "echec" not in {c.etat for c in controler(essai, CENTRAL)}


def test_a_rate_caught_from_abroad_is_paid_on_long_borrowing_alone():
    from modules.dette_publique.dynamique import Reglages

    depart, t = base("fr")
    long = projeter(depart, t, Reglages(taux_long_an=(0.01,) * len(t.annees)))
    tout = projeter(depart, t, Reglages(taux_an=(0.01,) * len(t.annees)))
    assert projeter(depart, t)[-1].dette < long[-1].dette < tout[-1].dette
    assert long[0].taux_long == pytest.approx(tout[0].taux_long)


def test_rate_shocks_are_refused_where_they_make_no_sense(tmp_path):
    texte = TAUX.read_text(encoding="utf-8")
    membre = tmp_path / "a.toml"
    membre.write_text(texte.replace("[choc.us.taux_an]", "[choc.fr.taux_an]"), encoding="utf-8")
    with pytest.raises(ValueError, match="share a currency"):
        lire_essai(membre)
    sans = tmp_path / "b.toml"
    sans.write_text(texte.replace('"changes", "taux_change"', '"taux_change"'), encoding="utf-8")
    with pytest.raises(ValueError, match="only with the channel `changes`"):
        lire_essai(sans)


FREIN = DEFAUT.with_name("taux-americains-plus-1-avec-frein.toml")


def test_rates_brake_activity_at_home_and_abroad_by_the_published_profile():
    from modules.monde.pays import _frein

    # One point from the first year: the profile year after year, its last value held.
    assert [_frein([0.01] * 6, (0.04, 0.10, 0.16, 0.19), i) for i in range(6)] == pytest.approx(
        [0.0004, 0.0010, 0.0016, 0.0019, 0.0019, 0.0019]
    )
    # A rise that comes later starts its own count; one that is taken back gives the activity back with the same delay.
    assert _frein([0.0, 0.01, 0.01], (0.04, 0.10), 2) == pytest.approx(0.0010)
    assert _frein([0.01, 0.0, 0.0], (0.04, 0.10), 2) == pytest.approx(0.0)
    assert _frein([0.01], (), 0) == 0

    essai = lire_essai(FREIN)
    monde, annees, _ = lancer(essai)
    sans = lancer(replace(essai, chocs_taux={}))[0]
    france = [100 * x for x in monde.rendus["fr"].activite]
    assert france[annees.index(2027)] > 0 > france[annees.index(2028)]  # the dearer dollar first, then the brake
    assert france[-1] == pytest.approx(-0.075, abs=0.001)
    assert 100 * monde.rendus["us"].activite[-1] == pytest.approx(-0.507, abs=0.001)
    dette = {c: 100 * (monde.rendus[c].detail[-1].ratio - sans.rendus[c].detail[-1].ratio) for c in ("fr", "us")}
    assert dette == pytest.approx({"fr": 2.24, "us": 11.24}, abs=0.01)
    assert abs(max(monde.ecarts, key=abs)) < 1e-9 * monde.commerce
    assert "echec" not in {c.etat for c in controler(essai, CENTRAL)}


def test_without_its_channel_the_brake_changes_nothing():
    essai = lire_essai(TAUX)
    assert all(p.frein_long == () for p in construire(essai, CENTRAL)[0].values())
    nul = replace(lire_essai(FREIN), hypotheses={"frein_taux_activite": 0.0})
    for c in essai.pays:
        assert [a.dette for a in lancer(nul)[0].rendus[c].detail] == [a.dette for a in lancer(essai)[0].rendus[c].detail]
