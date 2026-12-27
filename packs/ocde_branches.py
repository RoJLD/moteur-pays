"""Branches of activity from the OECD's supply and use tables, for any country that publishes what is imported.

`python -m packs.ocde_branches` refreshes every country, `python -m packs.ocde_branches fr` one. A country is a file,
`packs/<code>/branches/pays.toml`; its extracts go beside it. With `tableaux = "eurostat"` in that file, the table itself comes from
`packs/eurostat_branches.py`; emissions and published contents still come from here.
"""

import csv
import io
import sys
import tomllib
from collections import defaultdict
from functools import cache
from pathlib import Path

from packs import eurostat_branches
from packs.commun import Dossier
from packs.ocde import LICENCES, telecharger
from socle.branches import BRANCHES, HORS_BRANCHE, USAGES, CompteBranche, TableauBranches

RACINE = Path(__file__).parent
API = "https://sdmx.oecd.org/public/rest/data"
API_EMISSIONS = f"{API}/OECD.SDD.NAD.SEEA,DSD_AEA@DF_AEA,1.2"
API_TIVA = "https://sdmx.oecd.org/sti-public/rest/data"
# The OECD's headings behind each of the 38 branches.
CODES = {
    "AZ": ("A",), "BZ": ("B",), "CA": ("C10T12",), "CB": ("C13T15",), "CC": ("C16", "C17", "C18"), "CD": ("C19",),
    "CE": ("C20",), "CF": ("C21",), "CG": ("C22", "C23"), "CH": ("C24", "C25"), "CI": ("C26",), "CJ": ("C27",),
    "CK": ("C28",), "CL": ("C29", "C30"), "CM": ("C31_32", "C33"), "DZ": ("D",), "EZ": ("E",), "FZ": ("F",), "GZ": ("G",),
    "HZ": ("H",), "IZ": ("I",), "JA": ("J58", "J59_60"), "JB": ("J61",), "JC": ("J62_63",), "KZ": ("K",), "LZ": ("L",),
    "MA": ("M69_70", "M71"), "MB": ("M72",), "MC": ("M73", "M74_75"), "NZ": ("N",), "OZ": ("O",), "PZ": ("P",),
    "QA": ("Q86",), "QB": ("Q87_88",), "RZ": ("R",), "SZ": ("S",), "TZ": ("T",), "UZ": ("U",),
}  # fmt: skip
BRANCHE_DE = {c: b for b, codes in CODES.items() for c in codes}
PRODUITS_EUROSTAT = eurostat_branches.branches_de(CODES)
USAGE_DE = {"P3S14DC": "menages", "P3S15": "menages", "P3S13": "administrations", "P5": "investissement", "P6": "exportations"}

_A, _P = "+".join(BRANCHE_DE), "+".join(f"CPA08_{c}" for c in BRANCHE_DE)
SANS_BRANCHE = "_X"  # second-hand goods and purchases abroad, which some countries keep apart
_FINALS = "+".join(USAGE_DE)
# Title, table, key after the country, dimensions kept in the extract's own key.
TABLES = {
    "emplois_interieurs": (
        "Emplois de la production intérieure par produit, aux prix de base",
        "DF_USEBP_T1611",
        f"P2+{_FINALS}.{_A}+_Z.{_P}..B.V.",
    ),
    "emplois_importes": (
        "Emplois des produits importés, aux prix de base",
        "DF_USEBP_T1612",
        f"P2+{_FINALS}.{_A}+_Z.{_P}+{SANS_BRANCHE}..B.V.",
    ),
    "production": (
        "Production par branche et par produit, aux prix de base",
        "DF_SUPPLY_T1500",
        f"P1+P7ADJ.{_A}+_Z.{_P}+{SANS_BRANCHE}..B.V.",
    ),
    "comptes": ("Production, achats, valeur ajoutée et salaires par branche", "DF_USEVA_T1600", f"P1+P2+B1G+D1.{_A}._T...V."),
    "prix_payes": ("Demande finale aux prix payés, tous produits", "DF_USEPP_T1600", f"{_FINALS}._Z._T..O.V."),
}
DIMENSIONS = ("TRANSACTION", "ACTIVITY", "PRODUCT")
TIVA = {
    "CONS_VA_SH": "Part du pays dans la valeur ajoutée de sa consommation",
    "GFCF_VA_SH": "Part du pays dans la valeur ajoutée de son investissement",
    "FD_VA_SH": "Part du pays dans la valeur ajoutée de sa demande finale intérieure",
    "EXGR_FVA": "Part étrangère dans la valeur ajoutée des exportations",
}

MENAGES = "HH"  # what households emit themselves, by driving and heating
GAZ = {"GHG": "tous les gaz à effet de serre", "CO2": "CO2 seul"}


def pays_couverts() -> list[str]:
    return sorted(p.parent.parent.name for p in RACINE.glob("*/branches/pays.toml"))


def fiche_pays(code: str) -> dict:
    chemin = RACINE / code / "branches" / "pays.toml"
    if not chemin.exists():
        raise ValueError(f"{code}: no branches yet, only for {', '.join(pays_couverts())}")
    return tomllib.loads(chemin.read_text(encoding="utf-8"))


def _lignes(url: str, pays: str, nom: str) -> list[dict]:
    lignes = list(csv.DictReader(io.StringIO(telecharger(url, "application/vnd.sdmx.data+csv; charset=utf-8"))))
    if autres := {x["REF_AREA"] for x in lignes} - {pays}:
        raise RuntimeError(f"{nom}: asked for {pays}, received {autres}")
    return lignes


def rafraichir(code: str) -> None:
    p = fiche_pays(code)
    dossier, pays, annees = Dossier(RACINE / code / "branches"), p["code"], {str(a) for a in p["annees"]}
    periode = f"startPeriod={min(annees)}&endPeriod={max(annees)}&dimensionAtObservation=AllDimensions"
    commun = {"producteur": "OCDE", "licence": LICENCES["OCDE"]}
    fiches = {}
    eurostat = p.get("tableaux") == "eurostat"
    if eurostat:
        fiches["symetrique"] = eurostat_branches.rafraichir(dossier, p["code_eurostat"], annees, PRODUITS_EUROSTAT)
    for nom, (titre, table, cle) in ({} if eurostat else TABLES).items():
        url = f"{API}/OECD.SDD.NAD,DSD_NASU@{table},2.0/A.{pays}.{cle}?{periode}"
        observations = [
            (";".join(x[d].removeprefix("CPA08_") for d in DIMENSIONS), x["TIME_PERIOD"], x["OBS_VALUE"])
            for x in _lignes(url, pays, nom)
            if x["TIME_PERIOD"] in annees and x["OBS_VALUE"] and float(x["OBS_VALUE"])  # an absent cell is a zero
        ]
        fiches[nom] = dossier.figer(nom, observations, {"titre": titre, "source": f"OCDE, jeu {table}", **commun, "url": url})
    url = f"{API_TIVA}/OECD.STI.PIE,DSD_TIVA_MAINSH@DF_MAINSH,1.2/{'+'.join(TIVA)}.{pays}._T.D+W..A?{periode}"
    observations = [
        (x["MEASURE"], x["TIME_PERIOD"], x["OBS_VALUE"])
        for x in _lignes(url, pays, "contenu_publie")
        if x["TIME_PERIOD"] in annees and x["COUNTERPART_AREA"] == ("W" if x["MEASURE"] == "EXGR_FVA" else "D")
    ]
    fiche = {"titre": " ; ".join(TIVA.values()) + ", en %", "source": "OCDE, TiVA édition 2026", **commun, "url": url}
    fiches["contenu_publie"] = dossier.figer("contenu_publie", observations, fiche)
    if methode := p.get("emissions"):
        cle = f"{pays}.A.EMISSIONS.T_CO2E.N.{'+'.join(BRANCHE_DE)}+{MENAGES}.{'+'.join(GAZ)}.RES.{methode}."
        url = f"{API_EMISSIONS}/{cle}?{periode}"
        observations = [
            (f"{x['POLLUTANT']};{x['ACTIVITY']}", x["TIME_PERIOD"], x["OBS_VALUE"])
            for x in _lignes(url, pays, "emissions")
            if x["TIME_PERIOD"] in annees and x["OBS_VALUE"]
        ]
        fiche = {"titre": "Émissions des résidents par branche et des ménages, en tonnes d'équivalent CO2", **commun, "url": url}
        fiches["emissions"] = dossier.figer("emissions", observations, {"source": "OCDE, jeu DF_AEA", **fiche})
    dossier.ecrire_manifeste(fiches)
    for nom, fiche in fiches.items():
        print(f"{code} {nom}: {fiche['observations']} observations")


def _grille(lignes, colonnes) -> dict[str, dict[str, float]]:
    return {i: dict.fromkeys(colonnes, 0.0) for i in lignes}


@cache
def charger(code: str, annee: int | None = None) -> TableauBranches:
    """The tables give what each branch buys of each product. Each product is then split between the branches that make it,
    in proportion to what they make: a branch's customers all buy the same mix ("fixed product sales structure").
    """
    p = fiche_pays(code)
    annee = annee or p["annees"][-1]
    if annee not in p["annees"]:
        raise ValueError(f"{code}: no branch table for {annee}, only {', '.join(map(str, p['annees']))}")
    dossier = Dossier(RACINE / code / "branches")
    if p.get("tableaux") == "eurostat":
        return eurostat_branches.lire(dossier, annee, PRODUITS_EUROSTAT)

    def lire(nom: str):
        for x in dossier.lire(nom):
            if x["annee"] == annee and x["valeur"] is not None:
                yield *x["cle"].split(";"), x["valeur"]

    fabrique: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))  # fabrique[product][branch]
    fret: dict[str, float] = defaultdict(float)
    autres_ventes = dict.fromkeys(BRANCHES, 0.0)
    for operation, activite, produit, v in lire("production"):
        if operation == "P7ADJ":  # published as a deduction from imports, by product
            fret[produit] -= v
        elif produit == SANS_BRANCHE:
            autres_ventes[BRANCHE_DE[activite]] += v
        else:
            fabrique[produit][BRANCHE_DE[activite]] += v
    parts = {}
    for produit, par_branche in fabrique.items():
        total = sum(par_branche.values())
        parts[produit] = {b: v / total for b, v in par_branche.items()}
        for b, part in parts[produit].items():
            autres_ventes[b] += part * fret[produit]

    ventes, demande = _grille(BRANCHES, BRANCHES), _grille(USAGES, BRANCHES)
    for operation, activite, produit, v in lire("emplois_interieurs"):
        for b, part in parts[produit].items():
            if operation == "P2":
                ventes[b][BRANCHE_DE[activite]] += part * v
            else:
                demande[USAGE_DE[operation]][b] += part * v
    produits = (*BRANCHES, HORS_BRANCHE)
    achats_importes, demande_importee = _grille(produits, BRANCHES), _grille(USAGES, produits)
    for operation, activite, produit, v in lire("emplois_importes"):
        if operation == "P2":
            achats_importes[BRANCHE_DE.get(produit, HORS_BRANCHE)][BRANCHE_DE[activite]] += v
        else:
            demande_importee[USAGE_DE[operation]][BRANCHE_DE.get(produit, HORS_BRANCHE)] += v

    c: dict[tuple[str, str], float] = defaultdict(float)
    for operation, activite, _, v in lire("comptes"):
        c[operation, BRANCHE_DE[activite]] += v
    comptes = {b: CompteBranche(c["P1", b], c["P2", b], c["B1G", b], c["D1", b]) for b in BRANCHES}
    payes = dict.fromkeys(USAGES, 0.0)
    for operation, _, _, v in lire("prix_payes"):
        payes[USAGE_DE[operation]] += v
    return TableauBranches(annee, comptes, ventes, autres_ventes, achats_importes, demande, demande_importee, payes)


def contenu_publie(code: str, annee: int) -> dict[str, float]:
    """Foreign share of value added by use, as the OECD computes it from its own world table."""
    lignes = Dossier(RACINE / code / "branches").lire("contenu_publie")
    v = {x["cle"]: x["valeur"] / 100 for x in lignes if x["annee"] == annee}
    return {c: x if c == "EXGR_FVA" else 1 - x for c, x in v.items()}


@cache
def emissions(code: str, annee: int) -> dict[str, dict[str, float]]:
    """emissions[gas][branch], in tonnes of CO2 equivalent, with households' own under MENAGES. A gas can be missing."""
    if "emissions" not in fiche_pays(code):
        raise ValueError(f"{code}: no emissions by branch")
    resultat: dict[str, dict[str, float]] = {}
    for x in Dossier(RACINE / code / "branches").lire("emissions"):
        if x["annee"] == annee:
            gaz, activite = x["cle"].split(";")
            par_branche = resultat.setdefault(gaz, dict.fromkeys((*BRANCHES, MENAGES), 0.0))
            par_branche[BRANCHE_DE.get(activite, activite)] += x["valeur"]
    if not resultat:
        raise ValueError(f"{code}: no emissions by branch for {annee}")
    return resultat


def annee_des_emissions(code: str) -> int:
    """The last year with both the branches and their emissions."""
    publiees = {x["annee"] for x in Dossier(RACINE / code / "branches").lire("emissions")}
    return max(publiees & set(fiche_pays(code)["annees"]))


def chiffres_publies(code: str) -> dict[str, list[dict]]:
    """Figures read on a publisher's page, by kind; empty lists for a country that has none yet."""
    chemin = RACINE / code / "branches" / "publies.toml"
    lus = tomllib.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {}
    return {"contenus": [], "prix": [], "emissions": []} | lus


if __name__ == "__main__":
    for demande_pays in sys.argv[1:] or pays_couverts():
        rafraichir(demande_pays)
