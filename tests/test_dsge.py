"""The model that looks ahead: its equations hold, and what theory says of it is true."""

import pytest

from modules.circuit.economie import lire_economie
from modules.circuit.modele import MESURES
from modules.dsge.commande import lancer_dsge
from modules.dsge.lecture import comparaison, lire_variantes, reponse
from modules.dsge.modele import (
    CHOCS,
    RANG,
    VARIABLES,
    a_long_terme,
    lire_choix,
    lire_reactions,
    resoudre_modele,
    simuler,
    systeme,
)
from modules.dsge.resolution import SansSolution, solution
from modules.plans.hypotheses import RACINE


def test_a_small_model_is_solved_as_by_hand():
    """x(t) = 0.5·x(t+1) + z(t), with z = 1 for ever: x = 2. Known two periods ahead, half as much each period before."""
    s = solution([[0.0]], [[-1.0]], [[0.5]], [[1.0]])
    assert s.trajectoire([[1.0]], 3) == [[pytest.approx(2)]] * 3
    assert s.trajectoire([[0.0], [0.0], [1.0]], 3) == [[pytest.approx(x)] for x in (0.5, 1.0, 2.0)]


def test_a_model_with_many_paths_is_refused():
    with pytest.raises(SansSolution):
        solution([[0.0]], [[-1.0]], [[2.0]], [[1.0]])


@pytest.mark.parametrize("financement", ["forfait", "travail", "depenses"])
def test_every_equation_holds_every_quarter(financement):
    c = lire_choix({"financement": financement})
    s, resolu = systeme(lire_economie("fr"), c), resoudre_modele("fr", c)
    chocs = [[0.0] * len(CHOCS)] * 3 + [[1.0, 0.5, -0.3, 0.2, 0.7, -1.0, 0.4]]
    x = [[0.0] * len(VARIABLES), *resolu.trajectoire(chocs, 40)]
    for t in range(1, 40):
        z = chocs[min(t - 1, 3)]
        for a, b, c_, d in zip(s.a, s.b, s.c, s.d, strict=True):
            reste = sum(
                u * v for ligne, y in ((a, x[t - 1]), (b, x[t]), (c_, x[t + 1]), (d, z)) for u, v in zip(ligne, y, strict=True)
            )
            assert abs(reste) < 1e-6
    loin, terme = resolu.trajectoire(chocs, 6000)[-1], resolu.long_terme(chocs[-1])
    assert loin == pytest.approx(terme, abs=1e-3)


def test_money_given_by_the_state_changes_nothing_when_everyone_saves():
    """Ricardian equivalence: households know they will pay it back. It fails as soon as some spend all they earn."""
    sans = simuler("fr", lire_choix({"part_contraints": 0.0}), {"prestations": (1.0,)}, 5)
    assert all(abs(e.pib) < 1e-6 and abs(e.consommation) < 1e-6 for e in sans)
    assert simuler("fr", lire_choix(), {"prestations": (1.0,)}, 1)[0].pib > 0.1


def test_what_is_announced_acts_before_it_starts():
    annonce = simuler("fr", lire_choix(), {"tva": (0.0, 0.0, 1.0)}, 3)
    assert abs(annonce[0].pib) > 0.01


def test_a_debt_always_comes_back_under_control():
    for m in MESURES:
        assert abs(a_long_terme("fr", lire_choix(), {m: 1.0}).dette) < 30


def test_who_pays_changes_the_long_run():
    travail = a_long_terme("fr", lire_choix({"financement": "travail"}), {"fonctionnement": 1.0}).pib
    assert travail < 0 < a_long_terme("fr", lire_choix(), {"fonctionnement": 1.0}).pib


def test_the_model_holds_at_both_ends_of_every_range():
    for r in lire_reactions().values():
        assert r.plage[0] <= r.valeur <= r.plage[1]
        for x in r.plage:
            resoudre_modele("fr", lire_choix({r.cle: x}))


def test_published_models_are_mostly_found_again_and_failures_stay_visible():
    etats = [x.etat for x in comparaison("fr").lignes]
    assert etats.count("ok") >= 0.5 * len(etats)
    assert "echec" in etats
    page = (RACINE / "ecran" / "simulateur.html").read_text(encoding="utf-8")
    assert f"{etats.count('ok')} des {len(etats)} résultats" in page
    assert all(v.url.startswith("https://") and v.mesure in MESURES for v in lire_variantes())


def test_surprises_add_up():
    une = reponse("fr", [("tva", 0, 1.0)], 6)
    deux = reponse("fr", [("tva", 0, 1.0), ("tva", 2, -1.0)], 6)
    assert deux[1] == pytest.approx(une[1])
    assert deux[4][0] == pytest.approx(une[4][0] - une[2][0])


@pytest.mark.parametrize(
    "options", [[], ["tva"], ["choix"], ["controles"], ["tva=-0,5", "part_contraints=0,2"], ["sensibilites", "tva"]]
)
def test_every_command_answers(options, capsys):
    assert lancer_dsge(options) == 0
    assert "nan" not in capsys.readouterr().out.split()


@pytest.mark.parametrize("options", [["inconnue=1"], ["prix_figes"], ["financement=loto"], ["tva", "prix_figes=1"]])
def test_choices_that_make_no_sense_are_refused(options):
    assert lancer_dsge(options) == 2


def test_every_unknown_has_a_place():
    assert len(RANG) == len(VARIABLES)
