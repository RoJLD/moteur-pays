from datetime import date
from fractions import Fraction
from itertools import product
from random import Random

import pytest

from modules.dette_publique.scenarios import RACINE
from modules.participation.budget import METHODES, repartir
from modules.participation.consultations import AVIS, ECHELLE, LIBRE, PLUSIEURS, UN, Question, compter, lire_reponses, separer
from modules.participation.regles import ReglesPetition, lire_participation
from modules.reglement import Delai, Irregularite

FICHIERS = sorted((RACINE / "regles" / "participation").glob("*.toml"))


@pytest.mark.parametrize("chemin", FICHIERS, ids=lambda c: c.stem)
def test_every_rule_file_reads(chemin):
    r = lire_participation(chemin)
    assert r.petition.duree.fin(date(2027, 1, 1)) > date(2027, 1, 1) and r.budget.methode in METHODES


def test_signatures_needed_are_rounded_up():
    r = ReglesPetition("1/10", Delai(mois=1), Delai(mois=1), minimum=2)
    assert [r.requis(n) for n in (1, 20, 21, 100)] == [2, 2, 3, 10]
    assert ReglesPetition("1/10", Delai(mois=1), Delai(mois=1), strict=True).requis(100) == 11


def test_a_majority_does_not_take_everything_with_equal_shares():
    """Six want three projects, four want another one. Each project costs 30 out of 100."""
    couts = {"a": 30, "b": 30, "c": 30, "d": 30}
    bulletins = [["a", "b", "c"]] * 6 + [["d"]] * 4
    assert repartir("majoritaire", 100, couts, bulletins).finances == ("a", "b", "c")
    r = repartir("parts_egales", 100, couts, bulletins)
    assert r.finances == ("a", "b", "d") and (r.depense, r.reste, r.servis) == (90, 10, 10)


def test_equal_shares_worked_by_hand():
    # 3 voters with 40 each. `a` (60) costs 30 to each of its two supporters, `b` (60) 20 to each of its three.
    r = repartir("parts_egales", 120, {"a": 60, "b": 60}, [["a", "b"], ["a", "b"], ["b"]])
    # After `b`, 20 are left to each: the supporters of `a` have 40 and cannot pay. The 60 left over then fund it.
    assert r.finances == ("b", "a") and r.completes == ("a",)
    # 1 and 2 have 50 each. `b` takes 10 from 1. For `a` (80), 1 gives the 40 left and 2 gives 40.
    r = repartir("parts_egales", 100, {"a": 80, "b": 10}, [["a", "b"], ["a"]])
    assert r.finances == ("a", "b") and r.depense == 90


def test_no_ballot_funds_nothing():
    for m in METHODES:
        assert repartir(m, 100, {"a": 10}, []).finances == ()
        assert repartir(m, 100, {"a": 10}, [[]]).finances == ()


def test_equal_shares_keep_their_promise():
    """If a group can pay for a project with its own shares alone, its members are not all left with nothing."""
    alea = Random(4)
    for _ in range(300):
        couts = {p: alea.randint(5, 60) for p in "abcd"}
        bulletins = [[p for p in couts if alea.random() < 0.4] for _ in range(alea.randint(1, 7))]
        r = repartir("parts_egales", 100, couts, bulletins)
        assert r.depense == sum(couts[p] for p in r.finances) <= 100
        assert all(couts[p] > r.reste or not r.voix[p] for p in couts if p not in r.finances)
        for p, cout in couts.items():
            siens = [b for b in bulletins if p in b]
            if siens and Fraction(100 * len(siens), len(bulletins)) >= cout:
                assert any(q in r.finances for b in siens for q in b)


def test_a_consultation_counts_and_unties_answers():
    q = [
        Question("Quel jour ?", UN, ("lundi", "mardi")),
        Question("Pour quoi ?", PLUSIEURS, ("a", "b")),
        Question("Avis ?", AVIS),
        Question("Autre ?", LIBRE),
    ]
    recues = [[["lundi"], ["a", "b"], [ECHELLE[4]], ["  Merci   bien "]], [["mardi"], ["b"], [], []], [["lundi"], [], [], ["Ah"]]]
    par_question = separer(q, [lire_reponses(q, r) for r in recues])
    assert compter(q[0], par_question[0]) == [("lundi", 2), ("mardi", 1)]
    assert compter(q[1], par_question[1]) == [("a", 1), ("b", 2)]
    assert compter(q[2], par_question[2])[4] == (ECHELLE[4], 1)
    assert par_question[3] == ["Ah", "Merci bien"]


def test_answers_out_of_the_questions_are_refused():
    q = [Question("Quel jour ?", UN, ("lundi", "mardi"))]
    for r in ([["jeudi"]], [["lundi", "mardi"]], [[]], [["lundi"], ["x"]]):
        with pytest.raises(Irregularite):
            lire_reponses(q, r)
    for genre, options in product((UN, PLUSIEURS), ((), ("x",), ("x", "x"))):
        with pytest.raises(Irregularite, match="deux réponses"):
            Question("?", genre, options)
