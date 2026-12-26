"""How long each kind of document is kept, from which date, and what happens next. The schedule of a body is given as data."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.reglement import Delai, construire, lire_delai, lire_fiche

ELIMINER, CONSERVER, TRIER = "eliminer", "conserver", "trier"
SORTS = {ELIMINER: "à éliminer", CONSERVER: "à garder pour toujours", TRIER: "à trier : garder ou éliminer"}


@dataclass(frozen=True)
class Serie:
    nom: str
    depart: str  # the event that starts the time, in the words of whoever files the document
    source: str
    duree: Delai | None = None  # none: kept for ever
    sort: str = CONSERVER  # once the time is over
    reserve: bool = False  # only for those who keep the archives, such as payslips

    def __post_init__(self):
        if isinstance(self.duree, dict):
            object.__setattr__(self, "duree", lire_delai(self.duree, "duree"))
        if self.sort not in SORTS:
            raise ValueError(f"unknown outcome {self.sort}, choose among {', '.join(SORTS)}")
        if self.duree is None and self.sort != CONSERVER:
            raise ValueError("what is never due can only be kept")

    def echeance(self, depart: date | None) -> date | None:
        """The last day it must be kept. None while the time has not started, or if it never ends."""
        return self.duree.fin(depart) if self.duree and depart else None


@dataclass(frozen=True)
class ReglesConservation:
    nom: str
    source: str
    series: dict[str, Serie]

    def __post_init__(self):
        lues = {k: s if isinstance(s, Serie) else construire(Serie, s, f"series.{k}") for k, s in self.series.items()}
        object.__setattr__(self, "series", lues)
        if not lues:
            raise ValueError("at least one kind of document is needed")


def lire_conservation(chemin: Path) -> ReglesConservation:
    return construire(ReglesConservation, lire_fiche(chemin), chemin.name)
