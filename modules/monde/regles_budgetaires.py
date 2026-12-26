"""Read a country's path against its union's budget rules: a ceiling on the deficit, and a debt that must come down.

Only the reference values are read. A union may judge its members on a spending path agreed with each and on balances
corrected for the cycle, which are not computed here. No union is named here.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Regles:
    deficit_max: float  # share of GDP
    paliers: tuple[tuple[float, float], ...]  # (debt above this share of GDP, least fall a year), highest first


@dataclass(frozen=True)
class Lecture:
    annees_en_deficit: tuple[int, ...]  # the years above the ceiling
    dette_depart: float
    dette_fin: float
    baisse: float  # a year, on average; negative when the debt rises
    baisse_demandee: float  # 0 under the lowest threshold

    @property
    def respecte(self) -> bool:
        return not self.annees_en_deficit and (not self.baisse_demandee or self.baisse >= self.baisse_demandee)


def lire(regles: Regles, annees: tuple[int, ...], deficits: tuple[float, ...], dettes: tuple[float, ...]) -> Lecture:
    """Deficits and debts are shares of GDP, one per year. The fall of the debt is measured from the first year to the last."""
    if len(annees) < 2:
        raise ValueError("two years at least are needed to see a debt move")
    demandee = next((baisse for seuil, baisse in sorted(regles.paliers, reverse=True) if dettes[0] > seuil), 0.0)
    trop = tuple(a for a, d in zip(annees, deficits, strict=True) if d > regles.deficit_max)
    return Lecture(trop, dettes[0], dettes[-1], (dettes[0] - dettes[-1]) / (len(annees) - 1), demandee)
