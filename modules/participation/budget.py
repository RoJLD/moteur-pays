"""Choose the projects of a participatory budget from approval ballots, exactly and in a way anyone can redo.

`majoritaire` funds the most approved projects first, as long as they fit. A majority can then take the whole budget.
`parts_egales` is the method of equal shares (Peters, Pierczynski and Skowron, 2021), where a project is worth its cost to those
who approve it: the budget is split evenly between voters, and a project is funded when its supporters can pay for it together.
It is chosen so that whoever pays the most for it pays the smallest share. What nobody can fund that way is then spent as
`majoritaire` does. Equal cases go to the most approved, then the cheapest, then the first tabled.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

METHODES = {"majoritaire": "Les projets les plus soutenus d'abord", "parts_egales": "Une part égale du budget pour chaque votant"}


@dataclass(frozen=True)
class Repartition:
    finances: tuple[str, ...]  # in the order they were chosen
    voix: dict[str, int]
    depense: int
    reste: int
    servis: int  # voters with at least one funded project
    votants: int
    completes: tuple[str, ...] = ()  # funded with what equal shares could not use


def repartir(methode: str, enveloppe: int, couts: Mapping[str, int], bulletins: Sequence[Sequence[str]]) -> Repartition:
    """`couts` in the order projects were tabled. Each ballot lists the projects its voter approves."""
    if methode not in METHODES:
        raise ValueError(f"unknown method {methode}")
    if enveloppe <= 0 or any(c <= 0 for c in couts.values()):
        raise ValueError("a budget and the cost of a project are positive")
    choix = [frozenset(b) for b in bulletins]
    if inconnus := {p for b in choix for p in b} - set(couts):
        raise ValueError(f"unknown projects: {', '.join(sorted(inconnus))}")
    voix = {p: sum(p in b for b in choix) for p in couts}
    parts = _parts_egales(enveloppe, couts, choix) if methode == "parts_egales" else []
    reste = enveloppe - sum(couts[p] for p in parts)
    completes = []
    rangs = {p: i for i, p in enumerate(couts)}
    for p in sorted(couts, key=lambda p: (-voix[p], couts[p], rangs[p])):
        if p not in parts and voix[p] and couts[p] <= reste:
            completes.append(p)
            reste -= couts[p]
    finances = (*parts, *completes)
    servis = sum(any(p in b for p in finances) for b in choix)
    suite = tuple(completes) if methode == "parts_egales" else ()
    return Repartition(finances, voix, enveloppe - reste, reste, servis, len(choix), suite)


def _parts_egales(enveloppe: int, couts: Mapping[str, int], choix: Sequence[frozenset[str]]) -> list[str]:
    if not choix:
        return []
    bourses = [Fraction(enveloppe, len(choix))] * len(choix)
    soutiens = {p: [i for i, b in enumerate(choix) if p in b] for p in couts}
    pris: list[str] = []
    while True:
        possibles = []
        for rang, (p, cout) in enumerate(couts.items()):
            if p not in pris and soutiens[p] and sum(bourses[i] for i in soutiens[p]) >= cout:
                plafond = _plafond(cout, sorted(bourses[i] for i in soutiens[p]))
                possibles.append((plafond / cout, -len(soutiens[p]), cout, rang, p, plafond))
        if not possibles:
            return pris
        *_, p, plafond = min(possibles)
        for i in soutiens[p]:
            bourses[i] -= min(bourses[i], plafond)
        pris.append(p)


def _plafond(cout: int, bourses: Sequence[Fraction]) -> Fraction:
    """The most anyone pays when supporters share a cost equally and the poorest give all they have left."""
    reste = Fraction(cout)
    for i, b in enumerate(bourses):
        part = reste / (len(bourses) - i)
        if part <= b:
            return part
        reste -= b
    raise ValueError("supporters cannot pay for this project")
