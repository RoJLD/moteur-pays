"""What changed in a country, set beside what changed elsewhere over the same years.

The gap between the two is the oldest way to guess the effect of a reform, called a difference in differences. It holds only if
the countries would have moved alike without it. Two things are therefore given with the gap: how far apart they moved
before, and what the same calculation finds in countries that did not reform. If it finds as much there, it found nothing.
"""

from dataclasses import dataclass

Series = dict[str, dict[int, float]]  # country to year to value


@dataclass(frozen=True)
class Ecart:
    pays: float  # change in the country over the period
    temoins: float  # average change in the others
    ecart: float
    bas: float  # the same gap against each other country alone
    haut: float
    avant: float | None  # the same gap over as many years before, None when the series are too short
    placebos: dict[str, float]  # the gap found for each other country, treated in turn as if it had reformed

    @property
    def distinct(self) -> bool:
        """Whether the country stands out from every other one, and from its own past."""
        reperes = [*self.placebos.values(), *([] if self.avant is None else [self.avant])]
        return self.bas * self.haut > 0 and all(abs(self.ecart) > abs(x) for x in reperes)


def _changement(serie: dict[int, float], debut: int, fin: int) -> float:
    return serie[fin] - serie[debut]


def _ecart(series: Series, pays: str, debut: int, fin: int) -> tuple[float, list[float]]:
    ici = _changement(series[pays], debut, fin)
    ailleurs = [_changement(s, debut, fin) for c, s in series.items() if c != pays]
    return ici, ailleurs


def comparer(series: Series, pays: str, debut: int, fin: int) -> Ecart:
    """`debut` is the last year before the reform, `fin` the year it is judged."""
    if fin <= debut:
        raise ValueError("the reform is judged after it starts")
    if pays not in series:
        raise ValueError(f"no data for {pays}")
    utiles = {c: s for c, s in series.items() if debut in s and fin in s}
    if pays not in utiles or len(utiles) < 3:
        raise ValueError("the country and at least two others are needed in both years")
    ici, ailleurs = _ecart(utiles, pays, debut, fin)
    moyenne = sum(ailleurs) / len(ailleurs)
    avant, duree = None, fin - debut
    if all(debut - duree in s for s in utiles.values()):
        x, autres = _ecart(utiles, pays, debut - duree, debut)
        avant = x - sum(autres) / len(autres)
    placebos = {}
    sans = {c: s for c, s in utiles.items() if c != pays}  # the country itself would blur the others
    for c in sans:
        x, autres = _ecart(sans, c, debut, fin)
        placebos[c] = x - sum(autres) / len(autres)
    return Ecart(ici, moyenne, ici - moyenne, ici - max(ailleurs), ici - min(ailleurs), avant, placebos)
