"""A common good: a reserve no one owns, which everyone's use runs down year after year.

Nothing here knows which good it is or who uses it. A user is a name; its use is a number a year, in the good's unit.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Effort:
    des: int  # first year of the cut
    baisse_an: float  # share cut each year, compounded


def trajectoire(niveau: float, annees: tuple[int, ...], effort: Effort | None = None) -> tuple[float, ...]:
    """Use each year: held at its last known level, then cut every year from the effort's first one."""
    sortie = []
    for annee in annees:
        if effort and annee >= effort.des:
            niveau *= 1 - effort.baisse_an
        sortie.append(niveau)
    return tuple(sortie)


def total(usages: dict[str, tuple[float, ...]]) -> tuple[float, ...]:
    return tuple(map(sum, zip(*usages.values(), strict=True)))


def epuisement(reste: float, annees: tuple[int, ...], usage: tuple[float, ...]) -> float | None:
    """When the reserve runs out, as a year and the fraction of it gone by; None when it lasts through the last year."""
    for annee, x in zip(annees, usage, strict=True):
        if x > reste:
            return annee + reste / x
        reste -= x
    return None


def cumul(annees: tuple[int, ...], usage: tuple[float, ...], jusqu_a: float | None) -> float:
    """What has been used from the first year to a date given like `epuisement`'s, or over all the years."""
    fin = annees[-1] + 1 if jusqu_a is None else jusqu_a
    return sum(x * max(0.0, min(1.0, fin - a)) for a, x in zip(annees, usage, strict=True))
