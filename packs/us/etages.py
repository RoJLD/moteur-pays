"""The states of the United States one by one, as members of a level under the federal government.

python -m packs.us.etages etats        # freeze the accounts of every state

Three public files: the Census Bureau's table of state government finances, its file of amounts by item code, which
splits what the federal government hands a state by purpose, and the Bureau of Economic Analysis' GDP by state.
Local governments need no code here: their own files say how to read the source, for `packs/etages_par_fiche`.
"""

import csv
import io
import sys
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from functools import cache
from pathlib import Path

from modules.etages.etage import Membre
from packs.commun import Dossier
from packs.ocde import LICENCES

RACINE = Path(__file__).parent / "etages"
FEUILLE = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
ETAT = "2"  # the Census Bureau's level of estimate for state governments
ENSEMBLE = "United States"
CENSUS = "U.S. Census Bureau"
CITER = "Citer le U.S. Census Bureau comme source des données d'origine seulement, comme le demande le tableau"


def dossier(code: str) -> Dossier:
    return Dossier(RACINE / code)


@cache
def fiche_etage(code: str) -> dict:
    return dossier(code).toml("etage.toml")


def _octets(url: str) -> bytes:
    demande = urllib.request.Request(url, headers={"User-Agent": "python-urllib"})
    with urllib.request.urlopen(demande, timeout=300) as reponse:
        return reponse.read()


def _feuille(classeur: bytes) -> list[list[str]]:
    """The cells of a workbook's first sheet, row by row, empty cells left out."""
    with zipfile.ZipFile(io.BytesIO(classeur)) as z:
        textes = ["".join(t.text or "" for t in x.iter(f"{FEUILLE}t")) for x in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        lignes = ET.fromstring(z.read("xl/worksheets/sheet1.xml")).find(f"{FEUILLE}sheetData")
    sortie = []
    for ligne in lignes:
        valeurs = [(c.get("t"), c.find(f"{FEUILLE}v")) for c in ligne]
        sortie.append([textes[int(v.text)] if t == "s" else v.text for t, v in valeurs if v is not None])
    return sortie


def _comptes(e: dict) -> list[tuple[str, ...]]:
    """(state, line, thousands of dollars) for the lines the level reads, the first time each appears in the table."""
    feuille = _feuille(_octets(e["comptes"]["url"]))
    etats = next(x for x in feuille if ENSEMBLE in x)[1:]
    voulues = {v: k for k, v in e["comptes"].items() if k != "url"}
    sortie, vues = [], set()
    for ligne in feuille:
        poste = " ".join(ligne[0].replace("\xa0", " ").split()) if ligne else ""
        if poste in voulues and poste not in vues:
            vues.add(poste)
            if len(ligne) != len(etats) + 1:
                raise RuntimeError(f"{poste}: {len(ligne) - 1} amounts for {len(etats)} columns")
            sortie += [
                (etat.replace("\xa0", " "), voulues[poste], montant) for etat, montant in zip(etats, ligne[1:], strict=True)
            ]
    if vues != set(voulues):
        raise RuntimeError(f"lines not found in the table: {', '.join(sorted(set(voulues) - vues))}")
    return sortie


def _codes(e: dict) -> list[tuple[str, ...]]:
    """(state code, item code, thousands of dollars) for state governments and the codes the level names."""
    voulus = {c for nom in ("transferts", "autres_recus", "capital_hors_general") for codes in e[nom].values() for c in codes}
    with zipfile.ZipFile(io.BytesIO(_octets(e["sources"]["codes"]))) as z:
        lignes = z.read(e["sources"]["fichier_codes"]).decode("latin-1").splitlines()
    # Fixed positions, from the file's technical documentation: state 1-2, level 3, item code 5-7, amount 9-20.
    return sorted((x[0:2], x[4:7], x[8:20].strip()) for x in lignes if x[2] == ETAT and x[4:7] in voulus)


def _pib(e: dict) -> list[tuple[str, ...]]:
    """(state code, state, millions of dollars) for the level's year."""
    with zipfile.ZipFile(io.BytesIO(_octets(e["sources"]["pib"]))) as z:
        texte = z.read(e["sources"]["fichier_pib"]).decode("latin-1")
    lignes = [x for x in csv.DictReader(io.StringIO(texte)) if x.get("LineCode") == e["sources"]["ligne_pib"]]
    return sorted((x["GeoFIPS"].strip(' "')[:2], x["GeoName"].strip(" *"), x[str(e["annee"])]) for x in lignes)


def extraire(code: str) -> None:
    e, d = fiche_etage(code), dossier(code)
    census = {"producteur": CENSUS, "licence": CITER}
    d.ecrire_manifeste(
        {
            "comptes": d.figer_table(
                "comptes", ("etat", "poste", "milliers"), _comptes(e),
                {"titre": f"Finances des gouvernements des États, {e['annee']}, en milliers de dollars",
                 "source": f"{CENSUS}, Annual Survey of State Government Finances", "url": e["comptes"]["url"], **census},
            ),
            "codes": d.figer_table(
                "codes", ("fips", "code", "milliers"), _codes(e),
                {"titre": f"Ce que les États reçoivent de l'État fédéral et des collectivités, par code, {e['annee']}",
                 "source": f"{CENSUS}, Annual Survey of State and Local Government Finances, fichiers publics",
                 "url": e["sources"]["codes"], **census},
            ),
            "pib": d.figer_table(
                "pib", ("fips", "etat", "millions"), _pib(e),
                {"titre": f"PIB par État en dollars courants, {e['annee']}, en millions de dollars",
                 "source": "Bureau of Economic Analysis, GDP by state, table SAGDP1", "producteur": "BEA",
                 "licence": LICENCES["BEA"], "url": e["sources"]["pib"]},
            ),
        }
    )  # fmt: skip


def _lus(code: str) -> tuple[dict[str, dict[str, float]], dict[str, dict[str, float]], dict[str, float]]:
    """In dollars: each state's lines of the table, its amounts by item code, and its GDP, all by the state's name."""
    d = dossier(code)
    pib = d.lire_table("pib")
    noms = {x["fips"]: x["etat"] for x in pib}
    comptes: dict[str, dict[str, float]] = {}
    for x in d.lire_table("comptes"):
        comptes.setdefault(x["etat"], {})[x["poste"]] = 1e3 * float(x["milliers"])
    codes: dict[str, dict[str, float]] = {}
    for x in d.lire_table("codes"):
        codes.setdefault(noms[x["fips"]], {})[x["code"]] = 1e3 * float(x["milliers"])
    return comptes, codes, {x["etat"]: 1e6 * float(x["millions"]) for x in pib}


def membres(code: str) -> list[Membre]:
    """Each state's general revenue, its general spending less capital outlay, and what the federal government hands it."""
    e = fiche_etage(code)
    comptes, codes, pib = _lus(code)
    sortie = []
    for etat, c in sorted(comptes.items()):
        if etat == ENSEMBLE:
            continue
        recus = {sorte: sum(codes[etat].get(k, 0.0) for k in ks) for sorte, ks in e["transferts"].items()}
        capital = c["capital"] - sum(codes[etat].get(k, 0.0) for ks in e["capital_hors_general"].values() for k in ks)
        sortie.append(Membre(etat, c["recettes"], c["depenses"] - capital, 0.0, recus, {}, pib[etat]))
    return sortie


def ecarts_au_total(code: str) -> dict[str, float]:
    """Two sums against what the table publishes, in dollars: the states against the line for all of them together,
    and for each state the item codes, federal and local, against its line of intergovernmental revenue."""
    e = fiche_etage(code)
    comptes, codes, _ = _lus(code)
    etats = [k for k in comptes if k != ENSEMBLE]
    ecarts = {
        f"{poste}, tous les États": sum(comptes[k][poste] for k in etats) - comptes[ENSEMBLE][poste]
        for poste in comptes[ENSEMBLE]
    }
    voulus = [c for nom in ("transferts", "autres_recus") for ks in e[nom].values() for c in ks]
    for k in etats:
        ecarts[f"reçus, {k}"] = sum(codes[k].get(c, 0.0) for c in voulus) - comptes[k]["recus"]
    return ecarts


if __name__ == "__main__":
    for nom in sys.argv[1:]:
        extraire(nom)
        print(f"{nom}: {len(membres(nom))} membres figés dans {RACINE / nom / 'extraits'}")
