"""Seats shared among communes by population, and whether enough of them agree. The figures are in a rule file."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from fractions import Fraction

from modules.reglement import atteint, lire_part


@dataclass(frozen=True)
class ReglesSieges:
    bareme: tuple[tuple[int, int], ...]  # up to so many inhabitants, so many seats
    au_dela: int
    plafond: Fraction = Fraction(1)
    seuil_complement: Fraction | None = None
    complement: Fraction = Fraction(0)

    def __post_init__(self):
        object.__setattr__(self, "bareme", tuple((int(a), int(b)) for a, b in self.bareme))
        if list(self.bareme) != sorted(self.bareme):
            raise ValueError("bareme: sizes go up")
        for champ in ("plafond", "seuil_complement", "complement"):
            if getattr(self, champ) is not None:
                object.__setattr__(self, champ, lire_part(getattr(self, champ)))

    def de_reference(self, habitants: int) -> int:
        return next((n for jusqu_a, n in self.bareme if habitants <= jusqu_a), self.au_dela)


@dataclass(frozen=True)
class Seuils:
    """So many communes holding so many inhabitants. `plus_que`: the inhabitants must pass the share, not only reach it."""

    communes: Fraction
    habitants: Fraction
    plus_que: bool = False

    def __post_init__(self):
        for champ in ("communes", "habitants"):
            object.__setattr__(self, champ, lire_part(getattr(self, champ)))


def _plus_forte_moyenne(sieges: dict[str, int], habitants: Mapping[str, int], nombre: int, plafonds: Mapping[str, int]) -> None:
    """Hand out seats one by one, each to the commune with the most inhabitants for each seat it would then hold."""
    for _ in range(nombre):
        ouvertes = [c for c in habitants if sieges[c] < plafonds[c]]
        if not ouvertes:
            return
        sieges[max(ouvertes, key=lambda c: (Fraction(habitants[c], sieges[c] + 1), habitants[c]))] += 1


def repartir(regles: ReglesSieges, habitants: Mapping[str, int], conseillers: Mapping[str, int] | None = None) -> dict[str, int]:
    """Seats of each commune. `conseillers` is how many councillors each has: a commune never holds more seats than that."""
    if not habitants or min(habitants.values()) <= 0:
        raise ValueError("each commune has inhabitants")
    reference, conseillers = regles.de_reference(sum(habitants.values())), conseillers or {}
    retires = 0
    while True:
        base = reference - retires
        sieges, total, forfait = _partage(regles, habitants, base)
        trop = sum(max(0, n - conseillers.get(c, n)) for c, n in sieges.items())
        if not trop or base - trop < 1:
            break
        retires += trop
    sieges = {c: min(n, conseillers.get(c, n)) for c, n in sieges.items()}
    if regles.seuil_complement is not None and forfait > regles.seuil_complement * reference:
        plafonds = _plafonds(regles, habitants, total + int(regles.complement * total), conseillers)
        _plus_forte_moyenne(sieges, habitants, int(regles.complement * total), plafonds)
    return sieges


def _plafonds(regles: ReglesSieges, habitants: Mapping[str, int], total: int, conseillers: Mapping[str, int]) -> dict[str, int]:
    # With one or two communes the cap could never be kept: at least one seat each.
    plafond = max(1, int(regles.plafond * total))
    return {c: min(plafond, conseillers.get(c, plafond)) for c in habitants}


def _partage(regles: ReglesSieges, habitants: Mapping[str, int], base: int) -> tuple[dict[str, int], int, int]:
    """Seats, how many there are, and how many went to communes that had none."""
    sieges = dict.fromkeys(habitants, 0)
    _plus_forte_moyenne(sieges, habitants, base, dict.fromkeys(habitants, base))
    sans = [c for c, n in sieges.items() if n == 0]
    for c in sans:
        sieges[c] = 1
    total = sum(sieges.values())
    plafond = max(1, int(regles.plafond * total))
    if surplus := sum(max(0, n - plafond) for n in sieges.values()):
        sieges = {c: min(n, plafond) for c, n in sieges.items()}
        _plus_forte_moyenne(sieges, habitants, surplus, dict.fromkeys(habitants, plafond))
    return sieges, total, len(sans)


def accord(
    majorites: Collection[Seuils], habitants: Mapping[str, int], favorables: Collection[str], plus_peuplee: Fraction | None = None
) -> bool:
    """Whether the communes in favour are enough. `plus_peuplee`: above this share of inhabitants, the largest must be one."""
    tous, pour = sum(habitants.values()), sum(habitants[c] for c in favorables)
    if plus_peuplee is not None:
        grande = max(habitants, key=habitants.get)
        if habitants[grande] > plus_peuplee * tous and grande not in favorables:
            return False
    return any(
        atteint(len(favorables), m.communes, len(habitants), False) and atteint(pour, m.habitants, tous, m.plus_que)
        for m in majorites
    )
