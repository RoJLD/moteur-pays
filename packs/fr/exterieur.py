"""What France receives from the rest of the world and pays to it: `python -m packs.fr.exterieur [table ...]`.

The balance of payments is Banque de France's, read at the ECB. The OECD gives goods by product and by partner, services by
partner and direct investment by country; the IMF gives who abroad holds French securities. Nothing is computed here.
"""

import csv
import io
import json
import sys
from pathlib import Path
from urllib.parse import quote

from packs.bce import API as API_BCE
from packs.bce import LICENCE as LICENCE_BCE
from packs.commun import Dossier
from packs.monde.extraire import DBNOMICS, _series
from packs.ocde import API as API_OCDE
from packs.ocde import LICENCES, telecharger

DOSSIER = Dossier(Path(__file__).parent / "exterieur")
DEBUT = "2015"
CSV_OCDE = "application/vnd.sdmx.data+csv; charset=utf-8"
MONDE = "W"

# Keys of the ECB's BPS table after « Q.N.FR.W1 »: resident sector, partner sector, flow or stock, side, item, category,
# instrument, maturity, unit, currency, valuation, method, entities.
SERVICES = "SA+SB+SC+SD+SE+SF+SG+SH+SI+SJ+SK+SL+SN"
COURANT = f"CA+G+G1+G2+S+{SERVICES}+IN1+D1+D4O+IN2+KA"
FLUX = (
    f"S1.S1.T.C+D.{COURANT}._Z._Z._Z.EUR._T._X.N.ALL",
    "S13.S1.T.C+D.IN2+D62+D74+D75._Z._Z._Z.EUR._T._X.N.ALL",
    "S1W.S1.T.C+D.D752W._Z._Z._Z.EUR._T._X.N.ALL",
    "S1.S1.T.C+D.D4P.D+P+O.F._Z.EUR._T._X.N.ALL",
    "S121.S1.T.C.D4P.R.F._Z.EUR.X1._X.N.ALL",
    "S13.S1.T.C+D.D4P._T.F._Z.EUR._T._X.N.ALL",
    "S1.S1.T.A+L.FA.D+O.F._Z.EUR._T._X.N.ALL",
    "S1.S1.T.A+L.FA.P.F5+F._Z.EUR._T.M.N.ALL",
    "S1.S1.T.N.FA.F.F7.T.EUR._T.T.N.ALL",
    "S121.S1.T.A.FA.R.F._Z.EUR.X1._X.N.ALL",
    "S13.S1.T.L.FA.P.F3.L+S.EUR._T.M.N.ALL",
    "S1.S1.T.N.EO._Z._Z._Z.EUR._T._X.N.ALL",
)
STOCKS = (
    "S1.S1.LE.A+L.FA.D+P+O.F._Z.EUR._T..N.ALL",
    "S1.S1.LE.N.FA._T.F._Z.EUR._T._X.N.ALL",
    "S1.S1.LE.N.FA.F.F7.T.EUR._T.T.N.ALL",
    "S121.S1.LE.A.FA.R.F._Z.EUR.X1..N.ALL",
)


def _lignes(url: str, accepte: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(telecharger(url, accepte))))


def _bce(titre: str, cles: tuple[str, ...], garder=lambda periode: True) -> tuple[list[tuple[str, str, str]], dict]:
    observations, urls = [], []
    for cle in cles:
        url = f"{API_BCE}/BPS/Q.N.FR.W1.{cle}?startPeriod={DEBUT}&detail=dataonly&format=csvdata"
        lues = [(x["KEY"], x["TIME_PERIOD"], x["OBS_VALUE"]) for x in _lignes(url, "*/*")]
        if not lues:
            raise RuntimeError(f"balance: no answer for {cle}")
        observations += [x for x in lues if garder(x[1])]
        urls.append(url)
    fiche = {
        "titre": titre,
        "source": "BCE, ECB Data Portal, jeu BPS",
        "producteur": "Banque de France",
        "licence": LICENCE_BCE,
        "url": " ".join(urls),
    }
    return observations, fiche


def balance() -> dict:
    return DOSSIER.figer("balance", *_bce("Balance des paiements de la France, trimestrielle, en millions d'euros", FLUX))


def position() -> dict:
    lu = _bce("Avoirs et dettes de la France envers l'étranger, fin d'année, en M€", STOCKS, lambda p: p.endswith("-Q4"))
    return DOSSIER.figer("position", *lu)


def _ocde(nom: str, titre: str, source: str, cles: list[str], champs: tuple[str, ...], unites: set[tuple[str, str]], garder=None):
    lignes, urls = [], []
    for cle in cles:
        url = f"{API_OCDE}/{cle}?startPeriod={DEBUT}&dimensionAtObservation=AllDimensions"
        lignes += [x for x in _lignes(url, CSV_OCDE) if x["OBS_VALUE"] and (garder is None or garder(x))]
        urls.append(url)
    if {(x["UNIT_MEASURE"], x["UNIT_MULT"]) for x in lignes} != unites:
        raise RuntimeError(f"{nom}: the unit is not the one expected")
    fiche = {"titre": titre, "source": source, "producteur": "OCDE", "licence": LICENCES["OCDE"], "url": " ".join(urls)}
    return DOSSIER.figer_table(nom, champs, sorted(tuple(x[c] for c in champs) for x in lignes), fiche)


BIENS = "OECD.SDD.TPS,DSD_BIMTS@DF_BIMTS_CPA_2_1,1.1"
SOURCE_BIENS = "OCDE, commerce de marchandises équilibré (BIMTS), jeu DF_BIMTS_CPA_2_1"
CHAMPS_BIENS = ("REF_AREA", "COUNTERPART_AREA", "PRODUCT_CPA", "TIME_PERIOD", "OBS_VALUE")


def biens_produits() -> dict:
    """What France sells to the world, and what the world sells to France, in millions of US dollars.

    The table is balanced: a sale is counted once, on the seller's side, so imports are the world's exports to France.
    """
    cles = [f"{BIENS}/FRA.{MONDE}.X.C.._Z.A.USD_EXC.B", f"{BIENS}/{MONDE}.FRA.X.C.._Z.A.USD_EXC.B"]
    titre = "Biens vendus et achetés par la France, par produit, en millions de dollars"
    return _ocde("biens_produits", titre, SOURCE_BIENS, cles, CHAMPS_BIENS, {("USD_EXC", "6")})


def biens_partenaires() -> dict:
    cles = [f"{BIENS}/FRA..X.C._T._Z.A.USD_EXC.B", f"{BIENS}/.FRA.X.C._T._Z.A.USD_EXC.B"]
    titre = "Biens vendus et achetés par la France, par pays, en millions de dollars"
    return _ocde("biens_partenaires", titre, SOURCE_BIENS, cles, CHAMPS_BIENS, {("USD_EXC", "6")})


def services_partenaires() -> dict:
    cle = "OECD.SDD.TPS,DSD_BOP@DF_TIS,1.0/FRA..S.C+D.T.A.EUR_EXC.N"
    champs = ("COUNTERPART_AREA", "ACCOUNTING_ENTRY", "TIME_PERIOD", "OBS_VALUE")
    titre = "Services vendus (C) et achetés (D) par la France, par pays, en millions d'euros"
    return _ocde("services_partenaires", titre, "OCDE, commerce de services, jeu DF_TIS", [cle], champs, {("EUR_EXC", "6")})


def investissements() -> dict:
    """Direct investment held at the end of the year: in France by immediate and by ultimate investor, and by France abroad."""
    cle = "OECD.DAF.INV,DSD_FDI@DF_FDI_POS_CTRY,1.0/FRA.LE_FA_F.RC..NET_FDI.ALL.D.S1..._T.A.CTRY_IND"
    champs = ("MEASURE_PRINCIPLE", "LEVEL_COUNTERPART", "COUNTERPART_AREA", "TIME_PERIOD", "OBS_VALUE")
    return _ocde(
        "investissements",
        "Investissements directs détenus en France (DI) et par la France (DO), par pays, en millions d'euros",
        "OCDE, investissements directs, définition de référence 4, jeu DF_FDI_POS_CTRY",
        [cle],
        champs,
        {("RC", "6")},
        lambda x: x["CONF_STATUS"] == "F" and x["CURRENCY"] == "EUR",
    )


def creanciers() -> dict:
    """French securities held in each country that answers the IMF's survey, in US dollars at the end of the year."""
    filtre = {
        "FREQ": ["A"], "INDICATOR": ["I_A_D_T_T_BP6_USD"], "REF_SECTOR": ["T"], "COUNTERPART_SECTOR": ["GG"],
        "COUNTERPART_AREA": ["FR"],
    }  # fmt: skip
    url = f"{DBNOMICS}/CPIS?observations=1&limit=1000&dimensions=" + quote(json.dumps(filtre, separators=(",", ":")))
    lignes = [
        (serie["dimensions"]["REF_AREA"], annee, repr(float(valeur)))
        for serie in _series(url)
        for annee, valeur in zip(serie["period"], serie["value"], strict=True)
        if valeur != "NA" and annee >= DEBUT
    ]
    fiche = {
        "titre": "Titres de dette des administrations publiques françaises détenus dans chaque pays, en dollars",
        "source": "FMI, Enquête coordonnée sur les investissements de portefeuille (CPIS), lue sur DBnomics",
        "producteur": "FMI",
        "licence": LICENCES["FMI"],
        "url": url,
    }
    return DOSSIER.figer_table("creanciers", ("HOLDER", "TIME_PERIOD", "OBS_VALUE"), sorted(lignes), fiche)


def change() -> dict:
    url = f"{API_BCE}/EXR/A.USD.EUR.SP00.A?startPeriod={DEBUT}&detail=dataonly&format=csvdata"
    fiche = {
        "titre": "Dollars pour un euro, moyenne de l'année",
        "source": "BCE, ECB Data Portal, jeu EXR",
        "producteur": "BCE",
        "licence": LICENCE_BCE,
        "url": url,
    }
    return DOSSIER.figer("change", [(x["KEY"], x["TIME_PERIOD"], x["OBS_VALUE"]) for x in _lignes(url, "*/*")], fiche)


def titres_publics() -> dict:
    """Securities issued by government: all of them (W0) and those held abroad (W1), at market value, every quarter."""
    url = f"{API_BCE}/QSA/Q.N.FR.W0+W1.S13.S1.N.L.LE.F3.T._Z.XDC._T.S.V.N._T?startPeriod={DEBUT}&detail=dataonly&format=csvdata"
    fiche = {
        "titre": "Titres de dette des administrations publiques, et part détenue à l'étranger, fin de trimestre, en M€",
        "source": "BCE, ECB Data Portal, jeu QSA",
        "producteur": "Banque de France",
        "licence": LICENCE_BCE,
        "url": url,
    }
    return DOSSIER.figer("titres_publics", [(x["KEY"], x["TIME_PERIOD"], x["OBS_VALUE"]) for x in _lignes(url, "*/*")], fiche)


TABLES = {
    f.__name__: f
    for f in (
        balance,
        position,
        biens_produits,
        biens_partenaires,
        services_partenaires,
        investissements,
        creanciers,
        change,
        titres_publics,
    )
}

if __name__ == "__main__":
    choisies = sys.argv[1:] or list(TABLES)
    fiches = (DOSSIER.manifeste() if sys.argv[1:] else {}) | {nom: TABLES[nom]() for nom in choisies}
    DOSSIER.ecrire_manifeste(fiches)
    for nom in choisies:
        print(f"{nom}: {fiches[nom]['observations']} observations")
