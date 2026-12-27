"""Branches from Eurostat's symmetric input-output tables, for a country the OECD's tables do not split between home and imports.

These tables already say what each product is made of, so nothing has to be split between branches: here a branch is everything that
makes its product, wherever that is done. Read on DBnomics, which republishes Eurostat unchanged.
"""

import json
import time
import urllib.parse
from collections import defaultdict

from packs.commun import Dossier
from packs.ocde import telecharger
from socle.branches import BRANCHES, HORS_BRANCHE, USAGES, CompteBranche, TableauBranches

JEU = "naio_10_cp1700"
ADRESSE = f"https://api.db.nomics.world/v22/series/Eurostat/{JEU}"
LICENCE = "Réutilisation avec mention de la source : https://ec.europa.eu/eurostat/help/copyright-notice"
PAGE, PAUSE, ESSAIS = 1000, 5.0, 8  # DBnomics refuses whoever asks too fast
ORIGINES = ("DOM", "IMP")  # made in the country, imported
USAGE_DE = {
    "P3_S14": "menages",
    "P3_S15": "menages",
    "P3_S13": "administrations",
    "P51G": "investissement",
    "P5M": "investissement",
    "P6": "exportations",
}
COMPTES = {"P1": "production", "P2_ADJ": "achats", "B1G": "valeur_ajoutee", "D1": "salaires"}


def _lire_page(filtre: dict[str, list[str]], debut: int) -> dict:
    q = urllib.parse.urlencode({"dimensions": json.dumps(filtre), "observations": 1, "limit": PAGE, "offset": debut})
    for essai in range(ESSAIS):
        try:
            return json.loads(telecharger(f"{ADRESSE}?{q}"))
        except OSError:
            if essai == ESSAIS - 1:
                raise
            time.sleep(PAUSE * 4 * (essai + 1))
    raise AssertionError


def rafraichir(dossier: Dossier, pays: str, annees: set[str], branche_de: dict[str, str]) -> dict:
    """Freeze the cells that `lire` uses, as published, zeros left out."""
    observations, date = [], ""
    for origine in ORIGINES:
        debut, total = 0, 1
        while debut < total:
            page = _lire_page({"geo": [pays], "unit": ["MIO_EUR"], "stk_flow": [origine]}, debut)
            date, total, debut = page["dataset"]["indexed_at"][:10], page["series"]["num_found"], debut + PAGE
            for x in page["series"]["docs"]:
                ligne, colonne = _code(x["dimensions"]["prd_ava"]), _code(x["dimensions"]["prd_use"])
                if (ligne in branche_de or ligne in COMPTES) and (colonne in branche_de or colonne in USAGE_DE):
                    observations += [
                        (f"{origine};{ligne};{colonne}", p, str(v))
                        for p, v in zip(x["period"], x["value"], strict=True)
                        if p in annees and v not in ("NA", None) and float(v)
                    ]
            time.sleep(PAUSE)
    fiche = {
        "titre": "Tableau entrées-sorties symétrique aux prix de base, produit par produit, millions d'euros",
        "source": f"Eurostat, jeu {JEU}, repris par DBnomics le {date}",
        "producteur": "Eurostat",
        "licence": LICENCE,
        "url": f"{ADRESSE}?dimensions=" + urllib.parse.quote(json.dumps({"geo": [pays], "unit": ["MIO_EUR"]})),
    }
    return dossier.figer("symetrique", observations, fiche)


def _code(eurostat: str) -> str:
    """CPA_C10-12 -> C10T12, as the OECD writes it."""
    return eurostat.removeprefix("CPA_").replace("-", "T")


def branches_de(codes: dict[str, tuple[str, ...]]) -> dict[str, str]:
    """Eurostat's 65 products, each with its branch. Sections that make one branch are matched by their letter."""
    detail = {c: b for b, cs in codes.items() for c in cs if len(c) > 1}
    produits = {
        "A": "A01 A02 A03", "B": "B", "D": "D", "E": "E36 E37T39", "F": "F", "G": "G45 G46 G47", "H": "H49 H50 H51 H52 H53", "I": "I",
        "K": "K64 K65 K66", "L": "L68A L68B", "N": "N77 N78 N79 N80T82", "O": "O", "P": "P", "R": "R90T92 R93", "S": "S94 S95 S96",
        "T": "T", "U": "U",
    }  # fmt: skip
    lettres = {cs[0]: b for b, cs in codes.items() if len(cs[0]) == 1}
    return detail | {p: lettres[lettre] for lettre, noms in produits.items() for p in noms.split()}


def lire(dossier: Dossier, annee: int, branche_de: dict[str, str]) -> TableauBranches:
    ventes: dict[str, dict[str, float]] = {b: dict.fromkeys(BRANCHES, 0.0) for b in BRANCHES}
    demande = {u: dict.fromkeys(BRANCHES, 0.0) for u in USAGES}
    produits = (*BRANCHES, HORS_BRANCHE)
    achats_importes = {p: dict.fromkeys(BRANCHES, 0.0) for p in produits}
    demande_importee = {u: dict.fromkeys(produits, 0.0) for u in USAGES}
    comptes: dict[str, dict[str, float]] = {b: defaultdict(float) for b in BRANCHES}
    payes = dict.fromkeys(USAGES, 0.0)
    for x in dossier.lire("symetrique"):
        if x["annee"] != annee:
            continue
        (origine, ligne, colonne), v = x["cle"].split(";"), x["valeur"]
        vers_branches, vers_usages = (ventes, demande) if origine == "DOM" else (achats_importes, demande_importee)
        if ligne in COMPTES:
            if colonne in branche_de:
                comptes[branche_de[colonne]][COMPTES[ligne]] += v
            elif ligne == "P2_ADJ":  # what users pay, taxes on products included
                payes[USAGE_DE[colonne]] += v
        elif colonne in USAGE_DE:
            vers_usages[USAGE_DE[colonne]][branche_de[ligne]] += v
        else:
            vers_branches[branche_de[ligne]][branche_de[colonne]] += v
    if not any(payes.values()):
        raise ValueError(f"no symmetric table for {annee}")
    comptes_branches = {b: CompteBranche(*(comptes[b][c] for c in COMPTES.values())) for b in BRANCHES}
    aucune = dict.fromkeys(BRANCHES, 0.0)
    return TableauBranches(annee, comptes_branches, ventes, aucune, achats_importes, demande, demande_importee, payes)
