"""Institutions that share what a person told one of them, and the log each reading leaves."""

import json
from dataclasses import replace
from datetime import date

import pytest

from modules.dette_publique.scenarios import RACINE
from modules.echanges.echanges import PERSONNE, comparer, ecarts
from modules.echanges.exemple import AGENT, CONTROLE, JOUR, demander, ouvrir
from modules.echanges.regles import Lecture, lire_echanges
from modules.registres.regles import lire_regles_registres
from modules.reglement import Delai, Irregularite

FICHIERS = sorted((RACINE / "regles" / "echanges").glob("*.toml"))
LENDEMAIN = date(2027, 2, 2)


@pytest.fixture
def cas():
    e, fiche = ouvrir()
    return e, fiche, demander(e)


def journal(e, code="mairie"):
    return e.institutions[code].journal


@pytest.mark.parametrize("chemin", FICHIERS, ids=lambda c: c.stem)
def test_every_file_reads_and_can_be_published(chemin):
    regles = lire_echanges(chemin)
    texte = regles.publier()
    assert all(x.base in texte and x.finalite in texte for x in regles.lectures.values())


def test_the_form_is_filled_with_what_another_institution_knows(cas):
    e, fiche, dossier = cas
    reponses = dossier.evenements[0]["reponses"]
    assert (reponses["voie"], reponses["localite"]) == ("3 rue des Tilleuls", "Exempleville")
    (vue,) = journal(e).lectures_de(fiche, JOUR)
    assert vue["champs"] == ["Numéro et voie", "Localité"] and "Vous remplissez" in vue["pourquoi"]
    assert ecarts({"voie": "3 rue des Tilleuls"}, reponses | {"voie": "8 place du Marché"}) == ["voie"]


def test_a_yes_or_no_does_not_hand_over_the_date(cas):
    e, _, dossier = cas
    lue = e.lire(LENDEMAIN, "soixante_ans", AGENT, dossier)
    assert lue.oui is True and not lue.valeurs
    e.regles.lectures["soixante_ans"] = replace(e.regles.lectures["soixante_ans"], age_minimum=67)
    assert e.lire(LENDEMAIN, "soixante_ans", AGENT, dossier).oui is False


def test_a_value_can_be_checked_without_being_given(cas):
    e, _, dossier = cas
    x = replace(e.regles.lectures["domicile"], reponse="oui ou non", formulaire=None, champs=("habite.localite",))
    e.regles.lectures["localite"] = x
    assert e.lire(LENDEMAIN, "localite", AGENT, dossier, annonce={"habite.localite": "Exempleville"}).oui is True
    assert e.lire(LENDEMAIN, "localite", AGENT, dossier, annonce={"habite.localite": "Ailleurs"}).oui is False
    with pytest.raises(Irregularite, match="quelles valeurs"):
        e.lire(LENDEMAIN, "localite", AGENT, dossier)


def test_no_open_request_no_reading_and_the_attempt_shows(cas):
    e, _, dossier = cas
    avant = len(journal(e).journal)
    with pytest.raises(Irregularite, match="demande en cours"):
        e.lire(LENDEMAIN, "domicile", AGENT, identite={"nom": "Exemple", "prenom": "Lou", "naissance": date(1960, 5, 4)})
    with pytest.raises(Irregularite, match="Votre rôle"):
        e.lire(LENDEMAIN, "domicile", "inconnu", dossier)
    dossier.retirer(LENDEMAIN)
    with pytest.raises(Irregularite, match="retiré"):
        e.lire(LENDEMAIN, "domicile", AGENT, dossier)
    assert [x["genre"] for x in journal(e).journal[avant:]] == ["refus"] * 3
    with pytest.raises(Irregularite, match="Aucune règle"):
        e.lire(LENDEMAIN, "revenus", AGENT, dossier)


def test_a_request_to_someone_else_opens_nothing(cas):
    e, _, dossier = cas
    dossier.institution = "exemple/mairie"
    with pytest.raises(Irregularite, match="autre institution"):
        e.lire(LENDEMAIN, "domicile", AGENT, dossier)


def test_two_people_alike_are_not_told_apart_by_guessing(cas):
    e, _, dossier = cas
    r = e.institutions["mairie"].registres
    r.inscrire(LENDEMAIN, "personnes", {"nom": "Exemple", "prenom": "Lou"}, "accueil", distincte=True)
    assert e.lire(LENDEMAIN, "domicile", AGENT, dossier).valeurs  # the date of birth tells them apart
    with pytest.raises(Irregularite, match="plusieurs"):
        e.lire(LENDEMAIN, "soixante_ans", AGENT, dossier)  # found by name alone


def test_an_urgent_reading_says_why_and_is_looked_into_by_someone_else(cas):
    e, fiche, _ = cas
    lou = {"nom": "exemple", "prenom": "LOU", "naissance": date(1960, 5, 4)}
    with pytest.raises(Irregularite, match="demande en cours"):
        e.lire(LENDEMAIN, "contact_urgent", AGENT, identite=lou)
    lue = e.lire(LENDEMAIN, "contact_urgent", AGENT, identite=lou, urgence="Malaise dans un bus")
    assert lue.valeurs == {"contact": "06 00 00 00 00"}
    assert list(journal(e).a_examiner()) == [lue.code]
    with pytest.raises(Irregularite, match="autre que son auteur"):
        journal(e).repondre(LENDEMAIN, lue.code, "Rien à dire", AGENT)
    journal(e).repondre(LENDEMAIN, lue.code, "Confirmé par le conducteur", CONTROLE)
    assert not journal(e).a_examiner()
    assert "Malaise" in journal(e).lectures_de(fiche, LENDEMAIN)[-1]["pourquoi"]


def test_the_log_never_holds_what_was_read(cas):
    e, _, dossier = cas
    e.lire(LENDEMAIN, "domicile", AGENT, dossier)
    for code in ("mairie", "transports"):
        texte = json.dumps(journal(e, code).contenus, ensure_ascii=False)
        assert "Tilleuls" not in texte and "1960" not in texte and "Lou" not in texte


def test_the_person_can_question_their_own_readings_only(cas):
    e, fiche, _ = cas
    (vue,) = journal(e).lectures_de(fiche, JOUR)
    with pytest.raises(Irregularite, match="ne vous concerne pas"):
        journal(e).signaler(LENDEMAIN, "personnes-autre", vue["code"], "?")
    journal(e).signaler(LENDEMAIN, fiche, vue["code"], "Je n'ai rien demandé")
    assert "rien demandé" in journal(e).a_examiner()[vue["code"]]


def test_an_inspection_shows_later(cas):
    e, fiche, _ = cas
    e.regles.lectures["domicile"] = replace(e.regles.lectures["domicile"], differe=Delai(mois=6))
    assert journal(e).lectures_de(fiche, date(2027, 8, 1)) == []
    assert len(journal(e).lectures_de(fiche, date(2027, 8, 2))) == 1


def test_many_readings_in_a_day_stand_out(cas):
    e, _, dossier = cas
    j = journal(e)
    j.regles = replace(j.regles, alerte_par_jour=3)
    for _ in range(3):
        e.lire(LENDEMAIN, "domicile", AGENT, dossier)
    assert len(j.a_examiner()) == 3
    assert PERSONNE not in {x["auteur"] for x in j.journal if x["code"] in j.a_examiner()}


def test_old_lines_are_erased_and_the_log_still_holds(cas):
    e, fiche, _ = cas
    j = journal(e)
    code = j.lectures_de(fiche, JOUR)[0]["code"]
    assert j.oublier(date(2028, 2, 1), "tenue") == 0
    j.signaler(date(2028, 2, 2), fiche, code, "Qui ?")
    assert j.oublier(date(2028, 2, 2), "tenue") == 0  # an answer is still awaited
    j.repondre(date(2028, 2, 3), code, "Vous-même", CONTROLE)
    assert j.oublier(date(2028, 2, 3), "tenue") == 1
    assert j.lectures_de(fiche, date(2028, 2, 3)) == [] and j.verifier() == []
    assert j.oublier(date(2028, 2, 3), "tenue") == 0


def test_neither_side_can_hide_a_reading(cas):
    e, _, dossier = cas
    a, b = e.institutions["mairie"], e.institutions["transports"]
    e.lire(LENDEMAIN, "domicile", AGENT, dossier)
    assert comparer(a, b) == []
    dernier = b.journal.journal.pop()
    b.journal.contenus.pop(dernier["rang"])
    assert comparer(a, b) == comparer(b, a) == [f"{dernier['code']} : absente du journal de transports"]
    a.journal.contenus[1]["par"] = "personne"
    assert a.journal.verifier()


def test_a_reading_of_an_unknown_field_is_refused_at_the_start(cas):
    e, _, _ = cas
    registres = lire_regles_registres(RACINE / "regles" / "registres" / "exemple-petite-institution.toml")
    e.regles.lectures["domicile"] = replace(e.regles.lectures["domicile"], champs=("habite.etage",), formulaire=None)
    with pytest.raises(ValueError, match="habite.etage"):
        e.regles.verifier("mairie", registres)
    with pytest.raises(ValueError, match="by which law"):
        Lecture("x", "y", " ", "a", "b", "personnes", ("nom",), {"nom": "nom"})
