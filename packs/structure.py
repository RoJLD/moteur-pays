"""What each country spends on, taxes, how old it is and how it fares: the same OECD tables for every country.

Kept apart from the packs' debt data, in `packs/<code>/structure/`, so that either can be refreshed alone:
`python -m packs.structure` for every country, or `python -m packs.structure fr` for one.
Functions keep the OECD's COFOG codes (GF01, GF0101...) and taxes its own (T_1000, T_1100...).
"""

import sys
from functools import cache, cached_property
from pathlib import Path

from packs.commun import Dossier
from packs.ocde import table

ICI = Path(__file__).parent
PAYS = {"fr": "FRA", "us": "USA", "kr": "KOR", "jp": "JPN"}
DEBUT = "2009"
FONCTIONS = tuple(f"GF{i:02}" for i in range(1, 11))
IMPOTS = ("T_1000", "T_2000", "T_3000", "T_4000", "T_5000", "T_6000")
# Spending by kind: wages, purchases, cash benefits, benefits in kind bought on the market, investment.
NATURES = ("D1", "P2", "D62", "D632", "P51G")

_GF = "+".join(FONCTIONS) + "+_T"
TABLES = {
    "fonctions": (
        "Dépenses des administrations publiques par fonction, annuel",
        "OECD.SDD.NAD,DSD_NASEC10@DF_TABLE11,1.1",
        "A.{pays}.S13..D.OTE...XDC....",
    ),
    "natures": (
        "Dépenses des administrations publiques par fonction et par nature, annuel",
        "OECD.SDD.NAD,DSD_NASEC10@DF_TABLE11,1.1",
        "A.{pays}.S13..D." + "+".join(NATURES) + ".." + _GF + ".XDC....",
    ),
    "impots": (
        "Impôts et cotisations sociales par catégorie, toutes administrations, annuel",
        "OECD.CTP.TPS,DSD_REV_COMP_OECD@DF_RSOECD,2.0",
        "{pays}.TAX_REV.S13.._T.XDC.A",
    ),
    "population": (
        "Population par groupe d'âge, observée, annuel",
        "OECD.ELS.SAE,DSD_POPULATION@DF_POP_HIST,1.0",
        "{pays}.POP.PS._T..",
    ),
    "population_projetee": (
        "Population par groupe d'âge, projetée, annuel",
        "OECD.ELS.SAE,DSD_POPULATION@DF_POP_PROJ,1.0",
        "{pays}.POP.PS._T..",
    ),
    "emploi": (
        "Taux de chômage et taux d'emploi, annuel",
        "OECD.SDD.TPS,DSD_LFS@DF_IALFS_INDIC,1.0",
        "{pays}.UNE_LF+EMP_WAP...N._T.Y_GE15+Y15T64+Y55T64..A",
    ),
    "productivite": (
        "PIB par heure travaillée, à prix et parités de pouvoir d'achat constants, annuel",
        "OECD.SDD.TPS,DSD_PDB@DF_PDB,2.0",
        "{pays}.A.GDPHRS._T.USD_PPP_H.LR.N..",
    ),
    "exterieur": (
        "Solde des transactions courantes, % du PIB, annuel",
        "OECD.SDD.TPS,DSD_BOP@DF_BOP,1.1",
        "{pays}.WXD.CA.B..A.PT_B1GQ.",
    ),
    "industrie": (
        "Valeur ajoutée de l'industrie manufacturière et de toute l'économie, annuel",
        "OECD.SDD.NAD,DSD_NAMAIN10@DF_TABLE6,2.0",
        "A.{pays}...B1G..C+_T..XDC.V.N.",
    ),
    "inegalites": (
        "Indice de Gini et taux de pauvreté à 50 % du revenu médian, annuel",
        "OECD.WISE.INE,DSD_WISE_IDD@DF_IDD,1.0",
        "{pays}.A.INC_DISP_GINI+PR_INC_DISP..0_TO_1+PT_POP._T.METH2012.D_CUR.",
    ),
    "emissions": (
        "Émissions de gaz à effet de serre du territoire, hors forêts, par habitant, annuel",
        "OECD.ENV.EPI,DSD_AIR_GHG@DF_AIR_GHG,1.0",
        "{pays}.A.GHG._T.KG_CO2E_PS",
    ),
}

# What to look at beside the debt: name, unit, whether more is better (None when it depends).
INDICATEURS = {
    "chomage": ("Taux de chômage", "% des actifs", False),
    "emploi": ("Taux d'emploi des 15 à 64 ans", "% de cet âge", True),
    "emploi_seniors": ("Taux d'emploi des 55 à 64 ans", "% de cet âge", True),
    "productivite": ("PIB par heure travaillée", "dollars de 2020, à pouvoir d'achat égal", True),
    "exterieur": ("Solde des transactions courantes", "% du PIB", None),
    "industrie": ("Industrie manufacturière", "% de la valeur ajoutée", None),
    "gini": ("Inégalités de revenu disponible (Gini)", "de 0, égalité, à 100", False),
    "pauvrete": ("Pauvreté, sous la moitié du revenu médian", "% de la population", False),
    "emissions": ("Gaz à effet de serre du territoire", "tonnes par habitant", False),
}


class Structure:
    def __init__(self, code: str):
        self.dossier = Dossier(ICI / code / "structure")
        self.manifeste = self.dossier.manifeste

    @cached_property
    def _lus(self) -> dict[str, list[dict]]:
        return {}

    def _lire(self, nom: str) -> list[dict]:
        if nom not in self._lus:
            lignes = self.dossier.lire(nom)
            for x in lignes:
                x.update(m.split("=", 1) for m in x["cle"].split(";"))
            self._lus[nom] = lignes
        return self._lus[nom]

    def _par(self, nom: str, champ: str, echelle: float = 1.0, **filtre: str) -> dict[int, dict[str, float]]:
        """{year: {code: value}}; two different values for one code mean that the filter is too loose."""
        sortie: dict[int, dict[str, float]] = {}
        for x in self._lire(nom):
            if x["valeur"] is None or any(x.get(c) != v for c, v in filtre.items()):
                continue
            annee, code = sortie.setdefault(x["annee"], {}), x.get(champ, "_T")
            if annee.setdefault(code, x["valeur"] * echelle) != x["valeur"] * echelle:
                raise ValueError(f"{nom}: several values for {code} in {x['annee']}")
        return dict(sorted(sortie.items()))

    def depenses(self) -> dict[int, dict[str, float]]:
        """Public spending by function, in millions; `_T` is the total."""
        return self._par("fonctions", "EXPENDITURE")

    def natures(self) -> dict[int, dict[str, dict[str, float]]]:
        """{year: {function: {kind: millions}}}, for the two-digit functions and their total."""
        sortie: dict[int, dict[str, dict[str, float]]] = {}
        for nature in NATURES:
            for annee, fonctions in self._par("natures", "EXPENDITURE", TRANSACTION=nature).items():
                for f, v in fonctions.items():
                    sortie.setdefault(annee, {}).setdefault(f, {})[nature] = v
        return sortie

    def impots(self) -> dict[int, dict[str, float]]:
        """Taxes and social contributions by the OECD's categories, in millions (published in billions).

        A year whose total is not out yet is left aside: Japan publishes its social contributions first.
        """
        return {a: x for a, x in self._par("impots", "STANDARD_REVENUE", 1e3).items() if "_T" in x}

    def population(self) -> dict[int, dict[str, float]]:
        """People by age group; a year already observed wins over its projection."""
        return self._par("population_projetee", "AGE") | self._par("population", "AGE")

    def dependance(self) -> dict[int, float]:
        """People of 65 or more per person of 20 to 64."""
        return {a: p["Y_GE65"] / p["Y20T64"] for a, p in sorted(self.population().items())}

    def tableau_de_bord(self) -> dict[str, dict[int, float]]:
        def serie(nom: str, echelle: float = 1.0, **filtre: str) -> dict[int, float]:
            return {a: v["_T"] for a, v in self._par(nom, "_", echelle, **filtre).items()}

        va = self._par("industrie", "ACTIVITY")
        return {
            "chomage": serie("emploi", MEASURE="UNE_LF", AGE="Y_GE15"),
            "emploi": serie("emploi", MEASURE="EMP_WAP", AGE="Y15T64"),
            "emploi_seniors": serie("emploi", MEASURE="EMP_WAP", AGE="Y55T64"),
            "productivite": serie("productivite"),
            "exterieur": serie("exterieur"),
            "industrie": {a: 100 * v["C"] / v["_T"] for a, v in va.items() if "C" in v},
            "gini": serie("inegalites", 100, MEASURE="INC_DISP_GINI"),
            "pauvrete": serie("inegalites", MEASURE="PR_INC_DISP", POVERTY_LINE="PL_50"),
            "emissions": serie("emissions"),
        }


@cache
def structure(code: str) -> Structure:
    return Structure(code)


def rafraichir(code: str) -> None:
    dossier = Dossier(ICI / code / "structure")
    dossier.racine.mkdir(exist_ok=True)
    fiches = {nom: dossier.figer(nom, *table(nom, PAYS[code], DEBUT, TABLES)) for nom in TABLES}
    dossier.ecrire_manifeste(fiches)
    print(f"{code}: " + ", ".join(f"{nom} {f['observations']}" for nom, f in fiches.items()))


if __name__ == "__main__":
    for c in sys.argv[1:] or PAYS:
        rafraichir(c)
