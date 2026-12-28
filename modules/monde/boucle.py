"""The world layer: run every country, hand each one what the others send it, and start again until they agree.

A country is anything that answers `repondre`. What it receives and returns is the whole interface between a country and
the world. Five things are carried: trade, the interest rate that members of a currency union share, what a union
borrows in its own name for its members, what a currency that moves does to trade and to prices, and the part of one
country's rise in rates that lenders ask of the others on their long borrowing.
Every series holds one value per year of the world's calendar. Trade and activity are fractions away from the country's
own path (0.01 is 1 % more); rates are fractions added to the rate on new borrowing (0.01 is 1 point).

Each year only depends on the same year abroad, so whole paths are exchanged rather than one year at a time.
"""

from dataclasses import dataclass
from typing import Any, Protocol

from modules.monde.changes import Changes
from modules.monde.commerce import RESTE, Matrice


@dataclass(frozen=True)
class Recu:
    exportations: tuple[float, ...]  # what partners buy from the country
    taux: tuple[float, ...]  # what its currency union adds to interest rates
    # A union's own borrowing, as shares of the country's GDP: money received to spend, and its part of the interest.
    transferts: tuple[float, ...] = ()
    contributions: tuple[float, ...] = ()
    # What currencies that move do, beyond the sales above which already count it: purchases abroad that prices add, as
    # a fraction of the country's imports, and consumer prices away from their path.
    achats: tuple[float, ...] = ()
    prix: tuple[float, ...] = ()
    taux_long: tuple[float, ...] = ()  # what another country's rates add to the country's long rate alone


@dataclass(frozen=True)
class Rendu:
    importations: tuple[float, ...]  # what the country's activity makes it buy abroad; prices aside, the world adds them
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
class Emprunt:
    """What a union borrows in its own name and hands to its members to spend. Nothing is repaid over the years run.

    Each member's part is fixed in its own money the year the union borrows, so it weighs less as the member grows.
    """

    montants: tuple[float, ...]  # borrowed each year, share of the union's GDP
    taux: tuple[float, ...]  # the rate each year's borrowing pays from the next year on
    poids: dict[str, float]  # each member's share of the union's GDP
    versements: dict[str, float]  # the share of the money each member receives
    charges: dict[str, float]  # the share of the interest, and of the debt, each member carries
    pib: dict[str, tuple[float, ...]]  # each member's GDP each year, in any unit, before the loan changes anything

    def _porte(self, membre: str, par_an: tuple[float, ...], fin: int) -> float:
        """What the member carries in year `fin` of the borrowings of the years before, share of its GDP that year."""
        pib, cle = self.pib[membre], self.charges[membre] / self.poids[membre]
        return cle * sum(x * pib[i] for i, x in enumerate(par_an[:fin])) / pib[min(fin, len(pib) - 1)]

    def recu(self, membre: str) -> Recu:
        """The member's side, in shares of its own GDP; trade and rates are left empty."""
        annees = range(len(self.montants))
        cle = self.versements[membre] / self.poids[membre]
        dus = tuple(m * t for m, t in zip(self.montants, self.taux, strict=True))
        return Recu((), (), tuple(cle * m for m in self.montants), tuple(self._porte(membre, dus, i) for i in annees))

    def part(self, membre: str) -> tuple[float, ...]:
        """The member's part of the common debt at the end of each year, share of its own GDP."""
        pib, cle = self.pib[membre], self.charges[membre] / self.poids[membre]
        return tuple(cle * sum(m * pib[j] for j, m in enumerate(self.montants[: i + 1])) / pib[i] for i in range(len(pib)))


@dataclass(frozen=True)
class Contagion:
    """A country whose rates lenders watch: part of what its rates gain is asked of the others on their long borrowing.

    The rise is the scenario's own, so nothing here depends on what the countries answer. Those who share the source's
    currency are left out: their rates are not another country's.
    """

    source: str
    hausse: tuple[float, ...]  # the source's rates each year, as a fraction added
    part: float  # points of long rate elsewhere per point at the source
    epargnes: tuple[str, ...] = ()  # the countries it does not reach

    def recu(self, pays: str) -> tuple[float, ...]:
        return tuple(0.0 if pays == self.source or pays in self.epargnes else self.part * x for x in self.hausse)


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
    emprunts: tuple[Emprunt, ...] = (),
    changes: Changes | None = None,
    contagions: tuple[Contagion, ...] = (),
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
    # A common loan is decided once: it does not depend on what the countries answer.
    communs = {c: [e.recu(c) for e in emprunts if c in e.pib] if liens else [] for c in pays}
    recu, paye = (
        {c: tuple(sum(serie) for serie in zip(zero, *(getattr(x, champ) for x in communs[c]), strict=True)) for c in pays}
        for champ in ("transferts", "contributions")
    )
    # Currencies are the scenario's: what they do to trade and prices is known before any country answers.
    en_jeu = changes if liens else None
    vendu, achete, prix = (
        {c: tuple(getattr(en_jeu, f)(c, matrice, i) for i in range(annees)) if en_jeu else zero for c in pays}
        for f in ("exportations", "importations", "prix")
    )
    longs = {c: tuple(sum(x) for x in zip(zero, *(k.recu(c) for k in contagions if liens), strict=True)) for c in pays}
    recus = {c: Recu(vendu[c], zero, recu[c], paye[c], achete[c], prix[c], longs[c]) for c in pays}
    for tour in range(1, tours_max + 1):
        rendus = {c: p.repondre(recus[c]) for c, p in pays.items()}
        if not liens:
            break
        taux = {m: _taux(u, pays, rendus, annees) for u in unions for m in u.poids if m in pays}
        nouveaux = {
            c: Recu(
                tuple(
                    vendu[c][i] + sum(part * rendus[p].importations[i] for p, part in debouches[c].items()) for i in range(annees)
                ),
                taux.get(c, zero),
                recu[c],
                paye[c],
                achete[c],
                prix[c],
                longs[c],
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
    ecarts = _ecarts(pays, matrice, recus, rendus, annees, en_jeu)
    return Monde(recus, rendus, tour, ecarts, sum(matrice.importations(c) for c in pays))


def _taux(union: Union, pays, rendus: dict[str, Rendu], annees: int) -> tuple[float, ...]:
    return tuple(
        union.reaction * sum(p * rendus[m].activite[i] for m, p in union.poids.items() if m in pays) for i in range(annees)
    )


def _ecarts(pays, matrice: Matrice, recus: dict[str, Recu], rendus: dict[str, Rendu], annees: int, changes) -> tuple[float, ...]:
    """Exports as each country was told, the rest of the world's as its buyers ask, against imports as each country says."""
    return tuple(
        sum(matrice.exportations(c) * recus[c].exportations[i] for c in pays)
        + sum(matrice.ventes[RESTE][p] * rendus[p].importations[i] for p in pays)
        + (changes.du_reste(matrice, tuple(pays), i) if changes else 0.0)
        - sum(
            matrice.importations(p) * (rendus[p].importations[i] + (recus[p].achats[i] if recus[p].achats else 0.0)) for p in pays
        )
        for i in range(annees)
    )
