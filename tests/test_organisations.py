from datetime import date

import pytest

from modules.organisations.commande import lancer_organisations
from modules.organisations.votes import blocage, parts, voter
from modules.reglement import Irregularite
from packs.organisations.lecture import etats, organisations

JOUR = date(2026, 12, 26)
ONU, FMI, UE, OTAN, OMC = (organisations()[c] for c in ("onu", "fmi", "ue", "otan", "omc"))


@pytest.mark.parametrize("code", organisations())
def test_every_organisation_is_sound(code):
    assert organisations()[code].erreurs() == []


@pytest.mark.parametrize(("o", "membres"), [(ONU, 193), (FMI, 191), (UE, 27), (OTAN, 32), (OMC, 166)])
def test_membership_matches_what_each_publishes(o, membres):
    assert len(o.membres(JOUR)) == membres


@pytest.mark.parametrize(("o", "total"), [(ONU, 3201.464), (UE, 184460.213), (OTAN, 5148.2), (OMC, 203.1)])
def test_contributions_add_up_to_the_published_total(o, total):
    assert sum(o.contributions()[1].values()) == pytest.approx(total, abs=0.001)


def test_membership_depends_on_the_day():
    assert "gb" in UE.membres(date(2020, 1, 31)) and "gb" not in UE.membres(date(2020, 2, 1))
    assert "se" not in OTAN.membres(date(2024, 3, 6)) and "se" in OTAN.membres(date(2024, 3, 7))


@pytest.mark.parametrize("jour", [date(2026, 7, 1), date(2027, 7, 1)])
def test_the_security_council_always_has_fifteen_members(jour):
    assert len(ONU.membres(jour, "conseil_securite")) == 15


def test_a_permanent_member_can_veto_but_its_abstention_does_not():
    assert not voter(ONU, "resolution_conseil", JOUR, contre=["ru"]).adopte
    assert voter(ONU, "resolution_conseil", JOUR, abstention=["ru", "cn"]).adopte
    assert voter(ONU, "resolution_conseil", JOUR, contre=["dk"]).adopte
    assert voter(ONU, "procedure_conseil", JOUR, contre=["ru"]).adopte
    assert not voter(ONU, "resolution_conseil", JOUR, abstention=["cn", "dk", "fr", "gb", "gr", "lv", "pk"]).adopte


def test_only_the_united_states_can_block_a_change_of_imf_quotas_alone():
    assert blocage(FMI, "quotes", JOUR).seuls == ("us",)
    assert blocage(FMI, "remuneration", JOUR).seuls == ()


def test_four_states_are_needed_to_block_a_qualified_majority():
    assert blocage(UE, "majorite_qualifiee", JOUR).coalition == ("de", "fr", "it", "es")
    assert voter(UE, "majorite_qualifiee", JOUR, contre=["de", "fr", "it"]).adopte  # over 35 % of the population, but three
    assert parts(UE, "majorite_qualifiee", JOUR, "fr")["Population"] == pytest.approx(0.1518, abs=0.0001)


def test_the_smallest_blocking_group_is_the_smallest():
    for o, code in ((FMI, "remuneration"), (OMC, "derogation"), (ONU, "question_importante")):
        groupe = blocage(o, code, JOUR).coalition
        assert not voter(o, code, JOUR, contre=groupe).adopte
        assert voter(o, code, JOUR, contre=groupe[:-1]).adopte


def test_one_objection_stops_a_consensus():
    assert not voter(OTAN, "toute_decision", JOUR, contre=["hu"]).adopte
    assert voter(OTAN, "toute_decision", JOUR, abstention=["hu"]).adopte


def test_the_union_adds_no_vote_of_its_own_at_the_wto():
    assert sum(m["voix"] for m in OMC.electeurs("budget", JOUR).values()) == 165


def test_a_missing_weight_is_refused_rather_than_guessed():
    with pytest.raises(ValueError, match="population inconnue"):
        UE.electeurs("majorite_qualifiee", date(2019, 1, 1))


def test_only_members_vote():
    with pytest.raises(Irregularite):
        voter(UE, "unanimite", JOUR, contre=["us"])


def test_the_engine_s_countries_keep_their_codes():
    assert {"fr", "de", "it", "us", "jp", "kr"} <= set(etats())


def test_commands(capsys):
    for options in (
        [],
        ["onu"],
        ["fr"],
        ["kr", "jour=2027-01-01"],
        ["ue", "jour=2019-01-01"],
        ["vote", "fmi", "quotes", "contre=us"],
    ):
        assert lancer_organisations(options) == 0
    assert "Rejeté" in capsys.readouterr().out
    for options in (
        ["zz"],
        ["vote", "fmi", "rien"],
        ["vote", "zz", "rien"],
        ["jour=hier"],
        ["fr", "onu"],
        ["vote", "ue", "unanimite", "contre=us"],
    ):
        assert lancer_organisations(options) == 2
