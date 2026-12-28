"""The buildings a State owns or rents: how many, in what condition, and how much office space people really need."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Lot:
    """Buildings of one ministry, kind, owner and condition, added up."""

    ministere: str
    type: str
    proprietaire: str
    etat: str  # empty when nobody filled it in
    biens: int
    surface: float


@dataclass(frozen=True)
class Bilan:
    biens: int
    surface: float
    possede: float  # share owned by the State itself
    connu: float  # share whose condition is known
    a_reprendre: float  # share of what is known that must be repaired or left


def bilan(lots: Iterable[Lot], proprietaire: str, a_reprendre: Iterable[str]) -> Bilan:
    lots, mauvais = list(lots), set(a_reprendre)
    surface = sum(x.surface for x in lots)
    connue = sum(x.surface for x in lots if x.etat)

    def part(garder, total: float) -> float:
        return sum(x.surface for x in lots if garder(x)) / total if total else 0.0

    return Bilan(
        sum(x.biens for x in lots),
        surface,
        part(lambda x: x.proprietaire == proprietaire, surface),
        connue / surface if surface else 0.0,
        part(lambda x: x.etat in mauvais, connue),
    )


def par_ministere(lots: Iterable[Lot]) -> dict[str, list[Lot]]:
    """The largest first."""
    groupes: dict[str, list[Lot]] = defaultdict(list)
    for x in lots:
        groupes[x.ministere].append(x)
    return dict(sorted(groupes.items(), key=lambda g: -sum(x.surface for x in g[1])))


@dataclass(frozen=True)
class Reduction:
    necessaire: float
    rendue: float
    economie: float  # millions a year, once the space is given up
    travaux: float  # millions, once
    vente: float  # millions, once

    @property
    def annees(self) -> float | None:
        """Years before the savings have paid for the works, net of sales; None when they never do."""
        reste = self.travaux - self.vente
        return 0.0 if reste <= 0 else reste / self.economie if self.economie > 0 else None


def reduire(
    surface: float,
    personnes: float,
    cible: float,
    cout_m2: float,
    travaux_m2: float = 0.0,
    prix_m2: float = 0.0,
    vendu: float = 0.0,
) -> Reduction:
    """Bring offices down to `cible` square metres a person. Works bear on what is kept; `vendu` is the share of what is given up
    that is owned and finds a buyer. No price is suggested: they differ too much from one town to the next.
    """
    if min(surface, personnes, cible, cout_m2, travaux_m2, prix_m2) < 0 or not 0 <= vendu <= 1:
        raise ValueError("Surfaces, personnes et prix sont positifs, et la part vendue est entre 0 et 1")
    necessaire = min(surface, personnes * cible)
    rendue = surface - necessaire
    # Nothing given up: nothing to rearrange either.
    travaux = necessaire * travaux_m2 if rendue else 0.0
    return Reduction(necessaire, rendue, rendue * cout_m2 / 1e6, travaux / 1e6, rendue * vendu * prix_m2 / 1e6)
