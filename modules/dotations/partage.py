"""Share an envelope in proportion to weights, each share held between bounds set by last year's.

Nothing here names a country or a grant. The value of a point is what one unit of weight is paid. With no bounds it is the
envelope divided by the weights; with them, it has to be searched for, since what is refused to some goes to the others.
"""

from collections.abc import Mapping
from dataclasses import dataclass


class EnveloppeImpossible(ValueError):
    """The bounds promise more than the envelope holds, or let less through."""

    def __init__(self, masse: float, limite: float):
        sens = "more than the ceilings let through" if masse > limite else "less than what the floors promise"
        super().__init__(f"an envelope of {masse:.0f} is {sens}, {limite:.0f}")
        self.masse, self.limite = masse, limite


@dataclass(frozen=True)
class Partage:
    valeur: float  # of a point
    montants: dict[str, float]


def partager(
    masse: float,
    poids: Mapping[str, float],
    avant: Mapping[str, float] | None = None,
    plancher: float = 0.0,
    plafond: float = float("inf"),
    au_plus: Mapping[str, float] | None = None,
) -> Partage:
    """Share `masse` by weight. `plancher` and `plafond` are shares of last year's; a newcomer, who got nothing, is not held.
    `au_plus` caps each amount outright. An envelope the bounds cannot absorb is refused."""
    avant, au_plus = avant or {}, au_plus or {}

    bornes = []
    for k, p in poids.items():
        haut = au_plus.get(k, float("inf"))
        a = avant.get(k)
        bornes.append((k, p, min(plancher * a, haut) if a else 0.0, min(plafond * a, haut) if a else haut))
    libre, total = sum(poids.values()), 0.0
    if libre <= 0:
        raise ValueError("nobody to share the envelope among")
    if (promis := sum(b for _, _, b, _ in bornes)) > masse * (1 + 1e-9):
        raise EnveloppeImpossible(masse, promis)
    bas, haut, v = 0.0, float("inf"), masse / libre
    for _ in range(200):
        total = pente = 0.0
        for _, p, mini, maxi in bornes:
            m = v * p
            total += min(max(m, mini), maxi)
            pente += p if mini < m < maxi else 0.0
        if abs(total - masse) <= 1e-9 * masse:
            return Partage(v, {k: min(max(v * p, mini), maxi) for k, p, mini, maxi in bornes})
        bas, haut = (v, haut) if total < masse else (bas, v)
        essai = v + (masse - total) / pente if pente else haut  # straight to the answer while nobody meets a bound
        if not bas < essai < haut:
            essai = (bas + haut) / 2 if haut < float("inf") else 2 * v
        v = essai
    raise EnveloppeImpossible(masse, total)
