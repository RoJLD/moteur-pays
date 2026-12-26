"""What trade did after a ban or an agreement: with the partner, against everyone else, and through its neighbours.

It is an observation, not an effect: a crisis, a price or an order of aircraft moves these figures too.
"""

from dataclasses import dataclass
from datetime import date
from functools import cache

from packs.aide_commerce.donnees import DECLARANTS, DOSSIER, MONDE, annees, vendu

EUROPEENS = ("fr", "de", "it")
SENS = {"baisse": -1, "hausse": 1}


@dataclass(frozen=True)
class Episode:
    nom: str
    date: date
    partenaire: str
    avant: int
    apres: int
    attendu: str
    source: str
    detours: tuple[str, ...] = ()

    def __post_init__(self):
        if self.attendu not in SENS:
            raise ValueError(f"{self.nom}: `attendu` is {' or '.join(SENS)}")
        if not self.avant <= self.date.year <= self.apres or self.avant == self.apres:
            raise ValueError(f"{self.nom}: the event is not between the two years")
        if manquantes := {self.avant, self.apres} - set(annees()):
            raise ValueError(f"{self.nom}: no trade in {', '.join(map(str, sorted(manquantes)))}")


@dataclass(frozen=True)
class Constat:
    """Relative changes between the two years; amounts in millions of dollars."""

    ventes: float
    ventes_ailleurs: float
    achats: float
    achats_ailleurs: float
    perdu: float  # sales to the partner, after minus before
    detours: float  # sales to its neighbours above what they would be had they followed everyone else

    @property
    def ecart(self) -> float:
        """Sales to the partner against sales to everyone else."""
        return (1 + self.ventes) / (1 + self.ventes_ailleurs) - 1

    @property
    def ecart_achats(self) -> float:
        return (1 + self.achats) / (1 + self.achats_ailleurs) - 1


@cache
def episodes() -> dict[str, Episode]:
    brut = DOSSIER.toml("episodes.toml")
    return {k: Episode(**{**v, "detours": tuple(v.get("detours", ()))}) for k, v in brut.items()}


def constater(e: Episode, pays: str) -> Constat:
    nous, autres = DECLARANTS[pays], (e.partenaire, *e.detours)

    def lire(sens: int, eux: str) -> tuple[float, float]:
        a, b = (vendu(*(nous, eux)[::sens], annee) for annee in (e.avant, e.apres))
        if not a or not b:
            raise ValueError(f"{e.nom}: no trade between {nous} and {eux} in {e.avant} or {e.apres}")
        return a, b

    def ailleurs(sens: int) -> float:
        """Everyone but the partner and its neighbours."""
        avant, apres = lire(sens, MONDE)
        for p in autres:
            a, b = lire(sens, p)
            avant, apres = avant - a, apres - b
        return apres / avant - 1

    (v0, v1), (a0, a1) = lire(1, e.partenaire), lire(-1, e.partenaire)
    reste = ailleurs(1)
    detours = sum(b - a * (1 + reste) for a, b in (lire(1, p) for p in e.detours))
    return Constat(v1 / v0 - 1, reste, a1 / a0 - 1, ailleurs(-1), v1 - v0, detours)
