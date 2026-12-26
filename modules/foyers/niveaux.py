"""Standards of living, poverty and inequality, before and after a change of rules, without any survey file.

The invented sample knows taxes and seven benefits, not housing aid, disability benefits, savings nobody taxes or adults who pool their
incomes. So its standards of living are not used as they come out: they only say who stands where among families of the same kind. The
level itself is read in Insee's published tables, at the same rank. A reform then moves each household by what the rules give or take.
"""

import tomllib
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

from modules.foyers.cout import cas, disponible
from modules.foyers.echantillon import PACKS, Menage, Resultat, hypotheses, lire_echantillon, resultats

# Kinds of family of `Menage.type` and those of Insee's tables.
TYPES = {
    "S_Y_LT65": "seul",
    "S_Y_GE65": "seul_65",
    "S_C1": "parent_seul",
    "C_Y_LT65_C0": "couple",
    "C_Y_GE65_C0": "couple_65",
    "C_C_LT3": "couple_enfants",
    "C_C_LE3": "couple_enfants",
}
PAUVRE = 0.6  # of the median: the European definition of the poverty line


@dataclass(frozen=True)
class Place:
    """People of one household, and their standard of living in EUR a year."""

    menage: int  # rank in the sample
    type: str
    personnes: float  # thousands
    niveau: float


@dataclass(frozen=True)
class Etat:
    """Indicators as Insee defines them: each person counts for one, with the standard of living of the household."""

    mediane: float
    pauvrete: float  # % of people under the line
    pauvres: float  # thousands
    gini: float
    d9_d1: float
    par_type: dict[str, float]  # % poor in each kind of family


@dataclass(frozen=True)
class Effet:
    avant: Etat
    apres: Etat
    seuil_fixe: float  # % of people under the line of before
    par_dixieme: tuple[float, ...]  # EUR a year, from the poorest tenth to the best off
    ailleurs: float  # share of the money that goes to adults hosted by others, spread evenly here


@cache
def publies(pays: str = "fr") -> dict:
    return tomllib.loads((PACKS / pays / "foyers" / "niveaux.toml").read_text(encoding="utf-8"))


def _entre(points: tuple[tuple[float, float], ...], x: float) -> float:
    """Straight lines between points sorted by their first value."""
    i = min(max(bisect_right(points, x, key=lambda p: p[0]) - 1, 0), len(points) - 2)
    (a, u), (b, v) = points[i], points[i + 1]
    return u + (v - u) * (x - a) / (b - a)


@dataclass(frozen=True)
class Forme:
    """Standard of living at each rank of the whole population.

    Straight lines between published hundredths; below the first, a power of the rank; above the last, a Pareto tail. Both ends
    find the published mean of their tenth.
    """

    points: tuple[tuple[float, float], ...]
    puissance: float
    alpha: float

    def __call__(self, u: float) -> float:
        (bas, premier), (haut, dernier) = self.points[0], self.points[-1]
        if u < bas:
            return premier * (u / bas) ** self.puissance
        return _entre(self.points, u) if u <= haut else dernier * ((1 - haut) / (1 - u)) ** (1 / self.alpha)


@dataclass(frozen=True)
class Courbe:
    """Standard of living at each rank among one kind of family.

    Up to the median, the published points (shares under 50 and 60 % of the national median). Above, the shape of the whole
    population, stretched so that the mean of this kind of family is found.
    """

    points: tuple[tuple[float, float], ...]
    forme: Forme
    mediane_de_tous: float
    etirement: float

    def __call__(self, u: float) -> float:
        bas, seuil = self.points[0]
        if u < bas:
            return seuil * (u / bas) ** self.forme.puissance
        milieu, mediane = self.points[-1]
        return _entre(self.points, u) if u <= milieu else mediane * (self.forme(u) / self.mediane_de_tous) ** self.etirement

    def valeurs(self) -> dict:
        """The same curve as numbers, for the page of the simulator."""
        f = self.forme
        return {
            "points": self.points, "etirement": self.etirement, "mediane": self.mediane_de_tous,
            "forme": {"points": f.points, "puissance": f.puissance, "alpha": f.alpha},
        }  # fmt: skip


@cache
def forme(pays: str = "fr") -> Forme:
    e = publies(pays)["ensemble"]
    c = {int(k) / 100: float(v) for k, v in e["centiles"].items()}
    bas, haut = min(c), max(c)
    # Mean of the last tenth: half of it on the last straight line, half in the tail, whose mean is a / (a - 1) times its foot.
    queue = 2 * e["moyenne_haute"] - (c[0.9] + c[haut]) / 2
    # Same for the first tenth, whose bottom half is a power of the rank.
    puissance = c[bas] / (2 * e["moyenne_basse"] - (c[bas] + c[0.1]) / 2) - 1
    return Forme(tuple(sorted(c.items())), puissance, queue / (queue - c[haut]))


@cache
def niveau(type_: str, pays: str = "fr") -> Courbe:
    p = publies(pays)
    t, mediane = p["types"][type_], float(p["ensemble"]["centiles"]["50"])
    points = ((t["sous_50"] / 100, 0.5 * mediane), (t["sous_60"] / 100, 0.6 * mediane), (0.5, float(t["mediane"])))
    n = 2000
    rangs = [(i + 0.5) / n for i in range(n)]
    a, b = 0.3, 1.5
    for _ in range(40):
        m = (a + b) / 2
        a, b = (m, b) if sum(map(Courbe(points, forme(pays), mediane, m), rangs)) / n < t["moyenne"] else (a, m)
    return Courbe(points, forme(pays), mediane, a)


def _personnes(m: Menage) -> float:
    return m.poids * (len(m.ages) + len(m.enfants))


@cache
def places(pays: str = "fr") -> tuple[Place, ...]:
    """Every household of the sample but adults hosted by others, brought to the incomes of today's rules."""
    hausse = hypotheses()["croissance_revenus"]["central"]
    groupes: dict[str, list[tuple[float, int, float]]] = {}
    for i, (m, r) in enumerate(zip(lire_echantillon(pays), resultats(pays), strict=True)):
        if m.genre != "heberge":
            groupes.setdefault(TYPES[m.type], []).append((disponible(m, r) / m.unites, i, _personnes(m)))
    sortie = []
    for t, liste in groupes.items():
        total, cumul, f = sum(x[2] for x in liste), 0.0, niveau(t, pays)
        echelle = publies(pays)["types"][t]["personnes"] / total
        for _, i, n in sorted(liste):
            sortie.append(Place(i, t, n * echelle, hausse * f((cumul + n / 2) / total)))
            cumul += n
    return tuple(sorted(sortie, key=lambda x: x.niveau))


def _au_rang(tries: list[Place], rang: float) -> float:
    reste = rang * sum(x.personnes for x in tries)
    for x in tries:
        reste -= x.personnes
        if reste <= 0:
            return x.niveau
    return tries[-1].niveau


def _sous(tries: list[Place], seuil: float) -> float:
    total = sum(x.personnes for x in tries)
    return 100 * sum(x.personnes for x in tries if x.niveau < seuil) / total if total else 0.0


def mesurer(liste: tuple[Place, ...] | list[Place]) -> Etat:
    tries = sorted(liste, key=lambda x: x.niveau)
    mediane = _au_rang(tries, 0.5)
    seuil, total = PAUVRE * mediane, sum(x.personnes for x in tries)
    revenu = sum(x.personnes * x.niveau for x in tries)
    cumul = aire = 0.0
    for x in tries:
        part = x.personnes * x.niveau / revenu
        aire += x.personnes / total * (cumul + part / 2)
        cumul += part
    par_type = {t: _sous([x for x in tries if x.type == t], seuil) for t in dict.fromkeys(TYPES.values())}
    pauvrete = _sous(tries, seuil)
    return Etat(mediane, pauvrete, pauvrete * total / 100, 1 - 2 * aire, _au_rang(tries, 0.9) / _au_rang(tries, 0.1), par_type)


def _comparer(pays: str, change: Callable[[Menage, int], list[tuple[float, float]]]) -> Effet:
    """`change` says, for one household, [(share, EUR a year gained)]."""
    menages, base = lire_echantillon(pays), places(pays)
    heberges = sum(m.poids * p * x for i, m in enumerate(menages) if m.genre == "heberge" for p, x in change(m, i))
    unites = sum(m.poids * m.unites for m in menages if m.genre != "heberge")
    chez_tous = heberges / unites
    apres, gains = [], []
    for x in base:
        m = menages[x.menage]
        moyen = 0.0
        for part, gain in change(m, x.menage):
            if part > 0:
                apres.append(replace(x, personnes=x.personnes * part, niveau=x.niveau + gain / m.unites + chez_tous))
                moyen += part * gain / m.unites
        gains.append(moyen + chez_tous)
    total, cumul = sum(x.personnes for x in base), 0.0
    sommes = [[0.0, 0.0] for _ in range(10)]
    for x, g in zip(base, gains, strict=True):
        d = min(9, int(10 * (cumul + x.personnes / 2) / total))
        sommes[d][0] += x.personnes
        sommes[d][1] += x.personnes * g
        cumul += x.personnes
    ailleurs = sum(m.poids * p * abs(x) for i, m in enumerate(menages) if m.genre == "heberge" for p, x in change(m, i))
    tout = sum(m.poids * p * abs(x) for i, m in enumerate(menages) for p, x in change(m, i))
    avant = mesurer(base)
    fixe = _sous(sorted(apres, key=lambda x: x.niveau), PAUVRE * avant.mediane)
    return Effet(avant, mesurer(apres), fixe, tuple(g / n for n, g in sommes), ailleurs / tout if tout else 0.0)


def comparer(pays: str = "fr", *reformes: Path, depuis: tuple[Path, ...] = ()) -> Effet:
    """What new rules change. `depuis`: rules in force before, when they are not today's."""
    avant, apres = resultats(pays, *depuis), resultats(pays, *reformes)
    vus = {i: cas(m, avant[i], apres[i]) for i, m in enumerate(lire_echantillon(pays)) if avant[i] != apres[i]}
    return _comparer(pays, lambda _, i: vus.get(i, [(1.0, 0.0)]))


def retirer(pays: str, prestations: tuple[str, ...], depuis: tuple[Path, ...] = ()) -> Effet:
    """Poverty if these benefits did not exist, other rules and incomes unchanged."""
    avant = resultats(pays, *depuis)

    def sans(r: Resultat) -> Resultat:
        return replace(r, prestations={p: 0.0 if p in prestations else x for p, x in r.prestations.items()})

    vus = [cas(m, r, sans(r)) for m, r in zip(lire_echantillon(pays), avant, strict=True)]
    return _comparer(pays, lambda _, i: vus[i])
