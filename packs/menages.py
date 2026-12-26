"""Who earns, pays and receives what, by fifth of the population and by kind of household: the OECD's distributional accounts.

Everything here is published. No survey file, no individual record. Frozen in `packs/<code>/menages/`:
`python -m packs.menages` for every country, or `python -m packs.menages fr` for one.
"""

import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from packs.commun import Dossier
from packs.ocde import table

ICI = Path(__file__).parent
# France is the only country read here whose accounts give households by fifth and by kind together.
PAYS = {"fr": "FRA"}
DEBUT = "2021"
QUINTILES = {
    "QG1": "Les 20 % les plus modestes",
    "QG2": "Deuxième cinquième",
    "QG3": "Troisième cinquième",
    "QG4": "Quatrième cinquième",
    "QG5": "Les 20 % les plus aisés",
}
TYPES = {
    "S_Y_LT65": "Personne seule de moins de 65 ans",
    "S_Y_GE65": "Personne seule de 65 ans ou plus",
    "S_C1": "Parent seul avec enfants",
    "C_Y_LT65_C0": "Couple de moins de 65 ans sans enfant",
    "C_Y_GE65_C0": "Couple de 65 ans ou plus sans enfant",
    "C_C_LT3": "Couple avec un ou deux enfants",
    "C_C_LE3": "Couple avec trois enfants ou plus",
    "_O": "Autres ménages",
}
# National accounts items, in millions. `D4` is net of the interest households pay.
POSTES = {
    "D1": ("C", "Salaires, cotisations des employeurs comprises"),
    "B2A3G": ("B", "Activité indépendante et loyers, réels ou imputés"),
    "D4": ("N", "Intérêts et dividendes"),
    "D5": ("D", "Impôts sur le revenu et le patrimoine"),
    "D61": ("D", "Cotisations"),
    "D62": ("C", "Prestations en argent, retraites comprises"),
    "D7": ("B", "Autres transferts"),
    "B6G": ("B", "Revenu disponible"),
}
SERVICES = {"GF07": "santé", "GF09": "enseignement", "_TXGF07_09": "autres services individuels"}
BIENS = tuple(f"CP{i:02}" for i in range(1, 13))

_INC = "OECD.SDD.NAD,DSD_EGDNA_INC_{0}@DF_INC_{0},1.0"
_POSTES = "A.{pays}.." + "+".join([*POSTES, "D63"]) + "...XDC+XDC_CU" + "." * 7
TABLES = {
    "revenus_quintile": ("Revenus et prélèvements des ménages par cinquième de niveau de vie", _INC.format("INC"), _POSTES),
    "revenus_type": ("Revenus et prélèvements des ménages par type de ménage", _INC.format("HHT"), _POSTES),
    "consommation_quintile": (
        "Consommation des ménages par cinquième de niveau de vie",
        "OECD.SDD.NAD,DSD_EGDNA_CONS_INC@DF_CONS_INC,1.0",
        "A.{pays}.P31DC...XDC" + "." * 10,
    ),
    "effectifs": (
        "Nombre de ménages, par cinquième et par type",
        "OECD.SDD.NAD,DSD_EGDNA_SOCDEM@DF_SOCIODEMOGRAPHIC_HHTYPE,1.0",
        "A.{pays}.....HH" + "." * 8,
    ),
}


@dataclass(frozen=True)
class Marges:
    """Totals as published, in millions, and household counts."""

    pays: str
    annee: int
    menages: dict[tuple[str, str], float]  # by (fifth, kind)
    unites: dict[str, float]  # consumption units by fifth
    quintile: dict[str, dict[str, float]]  # item -> fifth -> amount
    type: dict[str, dict[str, float]]
    consommation: dict[str, dict[str, float]]  # product group -> fifth -> amount


@cache
def charger(code: str) -> Marges:
    if code not in PAYS:
        raise ValueError(f"{code}: no households yet, only for {', '.join(PAYS)}")
    d = Dossier(ICI / code / "menages")
    lus = {}
    for nom in TABLES:
        lus[nom] = [x | dict(m.split("=", 1) for m in x["cle"].split(";")) for x in d.lire(nom) if x["valeur"] is not None]
    annee = max(x["annee"] for x in lus["effectifs"])

    def serie(nom: str, champ: str, connus, unite: str = "XDC", **filtre) -> dict[str, float]:
        sortie = {
            x.get(champ, "_T"): x["valeur"]
            for x in lus[nom]
            if x["annee"] == annee and x["UNIT_MEASURE"] == unite and all(x.get(k, "_T") == v for k, v in filtre.items())
        }
        if absents := set(connus) - set(sortie):
            raise ValueError(f"{nom}, {annee}: missing {', '.join(sorted(absents))} for {filtre}")
        return {k: sortie[k] for k in connus}

    par_quintile, par_type = {}, {}
    postes = {p: {"TRANSACTION": p, "ACCOUNTING_ENTRY": sens} for p, (sens, _) in POSTES.items()}
    postes |= {s: {"TRANSACTION": "D63", "EXPENDITURE": s} for s in SERVICES}
    for p, filtre in postes.items():
        par_quintile[p] = serie("revenus_quintile", "INCOME_GROUP", QUINTILES, **filtre)
        par_type[p] = serie("revenus_type", "HOUSEHOLD_TYPE", TYPES, **filtre)
    # Consumption units are read from amounts given both in total and per unit. By kind of household the published "per unit"
    # amounts are divided by the whole country's units, so they say nothing of each kind: modules/menages estimates those.
    par_unite = serie("revenus_quintile", "INCOME_GROUP", QUINTILES, "XDC_CU", **postes["B6G"])
    unites = {q: 1e6 * par_quintile["B6G"][q] / par_unite[q] for q in QUINTILES}
    menages = {(q, t): v for t in TYPES for q, v in serie("effectifs", "INCOME_GROUP", QUINTILES, "HH", HOUSEHOLD_TYPE=t).items()}
    consommation = {
        b: serie("consommation_quintile", "INCOME_GROUP", QUINTILES, TRANSACTION="P31DC", EXPENDITURE=b) for b in BIENS
    }
    return Marges(code, annee, menages, unites, par_quintile, par_type, consommation)


def rafraichir(code: str) -> None:
    dossier = Dossier(ICI / code / "menages")
    dossier.racine.mkdir(exist_ok=True)
    fiches = {nom: dossier.figer(nom, *table(nom, PAYS[code], DEBUT, TABLES)) for nom in TABLES}
    dossier.ecrire_manifeste(fiches)
    print(f"{code}: " + ", ".join(f"{nom} {f['observations']}" for nom, f in fiches.items()))


if __name__ == "__main__":
    for c in sys.argv[1:] or PAYS:
        rafraichir(c)
