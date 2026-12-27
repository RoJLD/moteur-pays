"""Which mergers must be notified to the competition authority, and the last day it has to answer."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, construire, lire_fiche


@dataclass(frozen=True)
class Partie:
    """A group that takes part, with its yearly turnover before tax."""

    nom: str
    mondial: float
    national: float
    detail: float = 0.0  # the part of `national` made in retail trade


@dataclass(frozen=True)
class Seuil:
    nom: str
    depuis: date
    mondial: float  # exceeded by all the parties together
    national: float  # exceeded by at least `parties` of them, each
    parties: int = 2
    jusqua: date | None = None  # last day it applies
    detail: bool = False  # `national` counts retail trade only


@dataclass(frozen=True)
class ReglesConcurrence:
    nom: str
    source: str
    seuils: tuple[Seuil, ...]
    phases: tuple[int, ...]  # working days of each stage of the examination
    non_couvert: str = ""

    def __post_init__(self):
        object.__setattr__(
            self, "seuils", tuple(construire(Seuil, s, "seuils") if isinstance(s, dict) else s for s in self.seuils)
        )
        object.__setattr__(self, "phases", tuple(self.phases))


def lire_concurrence(chemin: Path) -> ReglesConcurrence:
    return construire(ReglesConcurrence, lire_fiche(chemin), chemin.name)


def seuils_franchis(regles: ReglesConcurrence, jour: date, parties: Sequence[Partie]) -> list[str]:
    """Why the merger must be notified before it is carried out. Empty when it need not be."""
    return [
        s.nom
        for s in regles.seuils
        if s.depuis <= jour <= (s.jusqua or date.max)
        and sum(p.mondial for p in parties) > s.mondial
        and sum((p.detail if s.detail else p.national) > s.national for p in parties) >= s.parties
    ]


def limite(
    regles: ReglesConcurrence, dossier_complet: date, phase: int = 1, calendrier: Calendrier = CALENDRIER_ORDINAIRE
) -> date:
    """The last day of a stage, in working days. Without the country's holidays in `calendrier`, it falls a little early."""
    reste, jour = sum(regles.phases[:phase]), dossier_complet
    while reste:
        jour += timedelta(days=1)
        reste -= calendrier.ouvre(jour)
    return jour
