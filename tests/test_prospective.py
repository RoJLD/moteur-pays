import tomllib
from dataclasses import replace
from pathlib import Path

import pytest

from modules.generations.modele import DEPART, FIN, lire_choix, projeter
from modules.prospective.commande import lancer_prospective
from modules.prospective.lecture import bilan, controles, poids_des_dimensions, reforme, selon_la_depense, une_par_une
from modules.prospective.modele import CENTRE, DIMENSIONS, Monde, _serie, brut, effort, mondes, simuler

RACINE = Path(__file__).parents[1]
CENTRAL = Monde("")


def test_the_central_world_is_the_projection_by_age_unchanged():
    assert simuler(CENTRAL).annees == projeter("fr", lire_choix({"productivite": 0.7}), "central").annees


def test_every_piece_and_every_world_says_what_it_is():
    for d in DIMENSIONS:
        assert CENTRE[d] in brut()[d]
        assert all(x["nom"] for x in brut()[d].values())
    assert all(x["source"] for d in ("climat", "productivite") for x in brut()[d].values())
    assert "fil_de_l_eau" in mondes()


def test_a_series_is_straight_between_its_years_and_flat_outside():
    s = _serie({"2030": 1.0, "2040": 3.0})
    assert (s[0], s[5], s[10], s[15], s[-1]) == (1.0, 1.0, 2.0, 3.0, 3.0)
    assert set(_serie(None)) == {0.0}


def test_activity_falls_by_the_share_lost_to_the_climate():
    perdu = simuler(replace(CENTRAL, climat="rechauffement"))
    for annee, perte in ((2050, 0.036), (2070, 0.036 + 0.034 * 20 / 50)):
        assert perdu[annee].pib / simuler(CENTRAL)[annee].pib == pytest.approx(1 - perte, abs=0.002)


def test_debt_ends_where_it_started_once_the_effort_is_made():
    for m in mondes().values():
        p = simuler(m, (("impots", effort(m)),))
        assert p[FIN].dette == pytest.approx(p[DEPART].dette, abs=0.01)


def test_the_effort_grows_when_spending_does_not_follow_activity():
    suit, tient = selon_la_depense(replace(CENTRAL, climat="rechauffement"))
    assert suit < effort(replace(CENTRAL, climat="rechauffement")) < tient
    assert selon_la_depense(CENTRAL)[0] == selon_la_depense(CENTRAL)[1]


def test_a_warmer_world_asks_for_more_and_a_more_productive_one_for_less():
    lignes = une_par_une()
    climat = {k: b.effort for k, b in lignes["climat"].items()}
    assert climat["stable"] < climat["rechauffement"] < climat["degats_forts"]
    prod = {k: b.effort for k, b in lignes["productivite"].items()}
    assert prod["stagnation"] > prod["basse"] > prod["centrale"] > prod["haute"]
    assert prod["centrale"] > prod["ia"] > prod["ia_forte"]


def test_gdp_per_head_counts_the_people_of_that_world():
    peu, beaucoup = (bilan(replace(CENTRAL, demographie=k)) for k in ("moins_de_migrations", "plus_de_migrations"))
    assert beaucoup.pib - peu.pib > 3 * (beaucoup.pib_par_habitant - peu.pib_par_habitant) > 0


def test_the_shares_of_the_three_dimensions_do_not_exceed_the_whole():
    parts, bas, haut = poids_des_dimensions()
    assert set(parts) == set(DIMENSIONS)
    assert 0.9 < sum(parts.values()) <= 1 + 1e-9
    assert bas < effort(CENTRAL) < haut


def test_a_costly_reform_adds_debt_and_effort_in_every_world():
    _, lignes = reforme(RACINE / "reformes/prime-doublee.toml")
    assert set(lignes) == set(mondes())
    assert all(dette > 0 and avec > sans for dette, sans, avec in lignes.values())


def test_the_check_that_fails_is_known():
    # Tolerance of a quarter set before the results. The miss is written in the README: change both together.
    assert {x.publie: x.tenu for x in controles()} == {-1.8: True, 25.0: False}


@pytest.mark.parametrize(
    "options",
    [
        [],
        ["pieces"],
        ["choix"],
        ["controles"],
        ["inaction"],
        ["climat=transition", "productivite=ia"],
        ["inaction", "depense_tenue=1"],
    ],
)
def test_the_command_answers(options, capsys):
    assert lancer_prospective(options) == 0
    assert len(capsys.readouterr().out) > 200


@pytest.mark.parametrize(
    "options",
    [
        ["climat=froid"],
        ["nulle_part"],
        ["inaction", "climat=stable"],
        ["pieces", "climat=stable"],
        ["depense_tenue=2"],
        ["reforme=rien.toml"],
    ],
)
def test_a_wrong_request_is_refused(options, capsys):
    assert lancer_prospective(options) == 2
    assert capsys.readouterr().out


def test_the_file_of_futures_can_be_read_on_its_own():
    x = tomllib.loads((RACINE / "hypotheses/prospective.toml").read_text(encoding="utf-8"))
    assert {"climat", "demographie", "productivite", "mondes", "publie"} <= set(x)
