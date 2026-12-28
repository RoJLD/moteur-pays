"""Grants shared among many: what each gets by kind, and who gains or loses when an envelope moves.

Nothing here names a country or a grant. An envelope that grows or shrinks does so in proportion to what each gets today:
the formula that shares it out is not computed, so nobody enters or leaves a grant.
"""

from bisect import bisect_right
from dataclasses import dataclass


@dataclass(frozen=True)
class Beneficiaire:
    code: str
    nom: str
    habitants: int
    recettes: float  # current receipts, the grants included
    recus: dict[str, float]  # by kind


def deplacer(tous: list[Beneficiaire], variation: dict[str, float]) -> dict[str, float]:
    """What each gains, or loses when negative, once each envelope has moved by an amount."""
    totaux = {s: sum(b.recus[s] for b in tous) for s in variation}
    for s, v in variation.items():
        if totaux[s] <= 0 or totaux[s] + v < 0:
            raise ValueError(f"{s}: an envelope of {totaux[s]:.0f} cannot move by {v:.0f}")
    return {b.code: sum(b.recus[s] * v / totaux[s] for s, v in variation.items()) for b in tous}


@dataclass(frozen=True)
class Groupe:
    """The members of one size, added up."""

    de: int
    a: int | None  # first size of the next group; None for the last
    nombre: int
    habitants: int
    recettes: float
    recus: dict[str, float]
    solde: float
    perdants: int


def par_taille(tous: list[Beneficiaire], soldes: dict[str, float], bornes: list[int]) -> list[Groupe]:
    paquets: list[list[Beneficiaire]] = [[] for _ in bornes]
    for b in tous:
        paquets[bisect_right(bornes, b.habitants) - 1].append(b)
    return [
        Groupe(
            de,
            a,
            len(p),
            sum(b.habitants for b in p),
            sum(b.recettes for b in p),
            {s: sum(b.recus[s] for b in p) for s in tous[0].recus},
            sum(soldes[b.code] for b in p),
            sum(soldes[b.code] < 0 for b in p),
        )
        for de, a, p in zip(bornes, [*bornes[1:], None], paquets, strict=True)
    ]


def combien_font_la_moitie(montants: list[float]) -> int:
    """How many of the largest gains it takes to reach half of all that is gained."""
    gains, cumul = sorted((m for m in montants if m > 0), reverse=True), 0.0
    for i, m in enumerate(gains, 1):
        cumul += m
        if cumul >= sum(gains) / 2:
            return i
    return 0
