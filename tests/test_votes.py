from fractions import Fraction
from itertools import permutations

import pytest

from modules.deliberation.votes import (
    A_REPRENDRE,
    ADOPTE,
    REJETE,
    Classement,
    Condition,
    Consensus,
    Departage,
    Election,
    Majorite,
    classer,
    elire,
    lire_regle,
    rechercher_consensus,
    trancher,
)
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite

VOTES = RACINE / "regles" / "votes"


def regle(nom):
    return lire_regle(VOTES / f"{nom}.toml")


def scrutin(pour, contre, abstention=0, absents=0):
    """Ballots and members, named v0, v1..."""
    choix = ["pour"] * pour + ["contre"] * contre + ["abstention"] * abstention
    return {f"v{i}": c for i, c in enumerate(choix)}, [f"v{i}" for i in range(len(choix) + absents)]


@pytest.mark.parametrize("chemin", sorted(VOTES.glob("*.toml")), ids=lambda c: c.stem)
def test_every_rule_file_reads_and_its_fallback_exists(chemin):
    r = lire_regle(chemin)
    if getattr(r, "repli", None):
        assert isinstance(regle(r.repli), Majorite)


@pytest.mark.parametrize(
    ("nom", "voix", "issue"),
    [
        ("fr-deliberation-communale", (2, 1, 20), ADOPTE),  # abstentions are not votes cast
        ("fr-motion-de-censure", (289, 0, 0, 288), ADOPTE),  # 577 seats
        ("fr-motion-de-censure", (288, 0, 0, 289), REJETE),
        ("fr-revision-congres", (60, 40), ADOPTE),  # exactly three fifths is enough
        ("fr-revision-congres", (59, 41), REJETE),
        ("kr-assemblee-nationale", (76, 60, 15, 149), ADOPTE),  # 151 of 300 present, 76 is more than half
        ("kr-assemblee-nationale", (75, 60, 16, 149), REJETE),  # abstentions weigh against here
        ("kr-assemblee-nationale", (150, 0, 0, 150), REJETE),  # half the members is not a majority present
        ("kr-revision-assemblee", (200, 0, 0, 100), ADOPTE),
        ("kr-revision-assemblee", (199, 1, 0, 100), REJETE),
        ("de-bundestag", (100, 100, 5), REJETE),  # a tie rejects
        ("ue-unanimite", (20, 0, 7), ADOPTE),
        ("ue-unanimite", (26, 1), REJETE),
    ],
)
def test_real_thresholds_at_the_edge(nom, voix, issue):
    assert trancher(regle(nom), *scrutin(*voix)).issue == issue


def test_the_same_ballots_decide_differently_from_one_country_to_another():
    bulletins, membres = scrutin(40, 30, 40)
    assert trancher(regle("de-bundestag"), bulletins, membres).adopte
    assert not trancher(regle("kr-assemblee-nationale"), bulletins, membres).adopte


def test_the_chair_settles_a_tie_unless_the_ballot_is_secret():
    r, (bulletins, membres) = regle("fr-deliberation-communale"), scrutin(3, 3, 1)
    assert trancher(r, bulletins, membres, president="v0").issue == ADOPTE
    assert trancher(r, bulletins, membres, president="v3").issue == REJETE
    assert trancher(r, bulletins, membres, president="v6").issue == REJETE  # the chair abstained
    assert trancher(r, bulletins, membres, president="v0", secret=True).issue == REJETE


def test_double_majority_and_blocking_minority():
    # 27 states, three of them holding 60 % of the population
    membres = {f"e{i}": {"population": 200 if i < 3 else 400 // 24} for i in range(27)}
    r = regle("ue-majorite-qualifiee")
    trois_grands_contre = {e: "contre" if i < 3 else "pour" for i, e in enumerate(membres)}
    resultat = trancher(r, trois_grands_contre, membres)
    assert resultat.adopte and "moins de 4" in resultat.etapes[1]
    assert not trancher(r, trois_grands_contre | {"e3": "abstention"}, membres).adopte  # abstaining helps to block
    quinze = {e: "pour" if i < 15 else "contre" for i, e in enumerate(membres)}
    assert trancher(r, quinze, membres).adopte
    assert not trancher(r, quinze | {"e14": "contre"}, membres).adopte  # 14 of 27 is under 55 %


def test_a_weight_that_nobody_gave_is_refused():
    with pytest.raises(ValueError, match="population"):
        trancher(regle("ue-majorite-qualifiee"), *scrutin(20, 7))


def test_nothing_is_adopted_without_a_vote_in_favour():
    assert not trancher(Majorite("x", "y", (Condition("0", strict=False),)), *scrutin(0, 0, 5)).adopte
    assert not trancher(regle("fr-deliberation-communale"), {}, ["a"]).adopte


def test_strangers_and_unknown_ballots_are_refused():
    r = regle("de-bundestag")
    with pytest.raises(Irregularite, match="droit de vote : x"):
        trancher(r, {"x": "pour"}, ["a"])
    with pytest.raises(Irregularite, match="oui"):
        trancher(r, {"a": "oui"}, ["a"])


def test_nomination_in_three_rounds():
    r = regle("fr-nomination-communale")
    egaux = ["A", "A", "B", "B", "C", None]
    assert elire(r, 1, egaux).issue is None
    assert elire(r, 1, ["A", "A", "B", None, None]).issue == "A"
    assert elire(r, 3, egaux, Departage(ordre=("B", "A", "C"))).issue == "B"
    with pytest.raises(Irregularite):
        elire(r, 4, egaux)


def test_an_unsettled_tie_is_reported():
    r = Election("x", "y", ("relative",))
    resultat = elire(r, 1, ["A", "B"])
    assert (resultat.issue, resultat.ex_aequo) == (None, ("A", "B"))


# The usual example of Tennessee: three methods, and what each one retains.
CAPITALES = (
    [["Memphis", "Nashville", "Chattanooga", "Knoxville"]] * 42
    + [["Nashville", "Chattanooga", "Knoxville", "Memphis"]] * 26
    + [["Chattanooga", "Knoxville", "Nashville", "Memphis"]] * 15
    + [["Knoxville", "Chattanooga", "Nashville", "Memphis"]] * 17
)


@pytest.mark.parametrize(("calcul", "gagnant"), [("alternatif", "Knoxville"), ("condorcet", "Nashville"), ("borda", "Nashville")])
def test_each_ranking_method_on_a_known_case(calcul, gagnant):
    assert classer(regle(f"exemple-classement-{calcul}"), CAPITALES[0], CAPITALES).issue == gagnant


def test_borda_points_on_a_known_case():
    r = classer(Classement("x", "y", "borda"), CAPITALES[0], CAPITALES)
    assert r.decompte == {"Nashville": "194", "Chattanooga": "173", "Memphis": "126", "Knoxville": "107"}


def test_schulze_on_the_case_published_with_the_method():
    # Schulze's own example: 45 voters, no option beats all others, and E wins
    groupes = {"ACBED": 5, "ADECB": 5, "BEDAC": 8, "CABED": 3, "CAEBD": 7, "CBADE": 2, "DCEBA": 7, "EBADC": 8}
    bulletins = [list(b) for b, n in groupes.items() for _ in range(n)]
    r = classer(Classement("x", "y", "condorcet"), "ABCDE", bulletins)
    assert r.issue == "E" and "Schulze" in r.motif


@pytest.mark.parametrize("calcul", ["alternatif", "condorcet", "borda"])
def test_a_perfect_cycle_is_a_tie_and_a_public_draw_settles_it(calcul):
    cycle = [list("ABC"), list("BCA"), list("CAB")]
    muet = Classement("x", "y", calcul)
    assert classer(muet, "ABC", cycle).ex_aequo == ("A", "B", "C")
    tire = Classement("x", "y", calcul, ("premiers_choix", "tirage"))
    assert classer(tire, "ABC", cycle).issue is None  # no seed yet
    issues = {
        classer(tire, o, b, Departage(graine="24 décembre")).issue for o in permutations("ABC") for b in permutations(cycle)
    }
    assert len(issues) == 1 and issues < set("ABC")  # the order of options and ballots changes nothing
    assert len({classer(tire, "ABC", cycle, Departage(graine=str(g))).issue for g in range(30)}) == 3


def test_ballots_may_leave_options_out():
    r = Classement("x", "y", "alternatif")
    assert classer(r, "ABC", [["A"], ["A"], ["B"], ["C", "B"], ["B"], []]).issue == "B"
    assert classer(Classement("x", "y", "borda"), "ABC", [["A"]]).decompte == {"A": "2", "B": "1/2", "C": "1/2"}
    with pytest.raises(Irregularite):
        classer(r, "ABC", [["A", "A"]])


def test_consensus_reworks_then_votes():
    r, membres = regle("exemple-consensus"), "abcd"
    avis = {"a": "accord", "b": "accord", "c": "réserve", "d": "objection"}
    assert rechercher_consensus(r, 1, avis, membres).issue == ADOPTE  # no reason given: a reservation
    motifs = {"d": "Trop cher"}
    bloque = rechercher_consensus(r, 1, avis, membres, motifs)
    assert bloque.issue == A_REPRENDRE and bloque.etapes == ("d : Trop cher",)
    assert "deux-tiers" in rechercher_consensus(r, 3, avis, membres, motifs).motif
    assert rechercher_consensus(Consensus("x", "y"), 1, avis, membres, motifs).issue == REJETE
    assert rechercher_consensus(r, 1, {"a": "accord"}, membres).issue == A_REPRENDRE  # one of four agrees


@pytest.mark.parametrize(
    "faute",
    [
        "conditions = [{ part = 0.6 }]",
        'conditions = [{ part = "3/2" }]',
        'conditions = [{ part = "1/2", base = "habitants" }]',
        'conditions = [{ part = "1/2", seuil = 3 }]',
        'conditions = [{ part = "2/3" }]\nvoix_preponderante = true',
        "conditions = []",
    ],
)
def test_a_wrong_rule_is_refused(tmp_path, faute):
    chemin = tmp_path / "r.toml"
    chemin.write_text(f'nom = "x"\nsource = "y"\nmethode = "majorite"\n{faute}\n', encoding="utf-8")
    with pytest.raises(ValueError):
        lire_regle(chemin)


def test_shares_are_exact():
    assert trancher(Majorite("x", "y", (Condition(Fraction(1, 3), strict=False),)), *scrutin(1, 2)).adopte
