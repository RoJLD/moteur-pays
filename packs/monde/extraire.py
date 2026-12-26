"""Freeze what no country owns: who sells how much to whom, and each country's trade beside its GDP.

python -m packs.monde.extraire

The trade table is the OECD's, already balanced: what one country reports as sold is what the other reports as bought.
"""

import csv
import io

from packs.monde.donnees import DOSSIER, MONDE, registre, unions
from packs.ocde import API, LICENCES, telecharger

DEBUT = "2015"
# The 2026 edition is served from this address; the usual one answers with an error.
API_COMMERCE = "https://sdmx.oecd.org/sti-public/rest/data"
CSV = "application/vnd.sdmx.data+csv; charset=utf-8"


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


if __name__ == "__main__":
    isos = sorted(x["iso"] for x in registre().values())
    zones = sorted(x["iso"] for x in unions().values())  # a union has a GDP, and no trade table of its own
    DOSSIER.ecrire_manifeste({"commerce": commerce(isos), "echanges": echanges(isos + zones)})
    print(f"{len(isos)} pays figés dans {DOSSIER.racine / 'extraits'}")
