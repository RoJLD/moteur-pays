"""What the French State publishes on its own upkeep: its buildings, and every edition of its list of big IT projects.

`python -m packs.fr.etat` downloads them again into `packs/fr/etat/extraits/`. Buildings are added up by ministry, kind, owner and
condition before they come here: no address is kept. Pay comes from the budget already frozen in `packs/fr/budget`. The figures typed by hand are in `packs/fr/etat/etat.toml`.
"""

import io
import json
import re
import zipfile
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from xml.etree import ElementTree

from packs.commun import Dossier
from packs.fr.donnees_publiques import LICENCE, exporter, fiche, telecharger

DOSSIER = Dossier(Path(__file__).parent / "etat")
BUDGET = Dossier(Path(__file__).parent / "budget")
PARC = "parc_immobilier_etat_20211231"  # the later one, for 2023, only holds six ministries
CLES = ("ministere", "type", "type_proprietaire", "etat_de_sante")
PANORAMA = "panorama-des-grands-projets-numeriques-de-letat"
CATALOGUE = f"https://www.data.gouv.fr/api/1/datasets/{PANORAMA}/"
COLONNES = {
    "ministere": "Ministère porteur",
    "projet": "Nom du projet",
    "debut": "Début",
    "duree": "Durée prévisionnelle",
    "cout": "Coût estimé",
}
XML = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def lire_classeur(octets: bytes) -> Iterator[list[str]]:
    """The rows of a workbook's first sheet, as text. The standard library is enough for a plain table."""
    with zipfile.ZipFile(io.BytesIO(octets)) as z:
        textes = [
            "".join(t.text or "" for t in x.iter(f"{XML}t")) for x in ElementTree.fromstring(z.read("xl/sharedStrings.xml"))
        ]
        feuille = ElementTree.fromstring(z.read("xl/worksheets/sheet1.xml"))
    for rang in feuille.iter(f"{XML}row"):
        cases: dict[int, str] = {}
        for c in rang.iter(f"{XML}c"):
            lettres, numero = re.match(r"[A-Z]+", c.get("r"))[0], 0
            for lettre in lettres:
                numero = 26 * numero + ord(lettre) - 64
            v = c.find(f"{XML}v")
            if c.get("t") == "inlineStr":
                cases[numero] = "".join(t.text or "" for t in c.iter(f"{XML}t"))
            elif v is not None and v.text:
                cases[numero] = textes[int(v.text)] if c.get("t") == "s" else v.text
        yield [" ".join(cases.get(i, "").split()) for i in range(1, max(cases, default=0) + 1)]


def _edition(titre: str) -> str:
    """The month in a file's name: `...-si-20241201-20e-parution.xlsx` or `...-si-201803.xlsx` give 2024-12 and 2018-03."""
    trouve = re.search(r"(20\d\d)(\d\d)(?:\d\d)?(?!\d)", titre)
    if not trouve:
        raise ValueError(f"no date in {titre}")
    return f"{trouve[1]}-{trouve[2]}"


def projets_d_une_edition(edition: str, rangs: list[list[str]]) -> list[tuple[str, ...]]:
    # The words after a title change ("en année", "(M€)"), its beginning does not; the bracket of cost comes after the cost.
    ou = {c: next(i for i, t in enumerate(rangs[0]) if t.startswith(debut)) for c, debut in COLONNES.items()}
    lignes = [[r[i] if i < len(r) else "" for i in ou.values()] for r in rangs[1:]]
    return [(edition, *x) for x in lignes if x[list(ou).index("projet")]]


def _projets() -> dict:
    ressources = json.loads(telecharger(CATALOGUE))["resources"]
    lignes = [
        ligne
        for r in ressources
        if r["format"] == "xlsx"
        for ligne in projets_d_une_edition(_edition(r["title"]), list(lire_classeur(telecharger(r["url"]))))
    ]
    source = {"titre": PANORAMA, "source": f"https://www.data.gouv.fr/datasets/{PANORAMA}/", "licence": LICENCE}
    return DOSSIER.figer_table("projets", ("edition", *COLONNES), sorted(lignes), source)


def _parc() -> dict:
    cles = ",".join(CLES)
    rangs = exporter(PARC, select=f"{cles},count(*) as biens,sum(surface_m2) as surface", group_by=cles)
    lignes = [(*(x[c] or "" for c in CLES), x["biens"], f"{float(x['surface'] or 0):.0f}") for x in rangs]
    return DOSSIER.figer_table("parc", (*CLES, "biens", "surface_m2"), sorted(lignes), fiche(PARC))


def _salaires() -> dict:
    """What the 2025 budget sets aside for staff, by ministry. Special accounts are left out: they pay pensions, not posts."""
    nom, sommes = "plf_2025_depenses", defaultdict(float)
    for x in BUDGET.lire_table(nom):
        if x["typebudget"] == "BG" and x["categorie"].startswith("2"):
            sommes[x["ministere"], x["libelle_ministere"]] += float(x["credit_de_paiement"])
    lignes = [(code, titre, f"{v / 1e6:.3f}") for (code, titre), v in sorted(sommes.items())]
    origine = {c: BUDGET.manifeste()[nom][c] for c in ("titre", "source", "licence")}
    return DOSSIER.figer_table("salaires", ("ministere", "nom", "millions"), lignes, origine)


def extraire() -> None:
    fiches = {"parc": _parc(), "projets": _projets(), "salaires": _salaires()}
    DOSSIER.ecrire_manifeste(fiches)
    print({nom: f["observations"] for nom, f in fiches.items()})


if __name__ == "__main__":
    extraire()
