"""Refresh the frozen series that treaties are held against: `python -m modules.traites.extraire`."""

import csv
import io
import json

from modules.traites.lecture import DOSSIER, OCDE
from packs.ocde import API, LICENCES, telecharger

ZONES = {**OCDE, "ue": "EU27_2020"}
AIDE = {"2": "1140", "11002": "1160"}  # measure -> kind of flow: net payments until 2017, grant equivalent since 2018
SOLDE = "GGCB_G01_PGDP_PT"


def _ocde(flux: str, cle: str, debut: int) -> tuple[list[dict[str, str]], str]:
    url = f"{API}/{flux}/{cle}?startPeriod={debut}&dimensionAtObservation=AllDimensions"
    return list(csv.DictReader(io.StringIO(telecharger(url, "application/vnd.sdmx.data+csv; charset=utf-8")))), url


def _fiche(titre: str, source: str, producteur: str, url: str) -> dict:
    return {"titre": titre, "source": source, "producteur": producteur, "licence": LICENCES[producteur], "url": url}


def emissions():
    lignes, url = _ocde("OECD.ENV.EPI,DSD_AIR_GHG@DF_AIR_GHG,1.0", "+".join(ZONES.values()) + ".A.GHG._T+T_LULU.T_CO2E", 1990)
    observations = [(f"REF_AREA={x['REF_AREA']};MEASURE={x['MEASURE']}", x["TIME_PERIOD"], x["OBS_VALUE"]) for x in lignes]
    titre = (
        "Émissions de gaz à effet de serre du territoire, sans (_T) et avec (T_LULU) les forêts et les sols, milliers de tonnes"
    )
    return observations, _fiche(titre, "OCDE, jeu DF_AIR_GHG", "OCDE", url)


def aide():
    lignes, url = _ocde("OECD.DCD.FSD,DSD_DAC1@DF_DAC1,1.8", "+".join(OCDE.values()) + "......", 2005)
    observations = [
        (f"REF_AREA={x['DONOR']};MEASURE={x['MEASURE']}", x["TIME_PERIOD"], x["OBS_VALUE"])
        for x in lignes
        if x["UNIT_MEASURE"] == "PT_B5G" and x["SECTOR"] == "_Z" and AIDE.get(x["MEASURE"]) == x["FLOW_TYPE"]
    ]
    titre = "Aide publique au développement, % du revenu national brut : versements nets (2), puis équivalent-don (11002)"
    return observations, _fiche(titre, "OCDE, jeu DF_DAC1", "OCDE", url)


def solde_corrige():
    url = f"https://www.imf.org/external/datamapper/api/v1/{SOLDE}"
    valeurs = json.loads(telecharger(url))["values"][SOLDE]
    observations = [
        (f"REF_AREA={pays}", annee, str(v)) for pays in OCDE.values() for annee, v in valeurs[pays].items() if annee >= "2009"
    ]
    titre = "Solde public corrigé de la conjoncture, % du PIB potentiel, Moniteur des finances publiques d'octobre 2026"
    return observations, _fiche(titre, "FMI, DataMapper", "FMI", url)


def main() -> None:
    fiches = {f.__name__: DOSSIER.figer(f.__name__, *f()) for f in (emissions, aide, solde_corrige)}
    DOSSIER.ecrire_manifeste(fiches)
    for nom, fiche in fiches.items():
        print(f"{nom}: {fiche['observations']} observations")


if __name__ == "__main__":
    main()
