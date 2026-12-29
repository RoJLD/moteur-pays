import json

import pytest

from packs import calibrage, ocde, rafraichir
from packs.commun import Dossier

LIGNES = [("A", "2024", "1.0"), ("A", "2025", "2.0")]


@pytest.fixture
def pack(tmp_path, monkeypatch):
    """A country with one extract, frozen on an old date."""
    monkeypatch.setattr(rafraichir, "PACKS", tmp_path)
    dossier = Dossier(tmp_path / "xx")
    dossier.racine.mkdir()
    fiche = dossier.figer("pib", LIGNES, {}) | {"extrait_le": "2020-01-01"}
    dossier.ecrire_manifeste({"pib": fiche})
    return dossier


def figer(dossier, lignes):
    dossier.ecrire_manifeste({"pib": dossier.figer("pib", lignes, {})})


def test_an_extract_that_did_not_move_keeps_its_file_and_date(pack):
    avant = rafraichir._photo()
    figer(pack, [("A", "2024", "1.0000000000000002"), ("A", "2025", "2")])
    rafraichir.garder_inchanges(avant)
    assert rafraichir._photo() == avant
    assert rafraichir.differences(avant) == []


def test_a_revision_is_kept_dated_and_told(pack):
    avant = rafraichir._photo()
    figer(pack, [("A", "2025", "2.5"), ("A", "2026", "3")])
    rafraichir.garder_inchanges(avant)
    assert pack.manifeste()["pib"]["extrait_le"] != "2020-01-01"
    pack.lire("pib")  # still matches its digest
    (ligne,) = rafraichir.differences(avant)
    assert "1 ajoutées, 1 retirées, 1 révisées. Dernière période ajoutée : 2026" in ligne
    assert "25 %, `A` en 2025, de 2 à 2,5" in ligne


def test_a_source_that_fails_midway_leaves_the_data_as_it_was(pack, monkeypatch, tmp_path):
    avant = rafraichir._photo()

    def tomber(_):
        pack.figer("pib", [("A", "2025", "9")], {})
        raise OSError("source down")

    mesures = {"resultats": {}, "controles": {}, "avertissements": []}
    monkeypatch.setattr(rafraichir, "_lancer", tomber)
    monkeypatch.setattr(rafraichir, "_mesurer_a_part", lambda: mesures)
    monkeypatch.setattr(rafraichir, "_recaler_a_part", lambda: None)
    monkeypatch.setattr(rafraichir, "RAPPORT", tmp_path / "sorties" / "r.md")
    assert rafraichir.main(["fr"]) == 1
    assert rafraichir._photo() == avant
    assert "fr : OSError, source down" in (tmp_path / "sorties" / "r.md").read_text(encoding="utf-8")


def test_the_report_shows_a_check_that_turns_and_leaves_tolerances_alone():
    avant = {"resultats": {"dette": 100.0}, "controles": {"x": ["ok", "1", "1"]}, "avertissements": []}
    apres = {"resultats": {"dette": 101.0}, "controles": {"x": ["echec", "1", "2"]}, "avertissements": []}
    texte = rafraichir.rapport(["- `a.csv` : 1 révisées"], avant, apres, {})
    assert "| dette | 100,0 | 101,0 |" in texte
    assert "x : passe avant, échoue maintenant (attendu 1, obtenu 2)" in texte
    assert "ne tourne plus" in rafraichir.rapport(["- x"], avant, {"erreur": "KeyError: 2026"}, {})
    assert "| dette | absent | 101,0 |" in rafraichir.rapport(["- x"], {"erreur": "KeyError: 2026"}, apres, {})


@pytest.mark.parametrize("pays", calibrage.PAYS)
def test_the_copied_outlook_is_the_one_in_the_extracts(pays):
    """Also proves that recomputing changes nothing when the extracts did not move, comments included."""
    for chemin, texte in calibrage.recaler(pays).items():
        assert texte == chemin.read_text(encoding="utf-8"), chemin


def test_a_new_edition_moves_values_years_and_names():
    texte = (rafraichir.PACKS / "it" / "calibrage.toml").read_text(encoding="utf-8")
    annees = range(2020, 2030)
    ocde_ = {
        "GDP": {a: 100 * 1.02 ** (a - 2020) for a in annees},
        "IRL": dict.fromkeys(annees, 5.0),
        "IRS": dict.fromkeys(annees, 3.0),
    }
    fmi = {
        "GGXCNL_NGDP": dict.fromkeys(range(2020, 2033), -6.04),
        "PPPGDP": {2029: 100.0, 2032: 200.0},
        "PPPEX": {2029: 2.0, 2032: 1.03**3},
    }
    nouveau = calibrage.recaler_calibrage(texte, ocde_, fmi, "122", "octobre 2027")
    assert (
        "[croissance_nominale]  # in %; the last year holds from then on\n2026 = 2.0\n2027 = 2.0\n2028 = 2.0\n2029 = 2.0\n2030 = 3.0\n"
        in nouveau
    )
    assert "2032 = 6.0" in nouveau
    assert "2026 à 2029 : OCDE, Perspectives n° 122" in nouveau
    assert "moyenne de 2030 à 2032 selon" in nouveau
    assert "octobre 2026" not in nouveau
    assert "derniere_annee = 2035" in nouveau


def test_only_figures_quoted_from_the_imf_follow_it():
    texte = (rafraichir.PACKS / "us" / "publies.toml").read_text(encoding="utf-8")
    fmi = {"GGXWDG_NGDP": dict.fromkeys(range(2020, 2033), 150.0), "GGXCNL_NGDP": dict.fromkeys(range(2020, 2033), -9.0)}
    avant, apres = texte.splitlines(), calibrage.recaler_publies(texte, fmi, "avril 2027").splitlines()
    changees = [b for a, b in zip(avant, apres, strict=True) if a != b]
    assert [x for x in changees if not x.startswith("source")] == ["valeur = 150.0", "valeur = 9.0", "ratio = 150.0"]
    assert all("avril 2027" in x for x in changees if x.startswith("source"))


def test_the_latest_editions_are_read_from_the_publishers(monkeypatch):
    xml = '<structure:Dataflow id="x" version="1.7" isFinal="true"><common:Name xml:lang="en">Economic Outlook No 121<'
    monkeypatch.setattr(ocde, "telecharger", lambda *_: xml)
    ocde.edition_ocde.cache_clear()
    assert ocde.edition_ocde() == ("1.7", "121")
    ocde.edition_ocde.cache_clear()
    source = {"indicators": {c: {"source": "World Economic Outlook (April 2027)"} for c in ocde.FMI}}
    monkeypatch.setattr(ocde, "telecharger", lambda *_: json.dumps(source))
    assert ocde.edition_fmi() == "avril 2027"


def test_the_pause_between_two_downloads_from_the_oecd(monkeypatch):
    attentes = []
    monkeypatch.setattr(ocde.time, "sleep", attentes.append)
    monkeypatch.setattr(ocde, "PAUSE_OCDE", 61.0)
    monkeypatch.setattr(ocde, "_derniere_demande", float("-inf"))
    ocde._attendre_ocde()
    ocde._attendre_ocde()
    assert attentes[0] == 0
    assert 60 < attentes[1] <= 61


def test_every_command_that_freezes_data_is_refreshed():
    """A new source that nobody adds to `TACHES` would age without a word."""
    a_part = {
        "packs.rafraichir",
        "packs.calibrage",
        "modules.traites.extraire",  # outside packs/, which is all a refresh watches
    }
    racine = rafraichir.RACINE
    fichiers = [*(racine / "packs").rglob("*.py"), *(racine / "modules").rglob("extraire.py")]
    commandes = {
        ".".join(p.relative_to(racine).with_suffix("").parts) for p in fichiers if "__main__" in p.read_text(encoding="utf-8")
    }
    assert commandes - a_part == {tache[0] for tache in rafraichir.TACHES.values()}
