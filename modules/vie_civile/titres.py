"""Identity papers: what they cost at a given age, how long they last, and when to ask for the next one."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche
from modules.versements.creance import Creance, ReglesCreance


@dataclass(frozen=True)
class Tranche:
    prix: float
    perte: float  # price when the former one was lost or stolen
    validite: Delai
    age: int = 0  # from that age

    def __post_init__(self):
        if isinstance(self.validite, dict):
            object.__setattr__(self, "validite", lire_delai(self.validite, "validite"))


@dataclass(frozen=True)
class TypeTitre:
    nom: str
    tranches: tuple[Tranche, ...]

    def __post_init__(self):
        lues = tuple(construire(Tranche, t, self.nom) if isinstance(t, dict) else t for t in self.tranches)
        object.__setattr__(self, "tranches", tuple(sorted(lues, key=lambda t: t.age)))
        if not lues or self.tranches[0].age != 0:
            raise ValueError(f"{self.nom}: the first price starts at age 0")


@dataclass(frozen=True)
class ReglesTitres:
    nom: str
    source: str
    types: dict[str, TypeTitre]
    creance: ReglesCreance

    def __post_init__(self):
        lus = {k: construire(TypeTitre, v, k) if isinstance(v, dict) else v for k, v in self.types.items()}
        object.__setattr__(self, "types", lus)
        if isinstance(self.creance, dict):
            object.__setattr__(self, "creance", construire(ReglesCreance, self.creance, "creance"))


def lire_titres(chemin: Path) -> ReglesTitres:
    return construire(ReglesTitres, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Demande:
    titre: str
    prix: float
    valable_jusquau: date  # if the paper is made on the day of the request
    creance: Creance | None  # nothing is owed for a free one


def demander(regles: ReglesTitres, titre: str, naissance: date, jour: date, perdu: bool = False) -> Demande:
    if titre not in regles.types:
        raise Irregularite(f"Titre inconnu : {titre}. Prévus : {', '.join(regles.types)}")
    if naissance > jour:
        raise Irregularite("La naissance précède la demande")
    age = jour.year - naissance.year - ((jour.month, jour.day) < (naissance.month, naissance.day))
    type_ = regles.types[titre]
    tranche = [t for t in type_.tranches if t.age <= age][-1]
    prix = tranche.perte if perdu else tranche.prix
    creance = Creance(regles.creance, type_.nom, prix, jour) if prix else None
    return Demande(titre, prix, tranche.validite.fin(jour), creance)
