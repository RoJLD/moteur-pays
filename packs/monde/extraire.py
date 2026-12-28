"""Freeze what no country owns: who sells how much to whom, and each country's trade beside its GDP.

python -m packs.monde.extraire [table ...]

The trade table is the OECD's, already balanced: what one country reports as sold is what the other reports as bought.
Who holds whose public debt is the IMF's survey of portfolio investment, read through DBnomics, which republishes it.
"""

import csv
import io
import json
import sys
from urllib.parse import quote

from packs.monde.donnees import DOSSIER, MONDE, monnaies, registre, unions
from packs.ocde import API, LICENCES, telecharger

DEBUT = "2015"
# The 2026 edition is served from this address; the usual one answers with an error.
API_COMMERCE = "https://sdmx.oecd.org/sti-public/rest/data"
CSV = "application/vnd.sdmx.data+csv; charset=utf-8"
DBNOMICS = "https://api.db.nomics.world/v22/series/IMF"


def _lignes(url: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(telecharger(url, CSV))))


def commerce(codes: list[str]) -> dict:
    """Gross exports and imports of goods and services, by partner and in total, in millions of US dollars."""
    pays = "+".join(codes)
    flux = "OECD.STI.PIE,DSD_TIVA_MAINLV@DF_MAINLV,1.2"
    url = f"{API_COMMERCE}/{flux}/EXGR+IMGR.{pays}._T.{pays}+{MONDE}..A?startPeriod={DEBUT}&dimensionAtObservation=AllDimensions"
    lignes = _lignes(url)
    if {(x["UNIT_MEASURE"], x["UNIT_MULT"]) for x in lignes} != {("USD", "6")}:
        raise RuntimeError("commerce: expected millions of US dollars")
    champs = ("MEASURE", "REF_AREA", "COUNTERPART_AREA", "TIME_PERIOD", "OBS_VALUE")
    fiche = {
        "titre": "Exportations et importations brutes de biens et services, par partenaire, en millions de dollars",
        "source": "OCDE, Échanges en valeur ajoutée (TiVA), édition 2026, jeu DF_MAINLV",
        "producteur": "OCDE",
        "licence": LICENCES["OCDE"],
        "url": url,
    }
    return DOSSIER.figer_table("commerce", champs, sorted(tuple(x[c] for c in champs) for x in lignes), fiche)


def commerce_zones(codes: list[str], zones: list[str]) -> dict:
    """What each country sells to, and buys from, each currency union as a whole, in millions of US dollars.

    The trade table names six countries; the others are the rest of the world. This says how much of that rest uses a
    union's currency, which is needed once a currency moves.
    """
    flux = "OECD.STI.PIE,DSD_TIVA_MAINLV@DF_MAINLV,1.2"
    url = (
        f"{API_COMMERCE}/{flux}/EXGR+IMGR.{'+'.join(codes)}._T.{'+'.join(zones)}..A"
        f"?startPeriod={DEBUT}&dimensionAtObservation=AllDimensions"
    )
    lignes = _lignes(url)
    if {(x["UNIT_MEASURE"], x["UNIT_MULT"]) for x in lignes} != {("USD", "6")}:
        raise RuntimeError("commerce_zones: expected millions of US dollars")
    champs = ("MEASURE", "REF_AREA", "COUNTERPART_AREA", "TIME_PERIOD", "OBS_VALUE")
    fiche = {
        "titre": "Exportations et importations brutes de biens et services avec une union monétaire entière, en millions de dollars",
        "source": "OCDE, Échanges en valeur ajoutée (TiVA), édition 2026, jeu DF_MAINLV",
        "producteur": "OCDE",
        "licence": LICENCES["OCDE"],
        "url": url,
    }
    return DOSSIER.figer_table("commerce_zones", champs, sorted(tuple(x[c] for c in champs) for x in lignes), fiche)


def echanges(codes: list[str]) -> dict:
    """GDP, exports and imports in the national accounts, in millions of the national currency."""
    flux = "OECD.SDD.NAD,DSD_NAMAIN10@DF_TABLE1,2.0"
    url = (
        f"{API}/{flux}/A.{'+'.join(codes)}...B1GQ+P6+P7....XDC.V..T0102?startPeriod={DEBUT}&dimensionAtObservation=AllDimensions"
    )
    lignes = _lignes(url)
    if {x["UNIT_MULT"] for x in lignes} != {"6"}:
        raise RuntimeError("echanges: expected millions")
    champs = ("REF_AREA", "TRANSACTION", "TIME_PERIOD", "OBS_VALUE", "CURRENCY")
    fiche = {
        "titre": "PIB, exportations et importations en valeur, annuel, en millions de monnaie nationale",
        "source": "OCDE, jeu DF_TABLE1",
        "producteur": "OCDE",
        "licence": LICENCES["OCDE"],
        "url": url,
    }
    return DOSSIER.figer_table("echanges", champs, sorted(tuple(x[c] for c in champs) for x in lignes), fiche)


EMISSIONS = "https://raw.githubusercontent.com/owid/co2-data/master/owid-co2-data.csv"


def emissions(codes: list[str]) -> dict:
    """CO2 emitted a year by each country and by the world, land-use change included, in millions of tonnes.

    The world's line is the source's own: it also holds international transport and the countries not listed here.
    """
    lignes = [
        (x["iso_code"] or MONDE, x["year"], x["co2_including_luc"])
        for x in csv.DictReader(io.StringIO(telecharger(EMISSIONS, "text/csv")))
        if (x["iso_code"] in codes or x["country"] == "World") and x["year"] >= DEBUT and x["co2_including_luc"]
    ]
    fiche = {
        "titre": "Émissions de CO2 par an, combustibles fossiles et usage des terres, en millions de tonnes",
        "source": "Our World in Data, d'après le Global Carbon Budget 2026 du Global Carbon Project ; dépôt archivé, "
        "dernière mise à jour le 10 novembre 2026",
        "producteur": "Our World in Data",
        "licence": "CC BY 4.0, source et auteurs à citer : https://creativecommons.org/licenses/by/4.0/",
        "url": EMISSIONS,
    }
    return DOSSIER.figer_table("emissions", ("REF_AREA", "TIME_PERIOD", "OBS_VALUE"), sorted(lignes), fiche)


BUDGET_UNION = "https://raw.githubusercontent.com/datasets/eu-budget-by-country/main/data/eu-budget-by-country.csv"


def budget_union() -> dict:
    """What the Union spends in each member State a year, its recovery plan apart, and the State's income, in millions of euros.

    The Commission's own workbook is not reachable from here; this is a public copy of it, which names it as its source.
    """
    champs = ("year", "country_code", "expenditure", "ngeu_expenditure", "gni")
    lignes = [
        tuple(x[c] for c in champs)
        for x in csv.DictReader(io.StringIO(telecharger(BUDGET_UNION, "text/csv")))
        if x["year"] >= DEBUT and x["expenditure"]
    ]
    fiche = {
        "titre": "Dépenses du budget de l'Union par État membre, plan de relance à part, et revenu national brut, en millions d'euros",
        "source": "Commission européenne, « EU spending and revenue 2000-2025 », lu dans la copie publique "
        "datasets/eu-budget-by-country (Datahub), qui cite le classeur de la Commission",
        "producteur": "Commission européenne",
        "licence": "CC BY 4.0 d'après la copie lue ; la licence du classeur de la Commission n'a pas pu être ouverte d'ici",
        "url": BUDGET_UNION,
    }
    return DOSSIER.figer_table("budget_union", champs, sorted(lignes), fiche)


def _series(url: str) -> list[dict]:
    reponse = json.loads(telecharger(url))["series"]
    if reponse["num_found"] > len(reponse["docs"]):
        raise RuntimeError(f"{url}: {reponse['num_found']} series, only {len(reponse['docs'])} returned")
    return reponse["docs"]


def creances(codes: list[str]) -> dict:
    """Debt securities issued by one country's general government and held by another's residents, in US dollars.

    A holder that does not tell the IMF who issued what it holds has no line: nothing is put in its place.
    """
    filtre = {"FREQ": ["A"], "INDICATOR": ["I_A_D_T_T_BP6_USD"], "REF_SECTOR": ["T"], "COUNTERPART_SECTOR": ["GG"]}
    url = f"{DBNOMICS}/CPIS?observations=1&limit=1000&dimensions=" + quote(
        json.dumps(filtre | {"REF_AREA": codes, "COUNTERPART_AREA": codes}, separators=(",", ":"))
    )
    lignes = []
    for serie in _series(url):
        detenteur, emetteur = serie["dimensions"]["REF_AREA"], serie["dimensions"]["COUNTERPART_AREA"]
        for annee, valeur in zip(serie["period"], serie["value"], strict=True):
            if valeur != "NA" and annee >= DEBUT and detenteur != emetteur:
                lignes.append((detenteur, emetteur, annee, repr(float(valeur))))
    fiche = {
        "titre": "Titres de dette des administrations publiques d'un pays détenus par les résidents d'un autre, en dollars",
        "source": "FMI, Enquête coordonnée sur les investissements de portefeuille (CPIS), lue sur DBnomics",
        "producteur": "FMI",
        "licence": LICENCES["FMI"],
        "url": url,
    }
    return DOSSIER.figer_table("creances", ("HOLDER", "ISSUER", "TIME_PERIOD", "OBS_VALUE"), sorted(lignes), fiche)


def changes() -> dict:
    """Units of each currency for one US dollar at the end of the year."""
    zones = monnaies()["zone_fmi"]
    lignes = []
    for monnaie, zone in zones.items():
        (serie,) = _series(f"{DBNOMICS}/IFS/A.{zone}.ENDE_XDC_USD_RATE?observations=1")
        lignes += [
            (monnaie, annee, repr(float(valeur)))
            for annee, valeur in zip(serie["period"], serie["value"], strict=True)
            if valeur != "NA" and annee >= DEBUT
        ]
    fiche = {
        "titre": "Taux de change de fin d'année, en unités de monnaie nationale pour un dollar",
        "source": "FMI, Statistiques financières internationales (IFS), lues sur DBnomics",
        "producteur": "FMI",
        "licence": LICENCES["FMI"],
        "url": f"{DBNOMICS}/IFS/A.{'+'.join(zones.values())}.ENDE_XDC_USD_RATE?observations=1",
    }
    return DOSSIER.figer_table("changes", ("CURRENCY", "TIME_PERIOD", "OBS_VALUE"), sorted(lignes), fiche)


if __name__ == "__main__":
    isos = sorted(x["iso"] for x in registre().values())
    zones = sorted(x["iso"] for x in unions().values())  # a union has a GDP, and no trade table of its own
    tables = {
        "commerce": lambda: commerce(isos),
        "commerce_zones": lambda: commerce_zones(isos, sorted(x["iso_commerce"] for x in unions().values())),
        "echanges": lambda: echanges(isos + zones),
        "creances": lambda: creances(sorted(x["iso2"] for x in registre().values())),
        "changes": changes,
        "emissions": lambda: emissions(isos),
        "budget_union": budget_union,
    }
    # Naming tables freezes those only and leaves the others as they are.
    choisies = sys.argv[1:] or list(tables)
    DOSSIER.ecrire_manifeste((DOSSIER.manifeste() if sys.argv[1:] else {}) | {nom: tables[nom]() for nom in choisies})
    print(f"{', '.join(choisies)} : {len(isos)} pays figés dans {DOSSIER.racine / 'extraits'}")
