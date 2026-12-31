"""What a reform or a carbon tax brings and takes in each department, and how the shares used here stand beside published figures."""

from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from math import sqrt
from pathlib import Path

from modules.equilibre.lecture import depuis_reforme, essayer
from modules.equilibre.modele import Choc, lire_choix
from modules.menages.effets import EN_ARGENT, Part, pib, repartir
from modules.menages.population import construire
from modules.territoires.modele import (
    DOSSIER,
    Departement,
    annees_emplois,
    emplois,
    emplois_de_l_activite,
    lire_departements,
    masse,
    par_cinquiemes,
    partager,
    variation_emplois,
)
from packs.menages import QUINTILES
from socle.branches import BRANCHES

ANNEE_BRANCHES = 2019  # starting year of modules/equilibre: jobs of the same year
# Who receives or pays a measure today, read in the incomes of each place.
SELON_REVENUS = {
    ("prestations", "actuelle"): ("pensions", "solidarite", "chomage"),
    ("prestations", "retraites"): ("pensions",),
    ("impot_menages", "actuelle"): ("impots",),
    ("prestations", "patrimoine"): ("patrimoine",),
    ("impot_menages", "patrimoine"): ("patrimoine",),
    ("impot_menages", "retraites"): ("pensions",),
}
TOLERANCE = 0.1  # of a region's share


@dataclass(frozen=True)
class Effet:
    """For one department, or several together."""

    nom: str
    personnes: float
    argent: float  # millions of euros a year won or lost by households, before anyone reacts
    revenu: float  # their disposable income, in millions
    emplois: float  # jobs won or lost once work has moved between branches
    emplois_depart: float
    locaux: float = 0.0  # millions of euros a year won or lost by local authorities in their own budgets

    @property
    def par_habitant(self) -> float:
        return 1e6 * self.argent / self.personnes

    @property
    def locaux_par_habitant(self) -> float:
        return 1e6 * self.locaux / self.personnes

    @property
    def part_du_revenu(self) -> float:
        return 100 * self.argent / self.revenu

    @property
    def part_des_emplois(self) -> float:
        return 100 * self.emplois / self.emplois_depart


@cache
def _part_metropole() -> float:
    return DOSSIER.toml("territoires.toml")["metropole"]["part"]


def poids(p: Part) -> list[float]:
    """How much of a measure each department gets or pays."""
    postes = SELON_REVENUS.get((p.mesure, p.cle)) if isinstance(p.cle, str) else None
    if postes:
        return masse(*postes)
    # Everything else follows the level of income: what a person of each national fifth gets, times those who live there.
    pop = construire("fr")
    recu, unites = dict.fromkeys(QUINTILES, 0.0), dict.fromkeys(QUINTILES, 0.0)
    for g, x in zip(pop.groupes, repartir(pop, 1.0, p.repartition), strict=True):
        recu[g.quintile] += x
        unites[g.quintile] += g.unites
    return par_cinquiemes([recu[q] / unites[q] for q in QUINTILES])


def argent(parts: list[Part]) -> list[float]:
    """Millions a year by department. Services, public works and what goes to firms reach no household's purse on day one."""
    un_point = pib(construire("fr")) / 100 * _part_metropole()
    lignes = [partager(p.montant * un_point, poids(p)) for p in parts if p.mesure in EN_ARGENT and p.montant]
    return [sum(x) for x in zip(*lignes, strict=True)] if lignes else [0.0] * len(lire_departements())


def carbone(prix: float, rendu: bool) -> list[float]:
    """What households pay on what they burn themselves, before they burn less; `rendu`: the same amount given back to each inhabitant."""
    d = lire_departements()
    paye = [-prix * x.tonnes * _part_metropole() / 1e6 for x in d]
    return [a + b for a, b in zip(paye, partager(-sum(paye), [x.personnes for x in d]), strict=True)] if rendu else paye


def _emplois(choc: Choc) -> dict[str, float]:
    if choc == Choc():
        return {}
    q = essayer("fr", lire_choix(), choc, ANNEE_BRANCHES)
    bouge = variation_emplois({b: x - 1 for b, x in zip(q.economie.branches, q.emplois, strict=True)}, ANNEE_BRANCHES)
    # The table of branches weighs jobs by their pay and counts the self-employed's branches: here, employees one by one. The small
    # total left over is spread over everyone, so that the country's jobs stay as they are.
    n = {d: sum(e.values()) for d, e in emplois(ANNEE_BRANCHES).items()}
    reste = sum(x * n[d] for d, x in bouge.items()) / sum(n.values())
    return {d: x - reste for d, x in bouge.items()}


def effets(montants: list[float], choc: Choc, emploi: float = 0.0, locaux: dict[str, float] | None = None) -> list[Effet]:
    """One per department, in the order of `lire_departements`.

    `choc` moves jobs between branches and keeps their number; `emploi`, in %, is the change of that number, from the circuit.
    `locaux`: millions by department for local authorities.
    """
    pop, d = construire("fr"), lire_departements()
    revenus = partager(pop.total(lambda g: g.revenu) * _part_metropole(), [x.revenu for x in d])
    bouge, total, locaux = _emplois(choc), emplois_de_l_activite(emploi / 100, ANNEE_BRANCHES), locaux or {}
    sortie = []
    for x, m, r in zip(d, montants, revenus, strict=True):
        n = sum(emplois(ANNEE_BRANCHES)[x.code].values())
        sortie.append(Effet(x.nom, x.personnes, m, r, n * (bouge.get(x.code, 0.0) + total[x.code]), n, locaux.get(x.code, 0.0)))
    return sortie


def grouper(tous: list[Effet], cle) -> list[Effet]:
    """Departments added up by `cle`, a function of a department that gives the group's name."""
    groupes: dict[str, list[Effet]] = {}
    for d, e in zip(lire_departements(), tous, strict=True):
        groupes.setdefault(cle(d), []).append(e)
    champs = ("personnes", "argent", "revenu", "emplois", "emplois_depart", "locaux")
    return [Effet(nom, *(sum(getattr(e, c) for e in x) for c in champs)) for nom, x in groupes.items()]


@cache
def regions() -> dict[str, str]:
    return {x["REG"]: x["NOM"] for x in DOSSIER.lire_table("comptes_regionaux")}


def region(d: Departement) -> str:
    return regions()[d.region]


def depuis_fichier(chemin: Path) -> tuple[list[Part], Choc, str]:
    from modules.dette_publique.scenarios import base
    from modules.reformes.reforme import chiffree, lire_reforme

    r = chiffree(lire_reforme(chemin))[0]
    if r.plan.pays != "fr":
        raise ValueError(f"{chemin.name}: departments are read for France only")
    choc, nom, _ = depuis_reforme(chemin)
    return r.montants(base("fr")[1].annees[-1]), choc, nom


def emploi_du_circuit(chemin: Path) -> tuple[float, int]:
    """(jobs won or lost in the country once everyone has reacted, in %, the year it is read)."""
    from modules.reformes.reforme import activite, chiffree, lire_reforme

    annees, etats = activite(chiffree(lire_reforme(chemin))[0])
    return etats[-1].emploi, annees[-1]


@dataclass(frozen=True)
class Retrouve:
    """Shares of the thirteen regions, here against the regional accounts."""

    nom: str
    ecarts: dict[str, float]  # % above or below the published share

    @property
    def tenues(self) -> int:
        return sum(abs(x) <= 100 * TOLERANCE for x in self.ecarts.values())


def comptes_regionaux() -> list[Retrouve]:
    comptes, d = DOSSIER.lire_table("comptes_regionaux"), lire_departements()
    sortie = []
    for nom, colonne, w in (
        ("Revenu disponible", "REVENU_DISPONIBLE", [x.revenu for x in d]),
        ("Prestations, pensions comprises", "PRESTATIONS", masse(*SELON_REVENUS["prestations", "actuelle"])),
        ("Impôts des ménages", "IMPOTS", masse("impots")),
    ):
        total = sum(float(x[colonne]) for x in comptes)
        ecarts = {}
        for x in comptes:
            ici = sum(p for p, y in zip(w, d, strict=True) if y.region == x["REG"]) / sum(w)
            ecarts[x["NOM"]] = 100 * (ici / (float(x[colonne]) / total) - 1)
        sortie.append(Retrouve(nom, ecarts))
    return sortie


@dataclass(frozen=True)
class Periode:
    """Jobs by department over past years: what the branches present there announced, against what happened."""

    debut: int
    fin: int
    correlation: float
    bon_sens: int  # departments that did better, or worse, than the country, as announced
    departements: int


def _comparer(debut: int, fin: int, annonce: dict[str, float]) -> Periode:
    """`annonce`: change of jobs expected in each department, against what was seen, both beside the country's."""
    depart, arrivee = emplois(debut), emplois(fin)
    w = [sum(depart[d].values()) for d in depart]
    constate = [sum(arrivee[d].values()) / n - 1 for d, n in zip(depart, w, strict=True)]
    pays = sum(sum(x.values()) for x in arrivee.values()) / sum(w) - 1
    x, y = [annonce[d] - pays for d in depart], [c - pays for c in constate]
    xy, xx, yy = (sum(n * p * q for n, p, q in zip(w, u, v, strict=True)) for u, v in ((x, y), (x, x), (y, y)))
    return Periode(debut, fin, xy / sqrt(xx * yy), sum(p * q > 0 for p, q in zip(x, y, strict=True)), len(w))


def sens_de_l_activite() -> list[Periode]:
    """The same with one figure alone for the whole country, the change in its jobs, as a reform is read through the circuit."""
    sortie = []
    for a, b in pairwise(annees_emplois()):
        avant, apres = (sum(sum(x.values()) for x in emplois(y).values()) for y in (a, b))
        sortie.append(_comparer(a, b, emplois_de_l_activite(apres / avant - 1, a)))
    return sortie


def periodes() -> list[Periode]:
    annees, sortie = annees_emplois(), []
    for a, b in pairwise(annees):
        depart, arrivee = emplois(a), emplois(b)

        def national(e: dict[str, dict[str, float]], k: str) -> float:
            return sum(x[k] for x in e.values())

        par_branche = {k: national(arrivee, k) / n - 1 for k in BRANCHES if (n := national(depart, k))}
        sortie.append(_comparer(a, b, variation_emplois(par_branche, a)))
    return sortie


def fossiles_paris() -> tuple[float, float, str]:
    """(published, found, source): what households of Paris and its inner suburbs burn per euro of income, against the country."""
    p, d = DOSSIER.toml("territoires.toml")["publie"]["paris"], lire_departements()

    def par_euro(x: list[Departement]) -> float:
        return sum(y.tonnes for y in x) / sum(y.revenu for y in x)

    return p["publie"], par_euro([x for x in d if x.code in p["departements"]]) / par_euro(list(d)), p["source"]
