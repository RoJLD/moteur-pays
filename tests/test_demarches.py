from datetime import date

import pytest

from modules.demarches.dossier import (
    ACCORD,
    ACCORDE,
    BROUILLON,
    EN_RETARD,
    INCOMPLET,
    INSTRUCTION,
    REFUS,
    REFUSE,
    RETIRE,
    Demarche,
    Dossier,
    Piece,
    Recours,
    lire_demarche,
)
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Delai, Irregularite

FICHIERS = sorted((RACINE / "regles" / "demarches").glob("*.toml"))
DEPOT = date(2027, 3, 10)
PIECES = (Piece("identite", "Pièce d'identité"), Piece("plan", "Plan"))


def demarche(nom):
    return lire_demarche(RACINE / "regles" / "demarches" / f"{nom}.toml")


def dossier(silence="acceptation", incomplet="repart", pieces=(), **options):
    d = Dossier(Demarche("x", "y", Delai(mois=2), silence, incomplet, pieces=PIECES, **options), "fr/x", "Mme Durand")
    d.deposer(DEPOT, {}, pieces)
    return d


@pytest.mark.parametrize("chemin", FICHIERS, ids=lambda c: c.stem)
def test_every_rule_file_reads(chemin):
    assert lire_demarche(chemin).recours


@pytest.mark.parametrize(("silence", "statut"), [("acceptation", ACCORDE), ("rejet", REFUSE), ("aucun", EN_RETARD)])
def test_silence_takes_effect_without_anyone_acting(silence, statut):
    d = dossier(silence, pieces=["identite", "plan"])
    assert d.etat(date(2027, 3, 9)).statut == BROUILLON
    assert d.etat(date(2027, 5, 10)).statut == INSTRUCTION  # the last day to answer
    e = d.etat(date(2027, 5, 11))
    assert (e.statut, e.implicite) == (statut, silence != "aucun")


def test_missing_documents_start_the_time_again():
    d = dossier(pieces=["identite"])
    d.demander(date(2027, 4, 1), date(2027, 4, 30), "plan")
    assert d.etat(date(2027, 12, 1)).statut == INCOMPLET  # silence never accepts an incomplete request
    assert d.fournir(date(2027, 4, 20), "plan").limite == date(2027, 6, 20)
    assert d.etat(date(2027, 4, 19)).limite is None  # the past is still told as it was


def test_missing_documents_suspend_the_time():
    d = dossier("rejet", "suspend", ["identite"])
    d.demander(date(2027, 4, 1), date(2027, 4, 30), "plan")
    assert d.etat(date(2027, 4, 2)).limite == date(2027, 6, 8)  # 29 days more if they never come
    assert d.fournir(date(2027, 4, 11), "plan").limite == date(2027, 5, 20)  # they came after 10 days


def test_two_overlapping_requests_suspend_the_time_once():
    d = dossier("rejet", "suspend")
    d.demander(date(2027, 4, 1), date(2027, 4, 21), "plan")
    d.demander(date(2027, 4, 11), date(2027, 4, 26), "identite")
    assert d.etat(date(2027, 4, 12)).limite == date(2027, 6, 4)  # 25 days


def test_asking_for_documents_too_late_does_not_bring_the_time_back():
    d = dossier("aucun", "suspend")
    d.demander(date(2027, 5, 20), date(2027, 6, 20), "plan")
    assert d.etat(date(2027, 5, 21)).statut == EN_RETARD


def test_if_nobody_asks_for_the_missing_document_the_time_runs():
    e = dossier(pieces=["identite"]).etat(date(2027, 5, 11))
    assert e.statut == ACCORDE and e.manquantes == ("plan",)


def test_deciding():
    d = dossier("rejet", pieces=["identite"], etapes=("recevabilité", "avis"))
    with pytest.raises(Irregularite, match="L'étape attendue est « recevabilité »"):
        d.franchir(DEPOT, "avis")
    with pytest.raises(Irregularite, match="recevabilité, avis"):
        d.decider(DEPOT, ACCORD, "", "Le maire")
    d.franchir(DEPOT, "recevabilité")
    d.franchir(DEPOT, "avis", "favorable")
    with pytest.raises(Irregularite, match="plan"):
        d.decider(DEPOT, ACCORD, "", "Le maire")
    with pytest.raises(Irregularite, match="pourquoi"):
        d.decider(DEPOT, REFUS, "", "Le maire")
    d.fournir(DEPOT, "plan")
    assert d.decider(date(2027, 4, 1), ACCORD, "", "Le maire").statut == ACCORDE
    with pytest.raises(Irregularite, match="déjà accordé"):
        d.decider(date(2027, 4, 2), REFUS, "x", "Le maire")


def test_after_silence_an_acceptance_stands_but_a_rejection_can_be_changed():
    tard = date(2027, 6, 1)
    with pytest.raises(Irregularite, match="depuis le 11/05/2027"):
        dossier(pieces=["identite", "plan"]).decider(tard, REFUS, "x", "Le maire")
    assert dossier("rejet", pieces=["identite", "plan"]).decider(tard, ACCORD, "", "Le maire").statut == ACCORDE


def test_withdrawing():
    d = dossier()
    assert d.retirer(date(2027, 4, 1)).statut == RETIRE
    with pytest.raises(Irregularite, match="retiré"):
        d.fournir(date(2027, 4, 2), "plan")


def test_the_form_says_everything_wrong_at_once():
    d = Dossier(demarche("exemple-subvention-association"), "fr/x", "Les Amis du parc")
    with pytest.raises(Irregularite) as e:
        d.deposer(DEPOT, {"montant": "mille", "objet": "voyage", "couleur": "bleu"})
    for attendu in ("couleur", "Nom de l'association", "Montant demandé", "projet, fonctionnement"):
        assert attendu in str(e.value)
    e = d.deposer(DEPOT, {"association": "Les Amis du parc", "montant": 1000, "objet": "projet"}, ["statuts"])
    assert (e.statut, e.manquantes) == (INCOMPLET, ("comptes",))


def refuse_en_france(**options):
    d = Dossier(demarche("fr-silence-vaut-rejet"), "fr/x", "Mme Durand")
    d.deposer(date(2025, 1, 6), {})
    d.decider(date(2025, 3, 10), REFUS, "x", "Le maire", **options)
    return d


def test_an_informal_appeal_gives_the_time_to_go_to_court_again():
    d = refuse_en_france()
    assert d.recours_jusquau("contentieux", date(2025, 3, 11)) == date(2025, 5, 12)  # the 11th is a Sunday
    d.former_recours(date(2025, 4, 1), "gracieux", "Erreur")
    assert d.recours_jusquau("contentieux", date(2025, 4, 2)) is None
    # Silence of two months rejects it on 2 June, and two clear months start again.
    assert d.recours_jusquau("contentieux", date(2025, 6, 2)) == date(2025, 8, 4)
    d.former_recours(date(2025, 8, 4), "contentieux", "Erreur")
    assert d.issue(date(2025, 8, 5)) == REFUSE
    d.repondre_recours(date(2026, 1, 5), "contentieux", True, "Annulé")
    assert d.issue(date(2026, 1, 5)) == "refus annulé"


def test_too_late_an_appeal_does_not_revive_the_time():
    d = refuse_en_france()
    with pytest.raises(Irregularite, match="12/05/2025"):
        d.former_recours(date(2025, 5, 13), "gracieux", "x")


def test_no_limit_runs_if_the_notice_did_not_mention_appeals():
    d = refuse_en_france(mention_recours=False)
    d.former_recours(date(2025, 12, 1), "contentieux", "x")


def test_an_appeal_that_must_come_first():
    recours = (
        Recours("prealable", "Commission", Delai(mois=1), Delai(mois=1)),
        Recours("juge", "Juge", Delai(mois=2), apres="prealable"),
    )
    d = dossier("rejet", recours=recours)
    d.decider(date(2027, 4, 1), REFUS, "x", "Le maire")
    with pytest.raises(Irregularite, match="Commission"):
        d.former_recours(date(2027, 4, 2), "juge", "x")
    d.former_recours(date(2027, 4, 2), "prealable", "x")
    assert d.recours_jusquau("juge", date(2027, 5, 3)) == date(2027, 7, 3)


def test_an_accepted_request_has_nothing_to_appeal():
    d = Dossier(demarche("fr-silence-vaut-acceptation"), "fr/x", "Mme Durand")
    d.deposer(DEPOT, {})
    with pytest.raises(Irregularite, match="contre un refus"):
        d.recours_jusquau("gracieux", date(2027, 6, 1))


@pytest.mark.parametrize(
    "faute",
    [
        {"silence": "oubli"},
        {"incomplet": "attend"},
        {"delai": Delai()},
        {"recours": ({"code": "a", "nom": "A", "delai": {"mois": 2}, "apres": "b"},)},
        {"pieces": ({"code": "a", "nom": "A"}, {"code": "a", "nom": "B"})},
        {"champs": ({"code": "a", "nom": "A", "type": "choix"},)},
    ],
)
def test_wrong_rules_are_refused(faute):
    with pytest.raises(ValueError):
        Demarche(**{"nom": "x", "source": "y", "delai": Delai(mois=2), "silence": "rejet"} | faute)
