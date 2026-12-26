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
Fonction = Callable[[float], float]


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


def _droites(noeuds: list[tuple[float, float]]) -> Fonction:
    xs = [x for x, _ in noeuds]

    def f(x: float) -> float:
        i = min(max(bisect_right(xs, x) - 1, 0), len(xs) - 2)
        (a, u), (b, v) = noeuds[i], noeuds[i + 1]
        return u + (v - u) * (x - a) / (b - a)

    return f


@cache
def forme(pays: str = "fr") -> tuple[Fonction, float]:
    """(standard of living at each rank of the whole population, power that shapes the bottom).

    Straight lines between published hundredths; above the last, a Pareto tail that finds the mean of the best-off tenth.
    """
    e = publies(pays)["ensemble"]
    c = {int(k) / 100: float(v) for k, v in e["centiles"].items()}
    haut = max(c)
    # Mean of the last tenth: half of it on the last straight line, half in the tail, whose mean is a / (a - 1) times its foot.
    queue = 2 * e["moyenne_haute"] - (c[0.9] + c[haut]) / 2
    alpha = queue / (queue - c[haut])
    # Same for the first tenth: below the first point, a power of the rank.
    bas = min(c)
    puissance = c[bas] / (2 * e["moyenne_basse"] - (c[bas] + c[0.1]) / 2) - 1
    milieu = _droites(sorted(c.items()))

    def f(u: float) -> float:
        if u < bas:
            return c[bas] * (u / bas) ** puissance
        return milieu(u) if u <= haut else c[haut] * ((1 - haut) / (1 - u)) ** (1 / alpha)

    return f, puissance


@cache
def niveau(type_: str, pays: str = "fr") -> Fonction:
    """Standard of living at each rank among one kind of family.

    Up to the median, the published points (shares under 50 and 60 % of the national median). Above, the shape of the whole
    population, stretched so that the mean of this kind of family is found.
    """
    p, (tous, puissance) = publies(pays), forme(pays)
    t, mediane = p["types"][type_], p["ensemble"]["centiles"]["50"]
    points = [(t["sous_50"] / 100, 0.5 * mediane), (t["sous_60"] / 100, 0.6 * mediane), (0.5, t["mediane"])]
    milieu, (bas, seuil) = _droites(points), points[0]
    n = 2000
    rangs = [(i + 0.5) / n for i in range(n)]

    def f(u: float, etirement: float) -> float:
        if u < bas:
            return seuil * (u / bas) ** puissance
        return milieu(u) if u <= 0.5 else t["mediane"] * (tous(u) / mediane) ** etirement

    a, b = 0.3, 1.5
    for _ in range(40):
        m = (a + b) / 2
        a, b = (m, b) if sum(f(u, m) for u in rangs) / n < t["moyenne"] else (a, m)
    return lambda u: f(u, a)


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
