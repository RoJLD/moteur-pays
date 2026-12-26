"""Forty kinds of households, five levels of income by eight family situations, that add up to the published totals.

The number of households in each is published. Their incomes are not: they are estimated so that both the totals by fifth and
the totals by kind of household are found again. No survey file is read, and no real household is described.
"""

import tomllib
from dataclasses import dataclass
from functools import cache
from math import sqrt
from pathlib import Path

from packs.menages import QUINTILES, SERVICES, TYPES, Marges, charger

HYPOTHESES = Path(__file__).parents[2] / "hypotheses" / "menages.toml"
REVENUS = ("D1", "B2A3G", "D4", "D62", "D7")
PRELEVEMENTS = ("D5", "D61")
FIXES = ("S_Y_LT65", "S_Y_GE65", "C_Y_LT65_C0", "C_Y_GE65_C0")  # their size leaves no doubt
ESSAIS = 500
PRECISION = 1e-6
AGES = ("S_Y_GE65", "C_Y_GE65_C0")


@dataclass(frozen=True)
class Groupe:
    """Every household of one fifth and one kind, together. Amounts in millions."""

    quintile: str
    type: str
    menages: float
    unites: float
    montants: dict[str, float]  # D1, B2A3G, D4, D5, D61, D62, D7 and the public services received
    consommation: float
    tva: float

    @property
    def revenu(self) -> float:
        """Disposable: what is left to spend or save."""
        return sum(self.montants[p] for p in REVENUS) - sum(self.montants[p] for p in PRELEVEMENTS)


@dataclass(frozen=True)
class Population:
    pays: str
    annee: int
    groupes: tuple[Groupe, ...]

    def total(self, mesure) -> float:
        return sum(mesure(g) for g in self.groupes)


@cache
def lire_hypotheses() -> dict[str, dict[str, float]]:
    return tomllib.loads(HYPOTHESES.read_text(encoding="utf-8"))


def ajuster(depart: dict, lignes: dict[str, float], colonnes: dict[str, float], essais: int = 2000) -> dict:
    """Scale rows then columns until both totals are found (iterative proportional fitting). Keeps the starting pattern."""
    x = dict(depart)
    ecart_total = sum(lignes.values()) / sum(colonnes.values())
    colonnes = {t: v * ecart_total for t, v in colonnes.items()}  # the two tables differ by rounding
    for _ in range(essais):
        for cote, cibles in ((0, lignes), (1, colonnes)):
            sommes = dict.fromkeys(cibles, 0.0)
            for k, v in x.items():
                sommes[k[cote]] += v
            x = {k: v * cibles[k[cote]] / sommes[k[cote]] if sommes[k[cote]] else 0.0 for k, v in x.items()}
        ecart = max(abs(sum(x[q, t] for t in colonnes) - v) for q, v in lignes.items())
        if ecart <= 1e-9 * abs(sum(lignes.values())):
            return x
    raise RuntimeError("the two published totals cannot be reconciled")


def _depart(m: Marges, poste: str) -> dict[tuple[str, str], float]:
    """A household starts with the average of its fifth times that of its kind."""
    par_quintile, par_type = m.quintile[poste], m.type[poste]
    moyenne_q = {q: v / sum(m.menages[q, t] for t in TYPES) for q, v in par_quintile.items()}
    moyenne_t = {t: v / sum(m.menages[q, t] for q in QUINTILES) for t, v in par_type.items()}
    signe = -1 if sum(par_quintile.values()) < 0 else 1
    return ajuster({(q, t): signe * n * moyenne_q[q] * moyenne_t[t] for (q, t), n in m.menages.items()}, par_quintile, par_type)


def _facteur(plus: float, moins: float, cible: float) -> float:
    """What multiplies resources and divides levies so that they leave `cible`."""
    return (cible + sqrt(cible**2 + 4 * plus * moins)) / (2 * plus)


def _montants(m: Marges, unites: dict[tuple[str, str], float]) -> dict[str, dict[tuple[str, str], float]]:
    """Every item by fifth and kind. Fifths are ranks of income per consumption unit, so within one of them every kind of
    household must have about the same: without this, pensions alone would put retired people of the first fifth in the second.
    """
    revenu = ajuster({(q, t): u * m.quintile["B6G"][q] / m.unites[q] for (q, t), u in unites.items()},
                     m.quintile["B6G"], m.type["B6G"])  # fmt: skip
    x = {p: _depart(m, p) for p in (*REVENUS, *PRELEVEMENTS)}
    for _ in range(ESSAIS):
        pire = 0.0
        for c, cible in revenu.items():
            signes = {p: x[p][c] * (-1 if p in PRELEVEMENTS else 1) for p in x}
            plus, moins = sum(v for v in signes.values() if v > 0), -sum(v for v in signes.values() if v < 0)
            pire = max(pire, abs(plus - moins - cible))
            f = _facteur(plus, moins, cible)
            for p, v in signes.items():
                x[p][c] *= f if v > 0 else 1 / f
        x = {p: ajuster(v, m.quintile[p], m.type[p]) for p, v in x.items()}
        if pire < PRECISION * sum(revenu.values()):
            return x
    raise RuntimeError("incomes by kind of household cannot be reconciled with their fifth")


def _unites(m: Marges) -> dict[tuple[str, str], float]:
    parts, sortie = lire_hypotheses()["unites"], {}
    for q, total in m.unites.items():
        fixes = sum(m.menages[q, t] * parts[t] for t in FIXES)
        autres = sum(m.menages[q, t] * parts[t] for t in TYPES if t not in FIXES)
        for t in TYPES:
            sortie[q, t] = m.menages[q, t] * parts[t] * (1 if t in FIXES else (total - fixes) / autres)
    return sortie


@cache
def construire(code: str) -> Population:
    m = charger(code)
    unites, taux = _unites(m), lire_hypotheses()["tva"]
    postes = _montants(m, unites) | {p: _depart(m, p) for p in SERVICES}
    groupes = []
    for q in QUINTILES:
        # Spending is published by fifth only for this year: every kind of household spends the same share of its income there.
        depense = sum(x[q] for x in m.consommation.values()) / m.quintile["B6G"][q]
        taxee = sum(x[q] * taux[b] / (100 + taux[b]) for b, x in m.consommation.items()) / m.quintile["B6G"][q]
        for t in TYPES:
            montants = {p: x[q, t] for p, x in postes.items()}
            g = Groupe(q, t, m.menages[q, t], unites[q, t], montants, 0.0, 0.0)
            groupes.append(Groupe(q, t, g.menages, g.unites, montants, depense * g.revenu, taxee * g.revenu))
    return Population(code, m.annee, tuple(groupes))
