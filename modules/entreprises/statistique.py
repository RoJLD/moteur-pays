"""Totals drawn from a register that give away nobody's figures.

A box with too few businesses, or where one weighs almost everything, is hidden. The total would still give it back by
subtraction, so other boxes are hidden with it until what is hidden is safe as a whole.
"""

from collections import defaultdict
from collections.abc import Hashable, Iterable
from dataclasses import dataclass
from fractions import Fraction

from modules.reglement import lire_part


@dataclass(frozen=True)
class Secret:
    minimum: int = 3  # units in a box
    dominance: Fraction = Fraction(85, 100)  # share of a box that one unit must not reach

    def __post_init__(self):
        object.__setattr__(self, "dominance", lire_part(self.dominance))
        if self.minimum < 1:
            raise ValueError("`minimum` is 1 or more")

    def protege(self, valeurs: list[float]) -> bool:
        """Whether a box may be shown."""
        total = sum(abs(v) for v in valeurs)
        return len(valeurs) >= self.minimum and (total == 0 or max(abs(v) for v in valeurs) < self.dominance * total)


@dataclass(frozen=True)
class Case:
    nombre: int
    total: float


def tableau(unites: Iterable[tuple[Hashable, float]], secret: Secret) -> tuple[dict[Hashable, Case | None], Case | None]:
    """One (box, value) for each business gives each box, None when hidden, and the overall total, None when even it says too much.

    It protects one table. Two tables cut differently from the same register can still be compared.
    """
    cases: dict[Hashable, list[float]] = defaultdict(list)
    for case, valeur in unites:
        cases[case].append(valeur)
    toutes = [v for valeurs in cases.values() for v in valeurs]
    cachees = {c for c, v in cases.items() if not secret.protege(v)}
    reste = sorted((c for c in cases if c not in cachees), key=lambda c: (len(cases[c]), str(c)))
    while cachees and reste and not secret.protege([v for c in cachees for v in cases[c]]):
        cachees.add(reste.pop(0))
    lues = {c: None if c in cachees else Case(len(v), sum(v)) for c, v in sorted(cases.items(), key=lambda x: str(x[0]))}
    sur = secret.protege(toutes) and (not cachees or secret.protege([v for c in cachees for v in cases[c]]))
    return lues, Case(len(toutes), sum(toutes)) if sur else None
