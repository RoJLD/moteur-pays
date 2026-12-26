import sqlite3
import subprocess
import sys
from datetime import timedelta

import pytest

from app.groupe import Groupe
from app.magasin import Magasin
from app.sauvegarde import SauvegardeImpossible, Sauvegardes, controler
from modules.dette_publique.scenarios import RACINE
from tests.test_app_groupe import CORPS, REGLES, Horloge


@pytest.fixture
def groupe(tmp_path):
    h, chemin = Horloge(), tmp_path / "groupe.db"
    g = Groupe(Magasin(chemin, h))
    ada = g.m.creer_compte("Ada")
    g.fonder("Les voisins", REGLES, ada)
    bob = g.accueillir(g.inviter(ada, ["membre"]), "Bob")
    g.copies = Sauvegardes(chemin, tmp_path / "sauvegardes", maintenant=h)
    yield g, h, ada, bob
    g.m.base.close()


def test_a_copy_gives_the_group_back(groupe):
    g, _, ada, _ = groupe
    g.proposer(ada, "Le repas", CORPS)
    g.entretenir()
    (copie,) = g.copies.liste()
    assert g.alerte is None and controler(copie) == [] and copie.stat().st_mode & 0o077 == 0
    g.proposer(ada, "Autre", CORPS)
    g.m.base.close()
    ecarte = g.copies.restaurer(copie)
    assert len(Groupe(Magasin(ecarte)).etat.propositions) == 2  # set aside, not lost
    m = Magasin(g.copies.base)
    assert list(Groupe(m).etat.propositions) == ["P1"] and m.verifier() == [] and not g.copies.manque(m)


def test_who_left_does_not_come_back(groupe):
    g, _, ada, bob = groupe
    g.ecrire(bob, "Une question", "Très personnelle")
    lien = g.inviter(ada, ["membre"])
    g.entretenir()
    g.partir(bob)
    g.m.base.close()
    g.copies.restaurer(g.copies.liste()[0])
    h = Groupe(Magasin(g.copies.base, g.m.maintenant))
    assert list(h.m.noms().values()) == ["Ada"] and h.m.fils() == [] and not h.peut(bob, "voter")
    assert h.m.lien(lien) is None  # it may have been used since


def test_copies_never_show_a_secret_ballot(groupe):
    g, _, _, bob = groupe
    g.m.voter_secretement("C1", bob, "oui")
    g.entretenir()
    m = Magasin.lecture_seule(sqlite3.connect(g.copies.liste()[0]))
    assert m.emarges("C1") == [] and m._lire("SELECT * FROM urne") == []
    assert g.m.emarges("C1") == [bob]


def test_one_copy_a_day_for_the_last_days(groupe):
    g, h, *_ = groupe
    for _ in range(20):
        g.entretenir()
        h.instant += timedelta(hours=1)
        g.entretenir()
        h.instant += timedelta(hours=23)
    copies = g.copies.liste()
    assert len(copies) == 15 and len({x.stem[-17:-7] for x in copies}) == 14  # both copies of the last day


def test_a_bad_copy_is_refused_and_a_failure_is_told(groupe, tmp_path):
    g, _, ada, bob = groupe
    g.entretenir()
    copie = g.copies.liste()[0]
    base = sqlite3.connect(copie)
    base.executescript("DROP TRIGGER evenements_fixes; UPDATE evenements SET auteur = 'x' WHERE rang = 2;")
    base.close()
    faux = tmp_path / "faux.db"
    faux.write_bytes(b"rien")
    for x in (copie, faux, tmp_path / "absent.db"):
        with pytest.raises(SauvegardeImpossible, match="ne peut pas servir"):
            g.copies.restaurer(x)
    assert g.m.verifier() == [] and len(g.etat.mandats.liste) == 6
    g.copies.ailleurs = tmp_path / "cle-usb"
    g.entretenir()
    assert "introuvable" in g.alerte
    assert any("sauvegarde" in t.texte for t in g.attentes(ada)) and not any("sauvegarde" in t.texte for t in g.attentes(bob))
    g.copies.ailleurs.mkdir()
    g.entretenir()
    assert g.alerte is None and len(g.copies.liste(g.copies.ailleurs)) == 1


def test_a_cut_chain_shows_against_the_last_copy(groupe):
    g, *_ = groupe
    g.entretenir()
    assert not g.copies.manque(g.m)
    g.m.base.executescript(
        "DROP TRIGGER evenements_gardes; DELETE FROM evenements WHERE rang = (SELECT max(rang) FROM evenements);"
    )
    assert g.m.verifier() == [] and g.copies.manque(g.m)  # the chain alone cannot tell


def lancer(*options):
    return subprocess.run(
        [sys.executable, "-m", "app", *map(str, options)], cwd=RACINE, capture_output=True, text=True, timeout=60, check=False
    )


def test_from_the_command_line(groupe):
    g, *_ = groupe
    g.entretenir()
    base, copie = g.copies.base, g.copies.liste()[0]
    g.m.reserver()
    assert "déjà ouvert" in lancer(base).stderr
    assert "en marche" in lancer(base, "--restaurer", copie).stderr
    g.m.base.close()
    base.unlink()
    assert f"--restaurer {copie}" in lancer(base).stderr  # an empty group must not hide the loss
    r = lancer(base, "--restaurer", copie)
    assert r.returncode == 0 and "Le groupe repart" in r.stdout
    assert Groupe(Magasin(base)).etat.nom == "Les voisins"
