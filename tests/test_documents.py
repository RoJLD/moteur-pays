from datetime import date

import pytest

from modules.dette_publique.scenarios import RACINE
from modules.documents.conservation import Serie, lire_conservation
from modules.documents.recherche import Fiche, chercher

FICHIERS = sorted((RACINE / "regles" / "conservation").glob("*.toml"))
J = date(2027, 1, 11)


@pytest.mark.parametrize("chemin", FICHIERS, ids=lambda c: c.stem)
def test_every_schedule_reads_and_gives_its_sources(chemin):
    assert all(s.source and s.depart for s in lire_conservation(chemin).series.values())


def test_when_a_document_is_due():
    r = lire_conservation(RACINE / "regles" / "conservation" / "fr-association.toml").series
    assert r["comptabilite"].echeance(date(2026, 12, 31)) == date(2036, 12, 31)
    assert r["fondation"].echeance(J) is None and r["baux"].echeance(None) is None


def test_what_is_never_due_cannot_be_destroyed():
    with pytest.raises(ValueError, match="only be kept"):
        Serie("x", "x", "x", sort="eliminer")


def test_words_are_found_whatever_the_accents_and_shown_as_written():
    a = Fiche("Texte", "Cantine", "Le repas coûte 4 euros. L’œuvre est créée À L'ÉTÉ prochain.", "/a", J)
    b = Fiche("Texte", "L'été au village", "Rien.", "/b", date(2020, 1, 1))
    assert [t.fiche.lien for t in chercher("ete", [a, b])] == ["/b", "/a"]  # in the title first
    t = chercher("OEUVRE cantine", [a, b])[0]
    assert (t.mot, t.avant[-2:], t.fiche) == ("œuvre", "L’", a)
    assert chercher("coute  été", [a, b])[0].mot == "coûte"
    assert chercher("cantine absente", [a, b]) == chercher("  ", [a, b]) == []


def test_a_long_passage_is_cut_around_the_word():
    t = chercher("aiguille", [Fiche("Texte", "x", "foin " * 100 + "aiguille " + "foin " * 100, "/", J)])[0]
    assert t.avant.startswith("… ") and t.apres.endswith(" …") and len(t.avant + t.apres) < 180
