"""A level: members under one roof, the money that goes down and up between them, and the rule that binds them.

Nothing here knows which country, which kind of member or which grant. A member is its receipts and spending, what it
repays of its debt, what the upper level hands it and what it pays the upper level, by kind. No behaviour: a member that
receives less or pays more is read as it stands, it does not react.
"""

from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class Membre:
    nom: str
    recettes: float  # current receipts, what the upper level hands over included
    depenses: float  # current spending, interest included
    remboursement: float  # principal of the debt repaid in the year
    recus: dict[str, float]  # current receipts from the upper level, by kind
    verses: dict[str, float] = field(default_factory=dict)  # spending paid to the upper level, by kind
    taille: float = 0.0  # what a rule measures the member against, when it has one: its whole economy
    reperes: dict[str, float] = field(default_factory=dict)  # other yardsticks a level publishes for every member, by name
    # Current receipts from another level that is not the upper one, by that level then by kind: already in `recettes`.
    voisins: dict[str, dict[str, float]] = field(default_factory=dict)
    cle: str = ""  # what the source files the member under, when members of two levels share it

    @property
    def net(self) -> float:
        """What the upper level hands the member less what the member pays it."""
        return sum(self.recus.values()) - sum(self.verses.values())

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


def relever(membre: Membre, hausses: dict[str, float]) -> Membre:
    """The member once the upper level asks a share more of each kind of payment. Its receipts do not move."""
    if inconnus := set(hausses) - set(membre.verses):
        raise ValueError(f"{membre.nom}: no payment called {', '.join(sorted(inconnus))}")
    verses = {k: x * (1 + hausses.get(k, 0.0)) for k, x in membre.verses.items()}
    return replace(membre, depenses=membre.depenses - sum(membre.verses.values()) + sum(verses.values()), verses=verses)


def rendre(membres: list[Membre], baisses: dict[str, float], par: str) -> dict[str, float]:
    """The change of one kind of payment that hands back to the members, together, what the cuts take from them."""
    repris = sum(m.recus[k] * part for m in membres for k, part in baisses.items())
    paye = sum(m.verses[par] for m in membres)
    if not paye:
        raise ValueError(f"nobody pays {par}: nothing can be handed back through it")
    return {par: -repris / paye}


def perte(avant: Membre, apres: Membre) -> float:
    """What the member lost, as a share of its current receipts before."""
    return (avant.recettes - apres.recettes) / avant.recettes


def retirer(membre: Membre, voisin: str | None, parts: dict[str, float]) -> Membre:
    """The member once these amounts are taken off what one level hands it: the upper one, or the one `voisin` names."""
    avant = membre.recus if voisin is None else membre.voisins[voisin]
    apres = avant | {k: avant[k] - x for k, x in parts.items()}
    change = {"recus": apres} if voisin is None else {"voisins": membre.voisins | {voisin: apres}}
    return replace(membre, recettes=membre.recettes - sum(parts.values()), **change)


def lire(membre: Membre, deficit_permis: float = 0.0) -> Lecture:
    """`deficit_permis` is the shortfall the rule allows, as a share of the member's size: 0 when loans pay for nothing current."""
    seuil = -deficit_permis * membre.taille
    return Lecture(membre.epargne >= seuil, membre.epargne_nette >= seuil)


def effort(membre: Membre, deficit_permis: float = 0.0) -> float:
    """The cut in spending that brings the member back to what the rule allows; 0 when it is within it."""
    return max(0.0, -deficit_permis * membre.taille - membre.epargne_nette)


def marge(membre: Membre, sortes: tuple[str, ...]) -> float | None:
    """The cut of these kinds of transfer, as a share, that brings net savings to zero. None when they hand over nothing."""
    recu = sum(membre.recus[k] for k in sortes)
    return membre.epargne_nette / recu if recu else None


def marge_de_hausse(membre: Membre, sortes: tuple[str, ...], deficit_permis: float) -> float | None:
    """The rise of these kinds of payment, as a share, that takes the member to the edge of the rule. Negative when it is past it."""
    verse = sum(membre.verses[k] for k in sortes)
    return (membre.epargne_nette + deficit_permis * membre.taille) / verse if verse else None


def additionner(membres: list[Membre], nom: str) -> Membre:
    """All members as one. Money members pay each other is counted on both sides, as in each one's own accounts."""
    sortes = sorted({k for m in membres for k in m.recus})
    return Membre(
        nom,
        sum(m.recettes for m in membres),
        sum(m.depenses for m in membres),
        sum(m.remboursement for m in membres),
        {k: sum(m.recus.get(k, 0.0) for m in membres) for k in sortes},
        {k: sum(m.verses.get(k, 0.0) for m in membres) for k in sorted({k for m in membres for k in m.verses})},
        sum(m.taille for m in membres),
        {k: sum(m.reperes.get(k, 0.0) for m in membres) for k in sorted({k for m in membres for k in m.reperes})},
        {
            v: {
                k: sum(m.voisins[v][k] for m in membres if v in m.voisins)
                for k in next(m.voisins[v] for m in membres if v in m.voisins)
            }
            for v in sorted({v for m in membres for v in m.voisins})
        },
    )
