"""After an attack: a box that can be trusted, limits that run, and paper that goes back in without a gap."""

import copy
import json
import shutil
import subprocess
import sys
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from modules.commune.exemple import COMPTABLE, MAIRE, SECRETAIRE, d
from modules.continuite.boitier import controler, fabriquer, rappels, relire
from modules.continuite.crise import NORMAL, PAPIER, Crise, periode_a_refaire
from modules.continuite.exemple import ETE, HIVER, NOMS, avant, cahier, lancer_continuite, mener_la_crise
from modules.continuite.regles import REGLES, lire_regles_continuite
from modules.continuite.reprise import Cahier, Fiche, lire_cahier, ressaisir
from modules.reglement import Irregularite

PLAN = lire_regles_continuite("fr-commune")
COMMUNE = avant()
MATIN = datetime(2026, 10, 5, 8, tzinfo=ETE)


@pytest.fixture(scope="module")
def modele(tmp_path_factory):
    return fabriquer(
        COMMUNE, tmp_path_factory.mktemp("coffre"), d(10, 2), "exemple-fr-commune", nom="Essai <b>", noms=NOMS,
        contacts={"assurance": "00 11"}, programme=False,
    )  # fmt: skip


@pytest.fixture
def boitier(modele, tmp_path):
    return replace(modele, dossier=shutil.copytree(modele.dossier, tmp_path / "copie"))


def reprendre(*fiches, code="c", commune=COMMUNE, jour=None):
    lues = tuple(Fiche(n, g, j, a, c) for n, (g, j, a, c) in enumerate(fiches, 1))
    return ressaisir(commune, Cahier(code, lues), PLAN, jour or d(10, 30), SECRETAIRE)


# --- Rules


@pytest.mark.parametrize(
    "avant_, apres, attendu",
    [
        ('appui = "cnil"', 'appui = "ovni"', "nobody to call under ovni"),
        ("heures = 72", "heures = 0", "positive number of hours"),
        ('feuilles = ["paie"]', 'feuilles = ["paye"]', "feuilles: unknown paye"),
        ('genres = ["facture"]', 'genres = ["devis"]', "genres: unknown devis"),
        ('code = "alerter"', 'code = "isoler"', "its own code"),
    ],
)
def test_a_plan_that_makes_no_sense_is_refused(tmp_path, avant_, apres, attendu):
    texte = (REGLES / "fr-commune.toml").read_text(encoding="utf-8")
    assert avant_ in texte
    (tmp_path / "p.toml").write_text(texte.replace(avant_, apres, 1), encoding="utf-8")
    with pytest.raises(ValueError, match=attendu):
        lire_regles_continuite(tmp_path / "p.toml")


# --- The box


def test_a_box_gives_the_town_hall_back(boitier):
    assert controler(boitier.dossier, boitier.empreinte, d(10, 9)) == []
    assert controler(boitier.dossier, boitier.empreinte.upper().replace("-", " ")) == []  # as someone copies it by hand
    c, plan = relire(boitier.dossier)
    assert c.etat == COMMUNE.etat and c.comptes.mouvements == COMMUNE.comptes.mouvements and plan == PLAN
    assert c.peut(MAIRE, "decider", d(10, 5))
    assert not list(boitier.dossier.parent.glob("*.partiel"))


def test_the_page_says_what_paper_needs(boitier):
    page = (boitier.dossier / "A-LIRE.html").read_text(encoding="utf-8")
    for attendu in (
        "N-2026-0002",
        "Ange Exemple (enfant-1)",
        "1 484,73",
        "00 11",
        "72 heures au plus",
        "143 351,08",
        "jusqu&#x27;à 40 000,00",
    ):
        assert attendu in page.replace("\u202f", " ").replace("\xa0", " ")
    assert "<b>" not in page and "&lt;b&gt;" in page  # names are never read as code
    assert "http" not in page and "<script" not in page and "src=" not in page  # nothing to fetch


@pytest.mark.parametrize("geste", ["modifie", "ajoute", "retire", "lien"])
def test_a_changed_box_shows(boitier, geste):
    f = boitier.dossier / "donnees" / "comptes.jsonl"
    if geste == "modifie":
        f.write_text(f.read_text(encoding="utf-8").replace("Impôts", "Impots"), encoding="utf-8")
    elif geste == "ajoute":
        (boitier.dossier / "virus.exe").write_text("x")
    elif geste == "retire":
        f.unlink()
    else:
        f.unlink()
        f.symlink_to("/etc/hostname")
    assert len(controler(boitier.dossier)) == 1
    with pytest.raises(Irregularite, match="ne peut pas servir"):
        relire(boitier.dossier)


def test_only_paper_tells_a_forgery(boitier):
    import modules.continuite.boitier as b

    (boitier.dossier / "A-LIRE.html").write_text("faux", encoding="utf-8")
    faux = {"jour": "2026-10-02", "fichiers": b._fichiers(boitier.dossier)}
    (boitier.dossier / "manifeste.json").write_text(json.dumps(faux), encoding="utf-8")
    assert controler(boitier.dossier) == []
    assert "pas celle qui est notée sur papier" in controler(boitier.dossier, boitier.empreinte)[0]


def test_filling_in_the_notebook_does_not_break_the_box(boitier):
    (boitier.dossier / "cahier.toml").write_text('code = "x"\n', encoding="utf-8")
    assert controler(boitier.dossier, boitier.empreinte) == []


def test_an_old_box_says_so(boitier, tmp_path):
    assert "avant le 09/10/2026" in controler(boitier.dossier, None, d(10, 10))[0]
    assert controler(tmp_path) == ["Ce dossier n'est pas un boîtier, ou sa liste de fichiers est abîmée"]
    assert rappels(PLAN, d(10, 5), d(10, 2), None) == [
        (d(10, 5), "Essayer de repartir du boîtier, sur une machine à part"),
        (d(10, 9), "Refaire le boîtier de continuité"),
    ]


def test_nothing_is_left_of_a_box_that_failed(tmp_path):
    c = copy.deepcopy(COMMUNE)
    c.comptes.entrees[3] = c.comptes.entrees[3] | {"auteur": "x"}
    with pytest.raises(Irregularite, match="altérés"):
        fabriquer(c, tmp_path, d(10, 2), "exemple-fr-commune")
    with pytest.raises(ValueError, match="contacts: unknown"):
        fabriquer(COMMUNE, tmp_path, d(10, 2), "exemple-fr-commune", contacts={"pompier": "18"})
    with pytest.raises(ValueError, match="plain file names"):
        fabriquer(COMMUNE, tmp_path, d(10, 2), "exemple-fr-commune", joindre={"../x": tmp_path})
    with pytest.raises(FileNotFoundError):
        fabriquer(COMMUNE, tmp_path, d(10, 2), "exemple-fr-commune", joindre={"app.db": tmp_path / "absent"})
    assert list(tmp_path.iterdir()) == []


def test_the_program_of_the_box_works_alone(tmp_path):
    """On a machine that has nothing else: it checks the box, then takes the notebook."""
    app = tmp_path / "app.db"
    app.write_bytes(b"copie")
    b = fabriquer(COMMUNE, tmp_path / "coffre", d(10, 2), "exemple-fr-commune", joindre={"app.db": app})
    assert (b.dossier / "joints" / "app.db").read_bytes() == b"copie"
    with pytest.raises(Irregularite, match="existe déjà"):
        fabriquer(COMMUNE, tmp_path / "coffre", d(10, 2), "exemple-fr-commune", programme=False)
    fiche = '[[fiches]]\nnumero = {}\ngenre = "courrier"\njour = 2026-10-06\nauteur = "agent-secretariat"\n'
    fiche += 'contenu = {{ correspondant = "h-1", objet = "Copie", service = "Accueil" }}\n'
    cahier_ = b.dossier / "cahier.toml"

    def lancer(*options):
        commande = [sys.executable, "lancer.py", "continuite", *options]
        return subprocess.run(
            commande, cwd=b.dossier / "programme", capture_output=True, text=True, encoding="utf-8", check=False
        )

    fin = ("reprendre", "..", "../cahier.toml", str(tmp_path / "repris"), "2026-10-30", SECRETAIRE)
    cahier_.write_text('code = "a"\n' + fiche.format(2), encoding="utf-8")
    r = lancer(*fin)
    assert r.returncode == 1 and "Fiche 1 : elle manque" in r.stdout and not (tmp_path / "repris").exists()
    cahier_.write_text('code = "a"\n' + fiche.format(1), encoding="utf-8")
    r = lancer(*fin)
    assert r.returncode == 0 and "courrier A-2026-0001" in r.stdout, r.stdout + r.stderr
    assert (tmp_path / "repris" / "conseil.json").exists()
    assert "n'est pas vide" in lancer(*fin).stdout
    assert lancer("controler", "..", b.empreinte).returncode == 0
    assert lancer("controler", "..", "0000").returncode == 1


# --- The log


def test_limits_run_from_the_moment_one_knows():
    k = Crise(PLAN)
    with pytest.raises(Irregularite, match="d'abord quand"):
        k.noter(MATIN, "x", "a")
    k.constater(MATIN, "Écran noir", "a")
    taches = {quoi.split(",")[0]: limite for limite, quoi in k.a_faire(MATIN)}
    assert taches["Porter plainte"] == MATIN + timedelta(hours=72)
    assert taches["Faire repartir sur papier : État civil"] == MATIN + timedelta(hours=4)
    assert k.a_faire(MATIN)[-1][0] is None
    k.basculer(MATIN + timedelta(hours=3), "etat_civil", PAPIER, "a")
    assert not any("État civil" in quoi for _, quoi in k.a_faire(MATIN))
    k.faire(MATIN + timedelta(hours=73), "plainte", "PV 1", "a")
    assert "Hors délai" in k.recit(MATIN + timedelta(hours=73))
    with pytest.raises(Irregularite, match="dans l'ordre"):
        k.noter(MATIN, "x", "a")
    with pytest.raises(ValueError, match="time zone"):
        k.noter(MATIN.replace(tzinfo=None), "x", "a")


def test_stops_add_up_across_the_change_of_hour():
    k = Crise(PLAN)
    k.constater(datetime(2026, 10, 25, 1, tzinfo=ETE), "x", "a")
    k.basculer(datetime(2026, 10, 25, 4, tzinfo=HIVER), "paie", PAPIER, "a")
    assert k.arret("paie", datetime(2026, 10, 26, tzinfo=HIVER)) == timedelta(hours=4)


def test_a_crisis_ends_when_everything_is_answered(tmp_path):
    k = Crise(PLAN)
    k.constater(MATIN, "x", "a")
    with pytest.raises(Irregularite, match="Pas encore revenus"):
        k.clore(MATIN, "a")
    for s in PLAN.services:
        k.basculer(MATIN, s.code, NORMAL, "a")
    with pytest.raises(Irregularite, match="À faire, ou à écarter"):
        k.clore(MATIN, "a")
    with pytest.raises(Irregularite, match="dire pourquoi"):
        k.faire(MATIN, "cnil", " ", "a", sans_objet=True)
    for g in PLAN.gestes:
        k.faire(MATIN, g.code, "Exercice", "a", sans_objet=True)
    k.clore(MATIN, "a")
    assert k.a_faire(MATIN) == [] and "Sans objet" in k.recit(MATIN)
    k.ecrire(tmp_path / "crise.json")
    relue = Crise(PLAN)
    relue.relire(tmp_path / "crise.json")
    assert relue.recit(MATIN) == k.recit(MATIN) and relue.finie == MATIN


def test_what_the_copy_cannot_know():
    assert "du 02/10/2026 au 05/10/2026" in periode_a_refaire(d(10, 2), MATIN)
    assert "jour de l'attaque" in periode_a_refaire(d(10, 5), MATIN)


# --- Back from paper


def test_the_whole_notebook_goes_in(boitier):
    c, plan = relire(boitier.dossier)
    r = ressaisir(c, cahier(), plan, d(10, 30), SECRETAIRE)
    assert r.refus == () and len(r.faites) == 8
    assert r.commune.etat_civil.actes["N-2026-0002"].dresse_le == d(10, 7)
    assert r.commune.services.presences["cantine", d(10, 8)] == ["enfant-1", "enfant-3"]
    assert "N-2026-0002" not in c.etat_civil.actes  # the one from the box is as it was
    assert r.commune.verifier() == []
    encore = ressaisir(r.commune, Cahier("2026-10-05", ()), plan, d(10, 30), SECRETAIRE)
    assert encore.refus == ("Le cahier 2026-10-05 est déjà repris",)


def test_one_bad_slip_keeps_everything_out_and_all_are_told():
    r = reprendre(
        ("presences", d(10, 5), SECRETAIRE, {"service": "cantine", "presents": ["inconnu"]}),
        ("courrier", d(10, 6), SECRETAIRE, {"correspondant": "x", "objet": "y"}),
        ("decision", d(10, 6), SECRETAIRE, {"objet": "x", "articles": ["y"]}),
        ("facture", d(10, 7), MAIRE,
         {"sens": "depense", "compte": "60632", "montant": 99999, "tiers": "x", "objet": "y", "piece": "z"}),
        ("courrier", d(10, 8), SECRETAIRE, {"correspondant": "x", "objet": "y", "service": "Accueil"}),
    )  # fmt: skip
    assert r.commune is None and len(r.faites) == 1
    for refus, attendu in zip(r.refus, ("Non inscrits", "il manque service", "ne permet pas", "disponibles"), strict=True):
        assert attendu in refus


def test_a_gap_in_the_civil_numbers_is_refused():
    valeurs = {"nom": "Essai", "prenoms": "Max", "deces": d(10, 6), "lieu": "Ici"}
    fiche = ("acte", d(10, 6), "elu-02", {"registre": "deces", "numero": "D-2026-0002", "valeurs": valeurs})
    assert "la suite est D-2026-0001" in reprendre(fiche).refus[0]


def test_slips_go_in_by_day_whatever_their_order():
    lettre = {"correspondant": "x", "objet": "y", "service": "Accueil"}
    r = reprendre(("courrier", d(10, 9), SECRETAIRE, lettre), ("courrier", d(10, 6), SECRETAIRE, lettre))
    assert r.commune.courrier.lettres["A-2026-0001"].arrivee == d(10, 6)
    tard = reprendre(("courrier", d(11, 9), SECRETAIRE, lettre))
    assert "après la reprise" in tard.refus[0]


def test_a_missing_or_double_slip_shows():
    def f(n):
        return Fiche(n, "annulee", d(10, 6), "a", {})

    assert Cahier("c", (f(1), f(4), f(4), f(2))).defauts() == [
        "Fiche 4 : ce numéro sert deux fois",
        "Fiche 3 : elle manque. La retrouver, ou l'inscrire comme « annulee »",
    ]


@pytest.mark.parametrize("verse, du, suite", [("1484.73", 0, None), ("1000", 48473, "il reste 484,73"), ("1500", 0, "15,27")])
def test_an_advance_is_set_against_the_real_pay(verse, du, suite):
    avant_ = COMMUNE.comptes.solde("515", 2026)
    r = reprendre(
        (
            "paie",
            d(10, 27),
            SECRETAIRE,
            {"mois": d(10, 1), "verses": {"contrat-1": verse}, "paye_par": COMPTABLE, "compte": "515"},
        )
    )
    assert r.refus == ()
    nets = [f for f in r.commune.comptes.factures.values() if f.tiers == "personnel" and "octobre" in f.libelle]
    assert sum(f.reste for f in nets) == du
    assert avant_ - r.commune.comptes.solde("515", 2026) == 148473 - du
    assert (suite in r.suites[0]) if suite else r.suites == ()


def test_every_agent_must_be_in_the_pay_slip():
    r = reprendre(("paie", d(10, 27), SECRETAIRE, {"mois": d(10, 1), "verses": {}, "paye_par": COMPTABLE, "compte": "515"}))
    assert "0 compris : contrat-1" in r.refus[0]


def test_a_notebook_that_cannot_be_read(tmp_path):
    f = tmp_path / "c.toml"
    for texte, attendu in (("code = ", "c.toml"), ('code = "x"\nfiches = [{ numero = 1 }]', "fiches"),
                           ('code = "x"\nfiches = [{ numero = 1, genre = "x", jour = 2026-10-05, auteur = "a" }]', "unknown genre")):  # fmt: skip
        f.write_text(texte, encoding="utf-8")
        with pytest.raises(ValueError, match=attendu):
            lire_cahier(f)


def test_the_example_runs(capsys):
    assert mener_la_crise().finie
    assert lancer_continuite([]) == 0
    dit = capsys.readouterr().out
    assert "rien à signaler" in dit and "Fiche 8" in dit and "Hors délai" not in dit
    with pytest.raises(SystemExit):
        lancer_continuite(["controler"])
