"""How a body lets people take part between two votes: petitions, consultations and participatory budgets, as data."""

from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor
from pathlib import Path

from modules.participation.budget import METHODES
from modules.reglement import Delai, construire, lire_delai, lire_fiche, lire_part


@dataclass(frozen=True)
class ReglesPetition:
    seuil: Fraction  # share of those who may sign
    duree: Delai  # how long signatures are collected
    reponse: Delai  # how long the body has to answer once the threshold is reached
    minimum: int = 1  # never fewer signatures than this
    strict: bool = False  # more than the share, or at least the share

    def __post_init__(self):
        object.__setattr__(self, "seuil", lire_part(self.seuil))
        for champ in ("duree", "reponse"):
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, lire_delai(valeur, champ))

    def requis(self, inscrits: int) -> int:
        part = self.seuil * inscrits
        return max(self.minimum, floor(part) + 1 if self.strict else ceil(part))


@dataclass(frozen=True)
class ReglesConsultation:
    reponses_min: int  # under this, nothing is published: a few answers could be traced to people

    def __post_init__(self):
        if type(self.reponses_min) is not int or self.reponses_min < 1:
            raise ValueError("`reponses_min` is a whole number, 1 at least")


@dataclass(frozen=True)
class ReglesBudget:
    methode: str

    def __post_init__(self):
        if self.methode not in METHODES:
            raise ValueError(f"unknown method {self.methode}, choose among {', '.join(METHODES)}")


@dataclass(frozen=True)
class ReglesParticipation:
    nom: str
    source: str
    petition: ReglesPetition
    consultation: ReglesConsultation
    budget: ReglesBudget

    def __post_init__(self):
        classes = {"petition": ReglesPetition, "consultation": ReglesConsultation, "budget": ReglesBudget}
        for champ, classe in classes.items():
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, construire(classe, valeur, champ))


def lire_participation(chemin: Path) -> ReglesParticipation:
    return construire(ReglesParticipation, lire_fiche(chemin), chemin.name)
