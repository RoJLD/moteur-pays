"""Accounts by age until 2070: they add up, levers do what they say, and published projections are found or shown as missed."""

import pytest

from modules.generations.commande import lancer_generations
from modules.generations.lecture import NAISSANCES, compte, controles, issues, net, regler, selon_la_naissance
from modules.generations.modele import (
    AGES,
    ANNEES,
    DEPART,
    DEPENSES,
    FIN,
    LEVIERS,
    RECETTES,
    lire_choix,
    lire_population,
    lire_profils,
    lire_reactions,
    projeter,
)
from modules.plans.hypotheses import RACINE
from modules.reformes.reforme import lire_reforme
from modules.reformes.reforme import selon_la_naissance as selon_la_naissance_reforme

C = lire_choix()
P = projeter("fr", C)


def _moyenne(profil, population, debut, fin):
    ages = range(debut, fin)
    return sum(profil[a] * population[a] for a in ages) / sum(population[a] for a in ages)


def test_profiles_give_back_the_published_averages():
    p, n = lire_profils("fr"), lire_population("fr")["central"][0]
    for debut, fin, publie in ((15, 25, 34.5), (25, 50, 82.8), (50, 65, 69.2), (65, 70, 11.4)):
        assert _moyenne(p["emploi"], n, debut, fin) == pytest.approx(publie, abs=0.7)
    assert _moyenne(p["sante"], n, 0, 106) == pytest.approx(2538)
    depart = 55 + sum(1 - p["retraites"][a] / 100 for a in range(55, 70))
    assert depart == pytest.approx(62 + 11 / 12, abs=0.1)


def test_the_first_year_is_the_one_published():
    a = P[DEPART]
    assert a.dette == pytest.approx(115.7, abs=0.05) and a.solde == pytest.approx(-5.07, abs=0.01)
    assert a.depenses["retraites"] == pytest.approx(14.1) and a.depenses["sante"] == pytest.approx(9.0)
    assert [round(-P[y].solde, 6) for y in (2026, 2027)] == [5.4, 5.0]  # what the debt module expects


def test_debt_follows_from_the_balance_every_year():
    for avant, a in zip(P.annees, P.annees[1:]):
        croissance = a.pib / avant.pib * (1 + C.prix / 100)
        assert a.dette == pytest.approx(avant.dette / croissance - a.solde)


@pytest.mark.parametrize("leviers", [(), (("age", 1.0), ("pensions", 5.0)), (("cotisations", 1.0), ("commun", 0.5))])
def test_what_every_age_gets_and_pays_adds_up_to_the_totals(leviers):
    p, n = projeter("fr", C, "central", leviers), lire_population("fr")["central"]
    for annee in (2025, 2037, 2070):
        i, a = annee - DEPART, p[annee]
        point = sum(p.recu["commun"][i][x] * n[i][x] for x in AGES) / a.depenses["commun"]
        for table, lignes in ((p.recu, a.depenses), (p.paye, a.recettes)):
            for k, points in lignes.items():
                assert sum(x * m for x, m in zip(table[k][i], n[i], strict=True)) / point == pytest.approx(points)


def test_nothing_moves_when_nobody_ages_and_nothing_grows():
    """With the population of 2025 for ever and neither growth nor drift, every item keeps its share of GDP."""
    from modules.generations import modele

    neutre = lire_choix(
        {
            "productivite": 0.0,
            "chomage": 7.6,
            "recul_acquis": 0.0,
            "decrochage": 0.0,
            "salaires_de_reference": 0.0,
            "sante_en_plus": 0.0,
        }
    )
    fige = lire_population("fr")["central"][0]
    monde = modele._travailler("fr", neutre, [fige] * len(ANNEES), {})
    pensions = modele._pensions(neutre, monde.retraites, {})
    comptes = modele._Comptes("fr", neutre, [fige] * len(ANNEES), monde, pensions)
    for k, debut in comptes.annee(0, {}).items():
        assert comptes.annee(45, {})[k] == pytest.approx(debut), k


@pytest.mark.parametrize("levier", LEVIERS)
def test_each_lever_lowers_the_debt_and_no_lever_starts_before_its_day(levier):
    p = projeter("fr", C, "central", ((levier, 1.0),))
    assert p[FIN].dette < P[FIN].dette
    assert p[2027] == P[2027]


def test_a_point_of_gdp_taken_is_a_point_of_gdp():
    for levier, poste in (("cotisations", "travail"), ("tva", "consommation"), ("impots", "autres")):
        p = projeter("fr", C, "central", ((levier, 1.0),))
        assert p[2050].recettes[poste] - P[2050].recettes[poste] == pytest.approx(1.0)
        assert p[2050].solde_primaire - P[2050].solde_primaire == pytest.approx(1.0)


def test_new_pensioners_alone_pay_when_only_new_pensions_fall():
    p = projeter("fr", C, "central", (("nouvelles_pensions", 10.0),))
    assert net(p, 1950) == pytest.approx(net(P, 1950), abs=50)
    assert net(p, 1980) < net(P, 1980) - 10_000
    toutes = projeter("fr", C, "central", (("pensions", 10.0),))
    assert net(toutes, 1950) < net(P, 1950) - 5_000


def test_the_sums_that_close_the_debt_do_close_it():
    for levier in ("age", "cotisations"):
        x = regler("fr", C, levier, 150.0)
        assert projeter("fr", C, "central", ((levier, x),))[FIN].dette == pytest.approx(150, abs=0.2)
    assert regler("fr", C, "cotisations", 1000.0) == 0.0
    assert regler("fr", C, "cotisations", -500.0) is None


def test_levies_on_work_spare_the_old_and_levies_on_spending_do_not():
    effets = {x.levier: x.effets for x in issues("fr", C, 150.0)}
    assert abs(effets["cotisations"][1950]) < 1_000 < abs(effets["tva"][1950])
    assert effets["cotisations"][2010] < effets["cotisations"][1980] < effets["cotisations"][1970]


def test_accounts_stop_with_life_and_leave_out_the_past():
    vieux, jeune = compte(P, 1950), compte(P, 2030)
    assert set(vieux) == set(DEPENSES + RECETTES)
    assert vieux["ecole"] == 0 < jeune["ecole"]
    assert -jeune["travail"] > 20 * -vieux["travail"]
    assert compte(P, 1910)["retraites"] == 0  # past the last age


def test_most_published_projections_are_found_and_the_misses_are_known():
    tous = controles()
    manques = {x.nom for x in tous if not x.tenu}
    assert manques == {
        "Dépenses de retraite, 2070",
        "Pension moyenne relative aux salaires, 2055",
        "Reçu moins payé, moins de 25 ans",
    }
    assert len([x for x in tous if not x.cale]) == 25


def test_rates_that_follow_debt_were_tried_and_stay_out():
    """Unlinked by default: published figures are found without it, and the deficit of 2050 is lost with the lowest study."""
    sans, avec = P[2050], projeter("fr", lire_choix({"reaction_taux": 0.7}))[2050]
    assert C.reaction_taux == 0
    assert abs(-sans.solde - 8.2) < 0.5 < abs(-avec.solde - 8.2)
    assert sans.solde_primaire == pytest.approx(avec.solde_primaire, abs=0.01) and avec.dette > sans.dette


def test_choices_state_their_origin_and_stay_in_their_range():
    for r in lire_reactions().values():
        assert r.origine in {"étude", "calée", "choix", "loi"} and r.source
        assert r.plage[0] <= r.valeur <= r.plage[1]


def test_a_reform_is_read_by_year_of_birth():
    r = lire_reforme(RACINE / "reformes" / "cotisations-contre-tva.toml")
    effets, points = selon_la_naissance_reforme(r)
    assert tuple(effets) == NAISSANCES
    assert effets[1950] < effets[2000]  # retired people pay VAT and gain nothing on contributions
    assert abs(points) < 0.5  # it pays for itself


def test_effects_are_proportional_to_amounts():
    un, dette = selon_la_naissance("fr", {"consommation": (0.0, 0.0, 0.5)})
    deux, double = selon_la_naissance("fr", {"consommation": (0.0, 0.0, 1.0)})
    assert double == pytest.approx(2 * dette)
    assert all(deux[b] == pytest.approx(2 * un[b]) for b in un)


@pytest.mark.parametrize(
    "options",
    [[], ["issues", "cible=150"], ["comptes"], ["choix"], ["controles"], ["sensibilites"], ["age=1", "tva=0.5"], ["population=vie_longue", "productivite=1"]],
)  # fmt: skip
def test_the_command_answers(options, capsys):
    assert lancer_generations(options) == 0
    assert len(capsys.readouterr().out.splitlines()) > 10


@pytest.mark.parametrize("options", [["inconnu"], ["age"], ["population=mars"], ["cible=100"], ["comptes", "age=1"], ["age=x"]])
def test_the_command_refuses_what_it_does_not_know(options):
    assert lancer_generations(options) == 2
