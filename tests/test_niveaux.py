"""Standards of living read in Insee's tables, and what new rules do to poverty."""

from pathlib import Path

import pytest

from modules.foyers.echantillon import PRESTATIONS
from modules.foyers.niveaux import TYPES, Place, comparer, forme, mesurer, niveau, places, publies, retirer
from modules.foyers.pauvrete import controles, epreuve, lancer_pauvrete

RACINE = Path(__file__).parents[1]
PRIME = RACINE / "reformes" / "regles" / "prime-doublee.toml"
RANGS = [(i + 0.5) / 4000 for i in range(4000)]


def test_the_shape_of_the_whole_population_finds_its_points_and_its_two_ends():
    f, _ = forme()
    e = publies()["ensemble"]
    for k, v in e["centiles"].items():
        assert f(int(k) / 100) == pytest.approx(v)
    tenth = [f(u) for u in RANGS if u < 0.1], [f(u) for u in RANGS if u > 0.9]
    assert sum(tenth[0]) / len(tenth[0]) == pytest.approx(e["moyenne_basse"], rel=0.01)
    assert sum(tenth[1]) / len(tenth[1]) == pytest.approx(e["moyenne_haute"], rel=0.02)


@pytest.mark.parametrize("t", dict.fromkeys(TYPES.values()))
def test_each_kind_of_family_finds_its_median_mean_and_poor(t):
    f, x = niveau(t), publies()["types"][t]
    vus = [f(u) for u in RANGS]
    assert vus == sorted(vus)
    assert f(0.5) == pytest.approx(x["mediane"])
    assert f(x["sous_60"] / 100) == pytest.approx(0.6 * publies()["ensemble"]["centiles"]["50"])
    assert sum(vus) / len(vus) == pytest.approx(x["moyenne"], rel=0.005)


def test_people_are_as_many_as_published():
    p = publies()["types"]
    for t in dict.fromkeys(TYPES.values()):
        assert sum(x.personnes for x in places() if x.type == t) == pytest.approx(p[t]["personnes"])


def test_the_published_tables_are_consistent_with_each_other():
    p = publies()
    pauvres = sum(t["personnes"] * t["sous_60"] for t in p["types"].values()) / sum(t["personnes"] for t in p["types"].values())
    assert pauvres == pytest.approx(p["ensemble"]["pauvrete"], abs=0.1)


def test_indicators_on_a_country_small_enough_to_count_by_hand():
    e = mesurer([Place(0, "seul", 1, 10), Place(1, "seul", 1, 20), Place(2, "seul", 1, 30)])
    assert (e.mediane, e.pauvres) == (20, 1)
    assert e.gini == pytest.approx(2 / 9)
    assert mesurer([Place(0, "seul", 1, 10)] * 4).gini == pytest.approx(0)


def test_nothing_changes_when_no_rule_does():
    x = comparer("fr")
    assert x.avant == x.apres
    assert x.seuil_fixe == x.avant.pauvrete
    assert set(x.par_dixieme) == {0.0}


def test_more_money_for_workers_lowers_poverty_at_the_line_of_before():
    x = comparer("fr", PRIME)
    assert all(g > 0 for g in x.par_dixieme)
    assert x.seuil_fixe < x.avant.pauvrete
    assert x.seuil_fixe < x.apres.pauvrete  # the line moves up with the median


def test_removing_benefits_one_after_the_other_makes_more_people_poor():
    un = retirer("fr", ("rsa",)).apres.pauvrete
    deux = retirer("fr", ("rsa", "prime_activite")).apres.pauvrete
    assert retirer("fr", ("rsa",)).avant.pauvrete < un < deux < retirer("fr", PRESTATIONS).apres.pauvrete


def test_a_small_change_simulated_by_insee_is_found_in_the_poorest_tenths():
    x, publie = epreuve("fr", "prime_2025"), publies()["epreuves"]["prime_2025"]
    for obtenu, attendu in zip(x.par_dixieme[:4], publie["par_dixieme"], strict=False):
        assert obtenu == pytest.approx(attendu, abs=10)


def test_the_checks_that_fail_are_known():
    """Seven of fourteen hold. Written in the README: change both together."""
    tous = controles()
    assert [c.tenu for c in tous] == [True, True, False, False, True, True, True, False, False, True, True, False, False, False]


@pytest.mark.parametrize("options", [[], ["controles"], [str(PRIME)], ["sans=rsa,prime_activite"]])
def test_the_command_answers(options, capsys):
    assert lancer_pauvrete(options) == 0
    assert len(capsys.readouterr().out) > 200


@pytest.mark.parametrize("options", [["sans=chocolat"], ["sans=rsa", "controles"], ["rien.toml"]])
def test_a_wrong_request_is_refused(options, capsys):
    assert lancer_pauvrete(options) == 2
    assert capsys.readouterr().out
