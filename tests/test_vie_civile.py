"""Life events, identity papers and an election."""

from collections import Counter
from datetime import date

import pytest

from modules.demarches.guichet import lire_guichet, preparer
from modules.reglement import Irregularite
from modules.vie_civile.elections import BLANC, NUL, Bureau, ListeElectorale, attribuer, lire_election
from modules.vie_civile.exemple import REGLES, TOUR, voter
from modules.vie_civile.titres import demander, lire_titres

ELECTION = lire_election(REGLES / "fr-elections-municipales.toml")
TITRES = lire_titres(REGLES / "fr-titres.toml")
NE = date(1980, 1, 1)


@pytest.mark.parametrize("naissance, limite", [((2024, 6, 3), 10), ((2024, 6, 4), 10), ((2024, 6, 7), 12)])
def test_the_ministry_s_own_examples_of_a_birth(naissance, limite):
    g = lire_guichet(REGLES / "fr-naissance.toml")
    (e,) = preparer(g, {"maries": True, "reconnu": False}, date(*naissance))
    assert e.finir == date(2024, 6, limite)


def test_a_move_and_a_death():
    tout = {"locataire": True, "preavis_court": False, "vehicule": True, "trois_enfants": True}
    etapes = {e.formalite.code: e.finir for e in preparer(lire_guichet(REGLES / "fr-demenagement.toml"), tout, date(2027, 6, 1))}
    assert etapes == {"conge": date(2027, 2, 28), "carte_grise": date(2027, 7, 1), "prime": date(2027, 12, 1)}
    g = lire_guichet(REGLES / "fr-deces.toml")
    assert {e.formalite.code for e in preparer(g, {"etablissement": True, "succession": True}, date(2027, 1, 1))} == {
        "declaration_etablissement",
        "succession",
    }


@pytest.mark.parametrize(
    "titre, naissance, perdu, prix, fin",
    [
        ("passeport", date(2012, 1, 12), False, 17, 2032),
        ("passeport", date(2012, 1, 11), False, 42, 2032),  # fifteen that very day
        ("passeport", date(2009, 1, 11), False, 86, 2037),
        ("carte", NE, False, 0, 2037),
        ("carte", NE, True, 25, 2037),
    ],
)
def test_the_price_of_papers(titre, naissance, perdu, prix, fin):
    d = demander(TITRES, titre, naissance, date(2027, 1, 11), perdu)
    assert (d.prix, d.valable_jusquau) == (prix, date(fin, 1, 11)) and bool(d.creance) == bool(prix)


# --- Elections


def test_the_dates_published_for_april_2027():
    assert ELECTION.limite(date(2027, 4, 11)) == date(2027, 3, 5)
    assert ELECTION.limite(date(2027, 4, 11), derogation=True) == date(2027, 4, 1)


def liste():
    x = ListeElectorale(ELECTION, TOUR)
    for n in range(4):
        x.inscrire(date(2031, 1, 1), f"e{n}", NE)
    return x


def test_registering_in_time():
    x, limite = liste(), ELECTION.limite(TOUR)
    x.inscrire(limite, "a", NE)
    with pytest.raises(Irregularite, match="pris fin"):
        x.inscrire(date(2032, 2, 20), "b", NE)
    x.inscrire(date(2032, 2, 20), "b", date(2014, 3, 14), derogation="Majorité")
    assert x.peut_voter("b", TOUR) and not x.peut_voter("b", date(2032, 3, 13))


def test_nobody_is_taken_off_without_being_told():
    x = liste()
    with pytest.raises(Irregularite, match="prévenue"):
        x.radier(date(2032, 1, 5), "e1", "Déménagement", "mairie", prevenue_le=date(2032, 1, 1))
    x.radier(date(2032, 1, 9), "e1", "Déménagement", "mairie", prevenue_le=date(2032, 1, 1))
    assert not x.peut_voter("e1", TOUR)
    x.retablir(TOUR, "e1", "Jugement du tribunal")
    assert x.peut_voter("e1", TOUR)


def test_one_person_one_vote():
    b = Bureau(liste(), TOUR, ("A", "B"))
    b.donner_procuration("e1", "e0")
    with pytest.raises(Irregularite, match="assez"):
        b.donner_procuration("e2", "e0")
    b.voter("e0", "A")
    b.voter("e1", "Z", porteur="e0")
    for electeur, porteur in (("e0", None), ("e2", "e0"), ("inconnu", None)):
        with pytest.raises(Irregularite):
            b.voter(electeur, "A", porteur)
    assert b.depouiller() == {"A": 1, NUL: 1}
    with pytest.raises(Irregularite, match="clos"):
        b.voter("e3", "A")


def test_the_box_does_not_tell_who_voted_what():
    b = voter()
    assert not any(e in str(b._urne) for e in b.emarges) and "_urne" not in repr(b)
    assert b.depouiller() == Counter({"Ensemble": 21, "Demain": 12, "Autrement": 5, BLANC: 2})


def test_a_majority_gives_half_the_seats_then_shares_the_rest():
    # 15 seats: 8 to the leader, then 7 by highest averages: 600, 300, 250, 200, 150, 125, 120.
    r = attribuer(ELECTION, {"A": 600, "B": 250, "C": 110, "D": 40, BLANC: 99}, 15)
    assert r.exprimes == 1000 and r.sieges == {"A": 13, "B": 2} and sum(r.sieges.values()) == 15


def test_without_a_majority_the_lists_above_ten_percent_stay():
    voix = {"A": 500, "B": 300, "C": 100, "D": 99, "E": 1}
    assert attribuer(ELECTION, voix, 15).second_tour == ("A", "B", "C")
    seconds = attribuer(ELECTION, voix, 15, tour=2).sieges
    assert seconds["A"] > seconds["B"] > 0 and sum(seconds.values()) == 15


def test_half_of_an_odd_number_of_seats():
    unique = {"A": 10}
    assert attribuer(ELECTION, unique, 7).sieges == {"A": 7}
    assert attribuer(ELECTION, {"A": 51, "B": 49}, 3).sieges == {"A": 2, "B": 1}
    assert attribuer(ELECTION, {"A": 51, "B": 49}, 5).sieges == {"A": 4, "B": 1}
    with pytest.raises(Irregularite, match="égalité"):
        attribuer(ELECTION, {"A": 50, "B": 50}, 5, tour=2)
