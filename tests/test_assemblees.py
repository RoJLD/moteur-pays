import json
from datetime import date

import pytest

from modules.deliberation.assemblees import (
    Convocation,
    Point,
    Seance,
    lire_assemblee,
    rediger,
    verifier_proces_verbal,
)
from modules.deliberation.votes import Departage, lire_regle
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite

REGLES = RACINE / "regles"
ELUS = [f"élu {i}" for i in range(1, 12)]  # 11 members, quorum 6
DELIBERATION = lire_regle(REGLES / "votes" / "fr-deliberation-communale.toml")
NOMINATION = lire_regle(REGLES / "votes" / "fr-nomination-communale.toml")
BUDGET = Point("budget", "Budget 2027", DELIBERATION)


def regles(nom="fr-conseil-municipal-moins-de-3500"):
    return lire_assemblee(REGLES / "assemblees" / f"{nom}.toml")


def convoquer(*points, envoyee=date(2027, 1, 7), seance=date(2027, 1, 11), **options):
    return Convocation("fr/commune_exemple", "Conseil municipal", seance, envoyee, points or (BUDGET,), **options)


def seance(presents=6, *points, membres=ELUS, r=None, **options):
    s = Seance(r or regles(), convoquer(*points, **options), membres, "élu 1")
    s.arriver(*list(membres)[:presents])
    return s


def votes(pour, contre=0):
    return {e: "pour" if i < pour else "contre" for i, e in enumerate(ELUS[: pour + contre])}


@pytest.mark.parametrize("chemin", sorted((REGLES / "assemblees").glob("*.toml")), ids=lambda c: c.stem)
def test_every_rule_file_reads(chemin):
    assert lire_assemblee(chemin).convocation is not None


@pytest.mark.parametrize(("membres", "requis"), [(8, 5), (9, 5), (11, 6), (1, 1)])
def test_quorum_is_more_than_half(membres, requis):
    assert regles().requis(membres) == requis


def test_clear_days_of_notice():
    """Three clear days before the 11th: the notice leaves on the 7th at the latest."""
    seance()
    with pytest.raises(Irregularite, match="au plus tard le 07/01/2027"):
        seance(envoyee=date(2027, 1, 8))
    with pytest.raises(Irregularite, match="au plus tard le 05/01/2027"):
        Seance(regles("fr-conseil-municipal-3500-et-plus"), convoquer(), ELUS, "élu 1")


def test_urgency_must_be_explained_then_accepted():
    s = seance(envoyee=date(2027, 1, 9), urgence="Toit de l'école effondré")
    with pytest.raises(Irregularite, match="reconnaître l'urgence"):
        s.voter("budget", votes(6))
    assert s.ratifier_urgence(DELIBERATION, votes(6)).adopte
    assert s.voter("budget", votes(6)).adopte
    refuse = seance(envoyee=date(2027, 1, 9), urgence="Rien de grave")
    assert not refuse.ratifier_urgence(DELIBERATION, votes(2, 4)).adopte
    with pytest.raises(Irregularite, match="reconnaître l'urgence"):
        refuse.voter("budget", votes(6))
    with pytest.raises(Irregularite, match="trop tard"):
        seance(envoyee=date(2027, 1, 10), urgence="x")
    with pytest.raises(Irregularite, match="ne prévoient pas"):
        Seance(regles("exemple-association"), convoquer(urgence="x"), ELUS, "élu 1")


def test_no_vote_without_quorum_and_proxies_do_not_count():
    s = seance(presents=5)
    s.donner_pouvoir("élu 6", "élu 1")
    with pytest.raises(Irregularite, match="5 membres comptés, 6 requis"):
        s.voter("budget", votes(6))
    s.arriver("élu 7")
    assert s.voter("budget", votes(6)).decompte["pour"] == 6  # the proxy votes, though it does not make the quorum


def test_quorum_is_checked_again_when_someone_leaves_or_withdraws():
    s = seance(6, BUDGET, Point("terrain", "Vente du terrain", DELIBERATION))
    with pytest.raises(Irregularite, match="5 membres comptés"):
        s.voter("terrain", votes(5), deports=["élu 6"])
    s.voter("budget", votes(6))
    s.partir("élu 6")
    with pytest.raises(Irregularite, match="Quorum"):
        s.voter("terrain", votes(5))


def test_a_second_notice_needs_no_quorum():
    s = seance(presents=2, apres_defaut_de_quorum=date(2027, 1, 8))
    assert s.voter("budget", votes(2)).adopte
    with pytest.raises(Irregularite, match="au moins 3 jours"):
        seance(apres_defaut_de_quorum=date(2027, 1, 9))


def test_proxies():
    s = seance()
    s.donner_pouvoir("élu 7", "élu 1")
    for absent, porteur, raison in [
        ("élu 8", "élu 1", "plus de 1"),
        ("élu 7", "élu 2", "déjà donné"),
        ("élu 2", "élu 3", "en personne"),
        ("élu 8", "élu 9", "est absent"),
        ("x", "élu 2", "Ne sont pas membres"),
    ]:
        with pytest.raises(Irregularite, match=raison):
            s.donner_pouvoir(absent, porteur)
    s.donner_pouvoir("élu 8", "élu 2")
    s.arriver("élu 7")  # arrives after all: votes in person
    s.partir("élu 2")  # the proxy held lapses
    assert s.pouvoirs == {}
    with pytest.raises(Irregularite, match="élu 8"):
        s.voter("budget", {"élu 8": "pour"})


def test_only_the_agenda_is_voted_on_and_only_once():
    s = seance(6, BUDGET, Point("divers", "Questions diverses"))
    with pytest.raises(Irregularite, match="ordre du jour"):
        s.voter("emprunt", votes(6))
    with pytest.raises(Irregularite, match="interdisent"):
        s.ajouter_point(Point("emprunt", "Emprunt", DELIBERATION))
    with pytest.raises(Irregularite, match="sans vote"):
        s.voter("divers", votes(6))
    s.voter("budget", votes(6))
    with pytest.raises(Irregularite):
        s.voter("budget", votes(6), tour=2)


def test_the_text_is_settled_before_the_vote():
    s = seance()
    s.fixer_texte("budget", "abc")
    s.voter("budget", votes(6))
    with pytest.raises(Irregularite, match="ne change plus"):
        s.fixer_texte("budget", "def")
    assert s.lever()["points"][0]["texte"] == "abc"


def test_the_chair_breaks_a_tie_in_the_sitting():
    partage = {e: "contre" if i < 3 else "pour" for i, e in enumerate(ELUS[:6])}
    assert not seance().voter("budget", partage).adopte
    s = seance()
    s.presider("élu 5")
    assert s.voter("budget", partage).adopte


def test_a_nomination_goes_through_its_rounds_and_stays_secret():
    s = seance(6, Point("adjoint", "Élection d'un adjoint", NOMINATION, secret=True))
    voix = dict(zip(ELUS[:6], ["A", "A", "A", "B", "B", "B"], strict=True))
    assert s.voter("adjoint", voix).issue is None
    with pytest.raises(Irregularite, match="prochain tour"):
        s.voter("adjoint", voix, tour=3)
    s.voter("adjoint", voix, tour=2)
    assert s.voter("adjoint", voix, tour=3, apport=Departage(ordre=("B", "A"))).issue == "B"
    pv = s.lever()
    assert all(v["bulletins"] is None for v in pv["points"][0]["votes"])
    assert "Tour 3. Scrutin secret." in rediger(pv)


def test_minutes_tell_the_sitting_and_show_any_change():
    s = seance(7, BUDGET, Point("divers", "Questions diverses"))
    s.donner_pouvoir("élu 8", "élu 2")
    s.voter("budget", votes(5, 2), deports=[])
    s.partir("élu 7")
    pv = s.lever()
    assert pv["absents"] == ["élu 7", "élu 9", "élu 10", "élu 11"]
    assert len(pv["points"][0]["votes"][0]["presents"]) == 7  # as it was when the vote took place
    relu = json.loads(json.dumps(pv))
    assert verifier_proces_verbal(relu)
    relu["points"][0]["votes"][0]["decompte"]["pour"] = 6
    assert not verifier_proces_verbal(relu)
    page = rediger(pv)
    for attendu in ("séance du 11/01/2027", "élu 8 à élu 2", "élu 7 quitte la séance", "Résultat : adopté", "sans vote"):
        assert attendu in page
    with pytest.raises(Irregularite, match="levée"):
        s.voter("budget", votes(6))
