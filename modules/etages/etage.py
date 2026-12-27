"""A level: members under one roof, the money the roof hands them, and the rule that binds them.

Nothing here knows which country, which kind of member or which grant. A member is its current receipts and spending,
what it repays of its debt, and what the upper level hands it, by kind. No behaviour: a member that receives less is
read as it stands, it does not react.
"""

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Membre:
    nom: str
    recettes: float  # current receipts, what the upper level hands over included
    depenses: float  # current spending, interest included
    remboursement: float  # principal of the debt repaid in the year
    recus: dict[str, float]  # current receipts from the upper level, by kind

    @property
    def epargne(self) -> float:
        """What current receipts leave once current spending is paid."""
        return self.recettes - self.depenses

    @property
    def epargne_nette(self) -> float:
        """The same once the year's principal is repaid."""
        return self.epargne - self.remboursement


@dataclass(frozen=True)
class Lecture:
    """A member against the rule that loans pay for investment only."""

    fonctionnement_couvert: bool  # current receipts pay for current spending
    capital_couvert: bool  # and for the principal repaid, with nothing else counted as an own resource


def couper(membre: Membre, baisses: dict[str, float]) -> Membre:
    """The member once the upper level has cut each kind of transfer by a share. Its spending does not move."""
    if inconnus := set(baisses) - set(membre.recus):
        raise ValueError(f"{membre.nom}: no transfer called {', '.join(sorted(inconnus))}")
    recus = {k: x * (1 - baisses.get(k, 0.0)) for k, x in membre.recus.items()}
    return replace(membre, recettes=membre.recettes - sum(membre.recus.values()) + sum(recus.values()), recus=recus)


def perte(avant: Membre, apres: Membre) -> float:
    """What the member lost, as a share of its current receipts before."""
    return (avant.recettes - apres.recettes) / avant.recettes


def lire(membre: Membre) -> Lecture:
    return Lecture(membre.epargne >= 0, membre.epargne_nette >= 0)


def effort(membre: Membre) -> float:
    """The cut in current spending that brings net savings back to zero; 0 when they are not negative."""
    return max(0.0, -membre.epargne_nette)


def marge(membre: Membre, sortes: tuple[str, ...]) -> float | None:
    """The cut of these kinds of transfer, as a share, that brings net savings to zero. None when they hand over nothing."""
    recu = sum(membre.recus[k] for k in sortes)
    return membre.epargne_nette / recu if recu else None


def additionner(membres: list[Membre], nom: str) -> Membre:
    """All members as one. Money members pay each other is counted on both sides, as in each one's own accounts."""
    sortes = sorted({k for m in membres for k in m.recus})
    return Membre(
        nom,
        sum(m.recettes for m in membres),
        sum(m.depenses for m in membres),
        sum(m.remboursement for m in membres),
        {k: sum(m.recus.get(k, 0.0) for m in membres) for k in sortes},
    )
