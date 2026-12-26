"""An unpaid bill: the letters the supplier owes, the first day it may act, and what it may do that day."""

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from modules.reglement import Delai, construire, lire_delai, lire_fiche

COUPURE, REDUCTION, RIEN = "coupure", "réduction de puissance", "rien"


@dataclass(frozen=True)
class ReglesImpaye:
    nom: str
    source: str
    attente: Delai  # from the day the bill was due to the first letter
    premier: Delai  # left to pay by the first letter
    second: Delai  # left by the second one
    treve_debut: tuple[int, int]  # month and day: no cut in a main home from then
    treve_fin: tuple[int, int]  # to then, included
    reduction_pendant_treve: bool = True
    reduction_si_cheque: bool = True  # may a holder of the energy voucher have their power reduced during the truce?

    def __post_init__(self):
        for x in ("attente", "premier", "second"):
            if isinstance(valeur := getattr(self, x), dict):
                object.__setattr__(self, x, lire_delai(valeur, x))
        for x in ("treve_debut", "treve_fin"):
            object.__setattr__(self, x, tuple(getattr(self, x)))

    def treve(self, jour: date) -> bool:
        j, debut, fin = (jour.month, jour.day), self.treve_debut, self.treve_fin
        return debut <= j <= fin if debut <= fin else j >= debut or j <= fin


def lire_impaye(chemin: Path) -> ReglesImpaye:
    return construire(ReglesImpaye, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Calendrier:
    premier_courrier: date  # first day it can be sent
    second_courrier: date
    agir: date


def calendrier(r: ReglesImpaye, echeance: date) -> Calendrier:
    """The earliest days, if each letter leaves as soon as it can. A later letter moves all that follows."""
    lendemain = timedelta(days=1)
    premier = r.attente.fin(echeance) + lendemain
    second = r.premier.fin(premier) + lendemain
    return Calendrier(premier, second, r.second.fin(second) + lendemain)


def permis(r: ReglesImpaye, echeance: date, jour: date, principale: bool = True, cheque: bool = False) -> str:
    """The most the supplier may do that day to a customer who neither paid nor agreed on a way to pay."""
    if jour < calendrier(r, echeance).agir:
        return RIEN
    if not principale or not r.treve(jour):
        return COUPURE
    return REDUCTION if r.reduction_pendant_treve and (r.reduction_si_cheque or not cheque) else RIEN
