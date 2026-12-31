"""The circuit: money goes round, and activity comes out of it."""

from dataclasses import replace

import pytest

from modules.circuit.calage import ecart, lire_comportements, lire_reactions, lire_resultat, lire_variantes, rejouer
from modules.circuit.commande import lancer_circuit
from modules.circuit.controles import controler
from modules.circuit.economie import lire_economie, pays_possibles
from modules.circuit.lecture import courbe, dette, sensibilites
from modules.circuit.modele import MESURES, simuler

ECO, C = lire_economie("fr"), lire_comportements()


def un_point(mesure, annees=10, c=C, montant=1.0, taux=0.0):
    return simuler(ECO, c, {mesure: (montant,)}, annees, taux)


def test_uses_minus_imports_make_up_gdp():
    assert sum(ECO.uses.values()) - ECO.importations == pytest.approx(1)


def test_a_country_that_does_not_publish_cash_benefits_is_refused():
    assert pays_possibles() == ["fr"]
    with pytest.raises(ValueError, match="only for fr"):
        lire_economie("us")


def test_nothing_moves_without_a_measure():
    e = simuler(ECO, C, {}, 5)[-1]
    assert e.pib == pytest.approx(0) and all(x == pytest.approx(0) for x in e.soldes.values())


@pytest.mark.parametrize("mesure", MESURES)
def test_what_one_pays_another_receives(mesure):
    for e in un_point(mesure, 20, taux=0.03):
        assert sum(e.soldes.values()) == pytest.approx(0, abs=1e-6)
        assert sum(e.patrimoine.values()) == pytest.approx(0, abs=1e-5)


@pytest.mark.parametrize("mesure", MESURES)
def test_a_measure_costs_exactly_its_amount_when_nobody_reacts(mesure):
    """The first payments, before activity, jobs or prices move."""
    from modules.circuit.modele import REPOS, _flux

    m = dict.fromkeys(MESURES, 0.0) | {mesure: 1.0}
    flux = _flux(ECO, m, REPOS, 0.0, 0.0, 0.0, 0.0, dict.fromkeys(ECO.uses, 0.0))
    solde = sum(x for _, v, _, x in flux if v == "S13") - sum(x for d, _, _, x in flux if d == "S13")
    taxes_revenues = {"fonctionnement": ECO.taxe["administrations"], "investissement": ECO.taxe["equipement"]}.get(mesure, 0.0)
    impot = sum(x for _, _, quoi, x in flux if quoi == "impôt sur les sociétés") + m["impot_societes"]
    assert solde == pytest.approx(-1 + taxes_revenues + impot)


@pytest.mark.parametrize("mesure", MESURES)
def test_the_opposite_measure_has_the_opposite_effect(mesure):
    for plus, moins in zip(un_point(mesure), un_point(mesure, montant=-1.0), strict=True):
        assert plus.pib == pytest.approx(-moins.pib, abs=1e-5)


def test_the_value_of_output_is_what_everyone_earns_from_it():
    """Income side: wages, contributions, taxes, other income and profits add up to the change in nominal GDP."""
    e = un_point("tva")[-1]
    f = {quoi: x for _, _, quoi, x in e.flux}
    ventes = sum(f[x] for x in ("consommation", "logements neufs", "services publics", "investissement public", "exportations"))
    prix_entreprises = (1 - ECO.importe["entreprises"]) * e.prix
    ventes += ECO.uses["entreprises"] * (e.investissement + prix_entreprises)
    assert ventes - f["importations"] == pytest.approx(e.pib_valeur, abs=1e-5)


def test_cheaper_labour_brings_jobs_even_at_equal_sales():
    sans = replace(C, substitution=0.0)
    assert un_point("cotisations_employeurs", 5)[-1].emploi > un_point("cotisations_employeurs", 5, sans)[-1].emploi


def test_dearer_labour_costs_jobs_and_dearer_capital_costs_investment():
    assert un_point("cotisations_employeurs", montant=-1.0)[-1].emploi < 0
    assert un_point("impot_societes", montant=-1.0)[-1].investissement < 0


def test_a_demand_push_fades_as_wages_and_prices_catch_up():
    e = un_point("investissement", 40)
    assert e[1].pib > e[9].pib > e[39].pib
    assert e[39].exportations < e[1].exportations < 0


def test_an_unknown_measure_or_reaction_is_refused():
    with pytest.raises(ValueError, match="unknown measures"):
        simuler(ECO, C, {"argent_gratuit": (1.0,)}, 1)
    with pytest.raises(ValueError, match="unknown reactions"):
        lire_comportements({"optimisme": 1.0})


def test_reactions_that_amplify_each_other_are_refused_instead_of_shown():
    with pytest.raises(RuntimeError, match="does not settle"):
        un_point("prestations", c=replace(C, accelerateur=60.0, vitesse_consommation=1.0))


def test_every_reaction_says_where_it_comes_from():
    for r in lire_reactions().values():
        assert r.origine in {"étude", "calée", "choix"} and r.plage[0] <= r.valeur <= r.plage[1]
        assert bool(r.source) == (r.origine == "étude")


def test_the_fit_uses_only_the_variants_meant_for_it():
    calage = tuple(v for v in lire_variantes() if v.usage == "calage")
    assert {v.cle for v in calage} == {"investissement_2017", "cotisations_2017"}
    assert ecart(ECO, C, calage) < 0.06


def test_no_single_step_improves_the_fitted_speeds():
    calage = tuple(v for v in lire_variantes() if v.usage == "calage")
    ici = ecart(ECO, C, calage)
    for r in lire_reactions().values():
        if r.origine == "calée":
            for x in (r.valeur - 0.05, r.valeur + 0.05):
                if r.plage[0] <= x <= r.plage[1]:
                    assert ecart(ECO, replace(C, **{r.cle: x}), calage) > ici - 1e-3


def test_every_variant_spends_one_point():
    for v in lire_variantes():
        assert sum(v.mesures.values()) == pytest.approx(1) and set(v.mesures) <= set(MESURES)


def test_prices_do_not_fall_when_the_state_builds():
    """They follow wages, not the passing gain in output per head: with `productivite_prix` at 1 they hardly moved the first year."""
    publie = next(v for v in lire_variantes() if v.cle == "investissement_2017").publie["prix_consommation"]
    prix = [e.prix_consommation for e in un_point("investissement")]
    avant = [e.prix_consommation for e in un_point("investissement", c=replace(C, productivite_prix=1.0))]
    assert min(prix) > 0 and prix[0] == pytest.approx(publie[0], abs=0.05)
    assert abs(avant[0] - publie[0]) > 0.1
    assert abs(prix[-1] - publie[-1]) < abs(avant[-1] - publie[-1])


def test_prices_stop_rising_after_a_cut_of_household_tax():
    """Employees bargain over net pay: without that, prices were 1.6 % up after ten years, against 0.4 in Mésange."""
    publie = next(v for v in lire_variantes() if v.cle == "csg_2017").publie["prix_consommation"][-1]
    ici, sans = un_point("impot_menages")[-1], un_point("impot_menages", c=replace(C, impot_salaires=0.0))[-1]
    assert abs(ici.prix_consommation - publie) < 0.4
    assert abs(sans.prix_consommation - publie) > 1
    assert ici.emploi > sans.emploi
    assert sans.pib == pytest.approx(un_point("prestations")[-1].pib)


def test_a_vat_cut_no_longer_pays_for_itself():
    """Wages follow VAT at first only. When they followed it for ever, labour costs stayed down and the cut was free in ten years."""
    publie = next(v for v in lire_variantes() if v.cle == "tva_2026").publie
    ici, avant = un_point("tva")[-1], un_point("tva", c=replace(C, vitesse_indexation=0.0))[-1]
    assert ici.pib == pytest.approx(publie["pib"][-1], abs=0.3) and ici.solde_public == pytest.approx(
        publie["solde_public"][-1], abs=0.3
    )
    assert avant.pib > ici.pib + 0.2 and avant.solde_public > ici.solde_public + 0.2


def test_wages_follow_what_firms_sell_in_the_end():
    fin = un_point("tva", 300)[-1]
    assert fin.salaires - fin.prix == pytest.approx(0, abs=0.05) and fin.indexation == pytest.approx(0, abs=1e-6)


def test_total_investment_counts_the_public_part():
    v = next(v for v in lire_variantes() if v.cle == "investissement_2017")
    assert rejouer(ECO, C, v)["investissement_total"][0] > 4
    assert lire_resultat(ECO, un_point("prestations", 1)[0], "investissement_total") < 2


def test_controls_show_what_does_not_match():
    fermeture, calage, reste, prix, plages = controler("fr")
    assert (fermeture.etat, reste.etat, plages.etat) == ("ok", "ok", "ok")
    assert calage.etat == prix.etat == "echec"
    assert [x.etat for x in prix.lignes].count("ok") == 12


def test_debt_follows_the_balance_the_circuit_finds():
    """Without price or activity effects left aside, a year's debt rises by about the deficit and the shrinking ratio."""
    etats = un_point("prestations", 1)
    (annee, points), depart = dette("fr", etats)[0], 1.16
    attendu = -etats[0].solde_public - depart * etats[0].pib_valeur
    assert annee == 2026 and points == pytest.approx(attendu, abs=0.1)


def test_a_curve_can_be_read_as_a_study():
    assert courbe("fr", "tva", 5) == tuple(e.pib for e in un_point("tva", 5))


def test_sensitivities_start_with_the_most_telling():
    ecarts = [abs(h - b) for _, b, h in sensibilites("fr", "tva", 3)]
    assert ecarts == sorted(ecarts, reverse=True) and ecarts[0] > 0


def test_the_command_answers_in_french(capsys):
    assert lancer_circuit([]) == 0
    assert "Baisse de TVA" in capsys.readouterr().out
    assert lancer_circuit(["tva=-0,5", "prestations=0.5", "retour_au_travail=0.6"]) == 0
    assert "Qui finance" in capsys.readouterr().out
    assert lancer_circuit(["reactions"]) == 0
    assert lancer_circuit(["bidule"]) == 2
