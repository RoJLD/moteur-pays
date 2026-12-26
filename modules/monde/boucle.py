"""The world layer: run every country, hand each one what the others send it, and start again until they agree.

A country is anything that answers `repondre`. What it receives and returns is the whole interface between a country and
the world. Two channels are carried: trade, and the interest rate that members of a currency union share. Import prices
and exchange rates will be fields of `Recu`.
Every series holds one value per year of the world's calendar. Trade and activity are fractions away from the country's
own path (0.01 is 1 % more); rates are fractions added to the rate on new borrowing (0.01 is 1 point).

Each year only depends on the same year abroad, so whole paths are exchanged rather than one year at a time.
"""

from dataclasses import dataclass
from typing import Any, Protocol

from modules.monde.commerce import RESTE, Matrice


@dataclass(frozen=True)
class Recu:
    exportations: tuple[float, ...]  # what partners buy from the country
    taux: tuple[float, ...]  # what its currency union adds to interest rates


@dataclass(frozen=True)
class Rendu:
    importations: tuple[float, ...]  # what the country buys abroad
    activite: tuple[float, ...] = ()  # its GDP; only a member of a union has to say
    detail: Any = None  # the country's own results, which the world layer never reads


class Pays(Protocol):
    def repondre(self, recu: Recu) -> Rendu: ...


@dataclass(frozen=True)
class Union:
    """Countries with one interest rate, which follows the activity of the whole union."""

    nom: str
    poids: dict[str, float]  # each member's share of the union's GDP; members not modelled are assumed not to move
    reaction: float  # points of interest rate per % of the union's activity


@dataclass(frozen=True)
class Monde:
    recus: dict[str, Recu]
    rendus: dict[str, Rendu]
    tours: int
    # World exports minus world imports each year, in the trade table's unit: sales that found no buyer, or the reverse.
    ecarts: tuple[float, ...]
    commerce: float  # all imports of the countries linked, in the same unit, to size the gaps


def relier(
    pays: dict[str, Pays],
    matrice: Matrice,
    annees: int,
    liens: bool = True,
    unions: tuple[Union, ...] = (),
    tolerance: float = 1e-12,
    tours_max: int = 200,
) -> Monde:
    """Loop until no path moves by more than `tolerance`. With `liens` off, each country runs once, alone."""
    if inconnus := set(pays) - set(matrice.pays):
        raise ValueError(f"no trade known for {', '.join(sorted(inconnus))}")
    membres = [m for u in unions for m in u.poids if m in pays]
    if len(membres) != len(set(membres)):
        raise ValueError("a country cannot have two interest rates: it is in two unions")
    debouches = {c: {p: part for p, part in matrice.debouches(c).items() if p in pays} for c in pays}
    zero = (0.0,) * annees
    recus = {c: Recu(zero, zero) for c in pays}
    for tour in range(1, tours_max + 1):
        rendus = {c: p.repondre(recus[c]) for c, p in pays.items()}
        if not liens:
            break
        taux = {m: _taux(u, pays, rendus, annees) for u in unions for m in u.poids if m in pays}
        nouveaux = {
            c: Recu(
                tuple(sum(part * rendus[p].importations[i] for p, part in debouches[c].items()) for i in range(annees)),
                taux.get(c, zero),
            )
            for c in pays
        }
        pas = max(
            abs(a - b)
            for c in pays
            for a, b in zip(nouveaux[c].exportations + nouveaux[c].taux, recus[c].exportations + recus[c].taux, strict=True)
        )
        recus = nouveaux
        if pas <= tolerance:
            break
    else:
        raise RuntimeError(f"the countries did not agree after {tours_max} rounds")
    return Monde(recus, rendus, tour, _ecarts(pays, matrice, recus, rendus, annees), sum(matrice.importations(c) for c in pays))


def _taux(union: Union, pays, rendus: dict[str, Rendu], annees: int) -> tuple[float, ...]:
    return tuple(
        union.reaction * sum(p * rendus[m].activite[i] for m, p in union.poids.items() if m in pays) for i in range(annees)
    )


def _ecarts(pays, matrice: Matrice, recus: dict[str, Recu], rendus: dict[str, Rendu], annees: int) -> tuple[float, ...]:
    """Exports as each country was told, the rest of the world's as its buyers ask, against imports as each country says."""
    return tuple(
        sum(matrice.exportations(c) * recus[c].exportations[i] for c in pays)
        + sum(matrice.ventes[RESTE][p] * rendus[p].importations[i] for p in pays)
        - sum(matrice.importations(p) * rendus[p].importations[i] for p in pays)
        for i in range(annees)
    )
