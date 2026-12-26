from datetime import date

import pytest

from modules.dette_publique.scenarios import RACINE
from modules.droits.mandats import DROITS, Delegation, Mandat, Mandats, ReglesDroits, Representation, lire_droits
from modules.reglement import Irregularite

FICHIERS = sorted((RACINE / "regles" / "droits").glob("*.toml"))
R = lire_droits(RACINE / "regles" / "droits" / "exemple-groupe.toml")
J = date(2027, 1, 11)


def groupe():
    return Mandats(R, [Mandat("m1", "a", "organisateur", J), Mandat("m2", "a", "membre", J)])


@pytest.mark.parametrize("chemin", FICHIERS, ids=lambda c: c.stem)
def test_every_rule_file_leaves_no_right_without_a_holder(chemin):
    r = lire_droits(chemin)
    assert {d for role in r.roles.values() for d in role["droits"]} == set(DROITS)


def test_rights_follow_the_dates_of_the_mandate():
    m = groupe()
    m.donner(Mandat("m3", "b", "presidence", date(2027, 2, 1), date(2027, 3, 1)))
    assert [m.peut("b", "presider", date(2027, *j)) for j in ((1, 31), (2, 1), (2, 28), (3, 1))] == [False, True, True, False]
    with pytest.raises(Irregularite, match="présider"):
        m.exiger("a", "presider", J)


def test_an_ended_mandate_still_tells_who_was_entitled():
    m = groupe()
    m.clore(["m2"], date(2027, 6, 1))
    assert m.titulaires("voter", date(2027, 5, 31)) == ["a"] and m.titulaires("voter", date(2027, 6, 1)) == []


def test_the_last_organiser_stays():
    m = groupe()
    with pytest.raises(Irregularite, match="au moins une personne"):
        m.clore(["m1"], J)
    m.donner(Mandat("m3", "b", "organisateur", J, date(2027, 6, 1)))
    with pytest.raises(Irregularite):  # the other one leaves soon
        m.clore(["m1"], J)
    m.donner(Mandat("m4", "c", "organisateur", J))
    m.clore(["m1", "m2"], J)
    assert not m.peut("a", "lire", J) and m.de("a", J) == []


def test_the_same_role_is_not_given_twice_at_once():
    m = groupe()
    with pytest.raises(Irregularite, match="déjà"):
        m.donner(Mandat("m3", "a", "membre", date(2027, 5, 1)))
    m.clore(["m2"], J)
    m.donner(Mandat("m3", "a", "membre", J))  # withdrawn by mistake, given back the same day
    assert m.peut("a", "voter", J)


def test_a_founder_who_cannot_organise_is_refused():
    with pytest.raises(ValueError, match="organise"):
        ReglesDroits("x", "y", {"membre": {"nom": "Membre", "droits": ["voter"]}}, ("membre",))


def test_a_delegation_lends_a_right_for_a_time_and_goes_no_further():
    m, juin = groupe(), date(2027, 6, 1)
    m.donner(Mandat("m3", "a", "presidence", J))
    m.deleguer(Delegation("d1", "a", "b", ("signer",), J, juin))
    assert m.delegant("b", "signer", J) == "a" and m.delegant("a", "signer", J) is None
    assert m.peut("b", "signer", J) and not m.peut("b", "signer", juin) and not m.peut("b", "presider", J)
    with pytest.raises(Irregularite, match="son propre rôle"):
        m.deleguer(Delegation("d2", "b", "c", ("signer",), J, juin))
    with pytest.raises(Irregularite, match="déjà cette délégation"):
        m.deleguer(Delegation("d2", "a", "b", ("signer",), date(2027, 5, 1), date(2027, 7, 1)))
    with pytest.raises(Irregularite, match="11/01/2028"):
        m.deleguer(Delegation("d2", "a", "c", ("signer",), J, date(2028, 1, 12)))
    for droit in ("voter", "organiser"):
        with pytest.raises(Irregularite, match="ne permettent pas"):
            m.deleguer(Delegation("d2", "a", "c", (droit,), J, juin))
    m.clore(["m3"], date(2027, 3, 1))
    assert not m.peut("b", "signer", date(2027, 3, 1))  # whoever lent it no longer has it


def test_the_vote_cannot_be_made_delegable():
    with pytest.raises(ValueError, match="voter"):
        ReglesDroits("x", "x", R.roles, R.fondateur, ("voter",))


def test_an_organisation_is_a_member_that_people_act_for():
    m = groupe()
    m.organisations.add("club")
    m.donner(Mandat("m3", "club", "membre", J))
    with pytest.raises(Irregularite, match="revient à une personne"):
        m.donner(Mandat("m4", "club", "presidence", J))
    m.representer(Representation("d1", "club", "b", J, date(2027, 2, 1)))
    m.representer(Representation("d2", "club", "c", J))
    assert m.representees("b", J) == ["club"] and m.representees("b", date(2027, 2, 1)) == []
    m.cesser(["d2"], date(2027, 1, 20))
    assert m.representees("c", date(2027, 1, 19)) == ["club"] and m.representees("c", date(2027, 1, 20)) == []
    assert not m.peut("b", "voter", J)  # the vote is the club's, not their own
