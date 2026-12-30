import copy
from datetime import date

import pytest

from ecran.carte import NIVEAUX
from packs import cartes, rafraichir
from packs.fr import argent_public


@pytest.fixture(scope="module")
def mesures():
    return cartes.mesurer()


def test_every_source_of_the_map_is_read_again_or_watched():
    """A source nobody reads again would age without a word."""
    lues = cartes.sources()
    guettees = {(g["niveau"], g["source"]) for g in cartes.guets()}
    for code, construire in NIVEAUX.items():
        for source, fiche in construire()["sources"].items():
            if source not in lues[code]:
                assert (code, source) in guettees, f"{code}, {source}: neither read again nor watched"
                continue
            tache, dossier, extrait = lues[code][source]
            assert tache in rafraichir.TACHES
            assert cartes._fiche(dossier, extrait)["extrait_le"] == fiche["extrait_le"]


def test_a_later_edition_is_seen_and_a_lost_one_is_an_error(monkeypatch):
    def catalogue(*retires, ajoute=()):
        noms = {
            "plf2024-v-and-m-t1-liste-des-taxes-affectees",
            "projet-de-loi-relatif-aux-resultats-de-la-gestion-et-portant-approbation-des-comptes-de-lannee-plrg-2025",
            "plf-2027-operateurs-budgets-initiaux-compte-resultat",
            "plf25-donnees-de-l-annexe-jaune-effort-financier-de-l-etat-en-faveur-des-associations",
            "comptes-individuels-des-communes-fichier-global-2023-2024",
            "comptes-individuels-des-communes-fichier-global-2025",
        }
        noms = (noms - set(retires)) | set(ajoute)

        def lire(url):
            if "catalog/exports" in url:
                return cartes.json.dumps([{"dataset_id": n} for n in noms])
            if "data.gouv" in url:
                return '{"resources": [{"url": "https://x/hospidiag_opendata_2015.xlsx"}]}'
            return '{"results": [{"exer": "2025"}]}'

        monkeypatch.setattr(cartes, "lire", lire)

    monkeypatch.setattr(cartes, "_tables_ocde", lambda: {("A", "T"): {"1.0": ["public.taxes"]}})
    monkeypatch.setattr(cartes, "lire_ocde", lambda *_: '<structure:Dataflow id="T" version="1.0">')
    catalogue()
    assert cartes.chercher() == {}
    catalogue(ajoute=["plrg-2028"])
    monkeypatch.setattr(cartes, "lire_ocde", lambda *_: '<structure:Dataflow id="T" version="1.1">')
    trouvees = cartes.chercher()
    assert "l'édition 2028 est parue, la carte lit 2025" in trouvees["service.ministeres"]
    assert "la version 1.1 est parue" in trouvees["public.taxes"]
    catalogue("projet-de-loi-relatif-aux-resultats-de-la-gestion-et-portant-approbation-des-comptes-de-lannee-plrg-2025")
    with pytest.raises(RuntimeError, match="n'est plus là"):
        cartes.chercher()


def test_a_source_copied_by_hand_is_asked_for_when_its_time_comes():
    assert "service.branches" not in cartes.a_relire(date(2026, 10, 1))
    assert "devrait être parue depuis le 01/11/2026" in cartes.a_relire(date(2026, 11, 2))["service.branches"]


def test_nothing_moves_when_nothing_moved(mesures):
    assert not any("erreur" in x for x in mesures.values())
    assert cartes.comparer(mesures, mesures) == {}


def test_a_move_a_new_year_and_a_broken_level_are_told(mesures):
    apres = copy.deepcopy(mesures)
    apres["monde"]["montants"] |= {"2025|Transferts versés, Test": 3.0, "2026|Transferts versés, Test": 4.0}
    ligne = next(k for k in apres["service"]["montants"] if "Communes : " in k)
    apres["service"]["montants"] = {
        (k.replace("2025|", "2026|") if "|Communes : " in k else k): v for k, v in apres["service"]["montants"].items()
    }
    vu = cartes.comparer(mesures, apres)
    assert vu["monde"] == {"nouvelles": ["2026"], "revisions": [["Transferts versés, Test", "2025", 0.0, 3.0]], "autres": 0}
    assert ligne.startswith("2025|")
    assert vu["service"] == {"nouvelles": ["Communes 2026"], "revisions": [], "autres": 0}
    texte = "\n".join(cartes.rapport(mesures, apres | {"public": {"titre": "public", "erreur": "KeyError, x"}}))
    assert "| Transferts versés, Test | 2025 | 0,00 | 3,00 |" in texte
    assert "public : KeyError, x" in texte


def test_the_journal_keeps_the_latest_readings(monkeypatch, tmp_path):
    monkeypatch.setattr(cartes, "DOSSIER", cartes.Dossier(tmp_path))
    cartes._ecrire("journal.json", {"depuis": "2026-01-01", "lectures": []})
    cartes.noter({})
    assert cartes._lire("journal.json")["lectures"] == []
    for i in range(cartes.LECTURES + 2):
        cartes.noter({"monde": {"nouvelles": [str(i)], "revisions": [], "autres": 0}})
    lectures = cartes._lire("journal.json")["lectures"]
    assert len(lectures) == cartes.LECTURES
    assert lectures[0]["niveaux"]["monde"]["nouvelles"] == [str(cartes.LECTURES + 1)]


def test_a_new_tax_does_not_stop_the_map(monkeypatch):
    lire = argent_public.DOSSIER.toml
    monkeypatch.setattr(
        type(argent_public.DOSSIER),
        "toml",
        lambda self, nom: _sans_une_taxe(lire(nom)) if nom == "taxes.toml" else tomls(self, nom),
    )
    caches = (argent_public.taxes, argent_public.par_taxe)
    for c in caches:
        c.cache_clear()
    try:
        assert len(argent_public.sans_nom()) == 1
        niveau = argent_public.niveau_public()
        assert any(n.get("note") == argent_public.SANS_NOM for n in niveau["noeuds"].values())
    finally:
        for c in caches:
            c.cache_clear()


tomls = cartes.Dossier.toml


def _sans_une_taxe(taxes):
    code = next(c for c, t in taxes.items() if "_L" in c and "pour" not in t)
    return {c: t for c, t in taxes.items() if c != code}


def test_the_journal_keeps_how_much_is_unknown(monkeypatch, mesures):
    """One measure for each day that changed something, and nothing written when nothing moved."""
    ecrits, journal = (
        [],
        {"depuis": "2026-01-01", "lectures": [], "mesures": [{"le": "2026-01-01", "niveaux": {"monde": {"inconnu": 0.5}}}]},
    )
    monkeypatch.setattr(cartes, "_lire", lambda _: journal)
    monkeypatch.setattr(cartes, "_ecrire", lambda _, x: ecrits.append(x))
    cartes.noter({}, mesures)
    assert [len(x["mesures"]) for x in ecrits] == [2] and ecrits[0]["mesures"][1]["niveaux"]["monde"]["inconnu"] < 0.5
    journal = ecrits[0]
    cartes.noter({}, mesures)
    assert len(ecrits) == 1


def test_the_report_says_how_the_unknown_moved(mesures):
    avant = {"monde": mesures["monde"] | {"parts": {"inconnu": 0.5}}}
    assert "| 50,00 % |" in "\n".join(cartes.rapport(avant, {"monde": mesures["monde"]}))
