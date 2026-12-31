"""Where in France the money and the jobs of a reform go: the 96 departments of metropolitan France.

A department is described by what its households receive, pay and burn, and by the branches that employ people there. A national
amount is then shared out by what each department has of it. Nobody moves, and a national rule applies everywhere the same way:
what differs between places is who lives and works there.
"""

from bisect import bisect_right
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from pathlib import Path

from packs.commun import Dossier
from packs.ocde_branches import MENAGES, annee_des_emissions, emissions
from socle.branches import BRANCHES

DOSSIER = Dossier(Path(__file__).parents[2] / "packs" / "fr" / "territoires")
DECILES = ("D1_SL", "D2_SL", "D3_SL", "D4_SL", "MED_SL", "D6_SL", "D7_SL", "D8_SL", "D9_SL")
# Share of disposable income -> item.
POSTES = {
    "S_EI_DI_SAL": "salaires",
    "S_EI_DI_N_SAL": "independants",
    "S_EI_DI_UNE": "chomage",
    "S_RET_PEN_DI": "pensions",
    "S_INC_ASS_DI": "patrimoine",
    "S_SOC_BEN_DI": "solidarite",
    "S_DIR_TAX_DI": "impots",
}
# What the poorest tenth lives on compared with its own ceiling: it only sets how fast the bottom of the curve starts.
BAS = 0.75


@dataclass(frozen=True)
class Departement:
    code: str
    nom: str
    region: str
    personnes: float
    menages: float
    niveau: float  # average living standard, euros a year per consumption unit
    postes: dict[str, float]  # share of disposable income, 0.24 for 24 %; taxes counted positive
    cinquiemes: tuple[float, ...]  # share of its inhabitants in each fifth of the country
    tonnes: float  # what its households burn themselves, tonnes of CO2 equivalent
    emplois: dict[str, float]  # employees at their place of work, by branch

    @property
    def revenu(self) -> float:
        """Disposable income, up to one factor common to the whole country: families differ little in size between places."""
        return self.personnes * self.niveau


def _niveaux(ligne: dict[str, str]) -> list[float]:
    """Average of each tenth of the department. The top one follows from the published ratio of the richest to the poorest fifth."""
    d = [float(ligne[x]) for x in DECILES]
    dixiemes = [BAS * d[0], *((a + b) / 2 for a, b in pairwise(d))]
    haut = float(ligne["S80S20_SL"]) * (dixiemes[0] + dixiemes[1]) - dixiemes[-1]
    return [*dixiemes, max(haut, d[-1])]


def _sous(seuil: float, deciles: list[float]) -> float:
    """Share of the department's inhabitants who live on less than this."""
    points = [0.0, *deciles, 2.5 * deciles[-1]]
    if seuil >= points[-1]:
        return 1.0
    i = bisect_right(points, seuil) - 1
    return (i + (seuil - points[i]) / (points[i + 1] - points[i])) / 10


def _seuils(deciles: list[list[float]], personnes: list[float]) -> list[float]:
    """The four living standards that cut the country in fifths."""
    total, seuils = sum(personnes), []
    for part in (0.2, 0.4, 0.6, 0.8):
        bas, haut = 0.0, 200_000.0
        for _ in range(50):
            milieu = (bas + haut) / 2
            sous = sum(n * _sous(milieu, d) for n, d in zip(personnes, deciles, strict=True)) / total
            bas, haut = (milieu, haut) if sous < part else (bas, milieu)
        seuils.append((bas + haut) / 2)
    return seuils


@cache
def _emplois() -> dict[int, dict[str, dict[str, float]]]:
    sortie: dict[int, dict[str, dict[str, float]]] = {}
    for x in DOSSIER.lire_table("emplois"):
        sortie.setdefault(int(x["ANNEE"]), {})[x["DEP"]] = {b: float(x[b]) for b in BRANCHES}
    return sortie


def annees_emplois() -> list[int]:
    return sorted(_emplois())


def emplois(annee: int) -> dict[str, dict[str, float]]:
    """{department: {branch: employees}} at the end of the year."""
    if annee not in _emplois():
        raise ValueError(f"jobs by department are frozen for {', '.join(map(str, annees_emplois()))}, not {annee}")
    return _emplois()[annee]


def _tonnes(logements: dict[str, dict[str, float]]) -> dict[str, float]:
    """The national accounts give the total for the year; the published averages, how it splits; the census, where cars and boilers are."""
    e = DOSSIER.toml("territoires.toml")["energie"]
    total = emissions("fr", annee_des_emissions("fr"))["GHG"][MENAGES]
    unites = {
        "voiture": {d: x["P22_RP_VOIT1"] + e["voitures"]["valeur"] * x["P22_RP_VOIT2P"] for d, x in logements.items()},
        "gaz": {d: x["P22_RP_CGAZV"] + x["P22_RP_CGAZB"] for d, x in logements.items()},
        "fioul": {d: x["P22_RP_CFIOUL"] for d, x in logements.items()},
    }
    moyenne = sum(e[k] for k in unites)
    return {d: sum(total * e[k] / moyenne * u[d] / sum(u.values()) for k, u in unites.items()) for d in logements}


@cache
def lire_departements() -> tuple[Departement, ...]:
    revenus = DOSSIER.lire_table("revenus")
    logements = {x["DEP"]: {k: float(v) for k, v in x.items() if k != "DEP"} for x in DOSSIER.lire_table("logements")}
    travail, brule = emplois(annees_emplois()[-1]), _tonnes(logements)
    deciles = [[float(x[k]) for k in DECILES] for x in revenus]
    seuils = _seuils(deciles, [logements[x["DEP"]]["P22_PMEN"] for x in revenus])
    sortie = []
    for x, d in zip(revenus, deciles, strict=True):
        code = x["DEP"]
        parts = [0.0, *(_sous(s, d) for s in seuils), 1.0]
        sortie.append(
            Departement(
                code=code,
                nom=x["NOM"],
                region=x["REG"],
                personnes=logements[code]["P22_PMEN"],
                menages=logements[code]["P22_RP"],
                niveau=sum(_niveaux(x)) / 10,
                postes={nom: abs(float(x[k])) / 100 for k, nom in POSTES.items()},
                cinquiemes=tuple(b - a for a, b in pairwise(parts)),
                tonnes=brule[code],
                emplois=travail[code],
            )
        )
    return tuple(sortie)


def masse(*postes: str) -> list[float]:
    """What households of each department receive or pay under these items, up to one factor common to all."""
    return [d.revenu * sum(d.postes[p] for p in postes) for d in lire_departements()]


def par_cinquiemes(par_personne: list[float]) -> list[float]:
    """Weight of each department when an inhabitant of each fifth of the country counts for so much."""
    return [d.personnes * sum(p * x for p, x in zip(d.cinquiemes, par_personne, strict=True)) for d in lire_departements()]


def partager(montant: float, poids: list[float]) -> list[float]:
    total = sum(poids)
    return [montant * p / total for p in poids]


RECESSION = (2007, 2009)
PUBLIQUES = (
    "AZ",
    "OZ",
    "PZ",
    "QA",
    "QB",
)  # farms, and branches where public employers weigh most: activity does not set their jobs


@cache
def profil(hausse: bool) -> dict[str, float]:
    """How much each branch's jobs move when activity as a whole moves its own way.

    Down: the branches that lost jobs between 2007 and 2009, each by what it lost. Up: every market branch alike. Of the shapes
    tried, each is the one that told departments apart best over the past periods of that kind: see `sens_de_l_activite`.
    """
    if hausse:
        return {b: float(b not in PUBLIQUES) for b in BRANCHES}
    avant, apres = ({b: sum(e[b] for e in emplois(a).values()) for b in BRANCHES} for a in RECESSION)
    return {b: max(0.0, 1 - apres[b] / n) if (n := avant[b]) else 0.0 for b in BRANCHES}


def emplois_de_l_activite(variation: float, annee: int) -> dict[str, float]:
    """{department: share of its jobs won or lost} when the country's jobs change by `variation`, as a share."""
    lieux = variation_emplois(profil(variation > 0), annee)
    n = {d: sum(e.values()) for d, e in emplois(annee).items()}
    moyenne = sum(x * n[d] for d, x in lieux.items()) / sum(n.values())
    return {d: variation * x / moyenne for d, x in lieux.items()}


def variation_emplois(par_branche: dict[str, float], annee: int) -> dict[str, float]:
    """{department: share of its jobs won or lost} when each branch changes by the same share everywhere."""
    return {d: sum(n * par_branche.get(b, 0.0) for b, n in e.items()) / sum(e.values()) for d, e in emplois(annee).items()}
