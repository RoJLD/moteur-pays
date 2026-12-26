"""What every rule file shares: how it is read, how a share is written, and how time limits are counted.

A rule file is the law of one body, given as data: `nom`, `source`, then fields the module that uses it understands.
"""

import calendar
import tomllib
from dataclasses import dataclass, fields
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path


class Irregularite(ValueError):
    """Something the rules of the body forbid. The message is in French because the person who tried it will read it."""


def lire_fiche(chemin: Path) -> dict:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    for champ in ("nom", "source"):
        if not isinstance(fiche.get(champ), str) or not fiche[champ].strip():
            raise ValueError(f"{chemin.name}: `{champ}` is needed")
    return fiche


def construire(classe: type, valeurs: dict, ou: str):
    """Build a rule from a table, refusing any field it does not know: a misspelt rule must not be ignored."""
    if inconnus := set(valeurs) - {f.name for f in fields(classe)}:
        raise ValueError(f"{ou}: unknown field {', '.join(sorted(inconnus))}")
    try:
        return classe(**valeurs)
    except (TypeError, ValueError) as err:
        raise ValueError(f"{ou}: {err}") from err


def lire_part(valeur: str | int | Fraction) -> Fraction:
    """A share such as "3/5" or "55/100". A decimal number is refused, because it would not be exact."""
    if isinstance(valeur, bool) or not isinstance(valeur, str | int | Fraction):
        raise TypeError(f"write the share {valeur!r} as a fraction, such as '1/2'")
    part = Fraction(valeur)
    if not 0 <= part <= 1:
        raise ValueError(f"{valeur} is not between 0 and 1")
    return part


def atteint(nombre: int, part: Fraction, total: int, strict: bool) -> bool:
    return nombre > part * total if strict else nombre >= part * total


@dataclass(frozen=True)
class Calendrier:
    """The days when nothing falls due. Both are the country's own: weekly rest differs, and holidays are given by date."""

    feries: frozenset[date] = frozenset()
    repos: frozenset[int] = frozenset({5, 6})  # Monday is 0

    def ouvre(self, jour: date) -> bool:
        return jour.weekday() not in self.repos and jour not in self.feries


CALENDRIER_ORDINAIRE = Calendrier()


@dataclass(frozen=True)
class Delai:
    """A time limit. `franc` leaves out the last day too; `report` moves an end on a closed day to the next open one."""

    jours: int = 0
    mois: int = 0
    franc: bool = False
    report: bool = False

    def __post_init__(self):
        for x in (self.jours, self.mois):
            if type(x) is not int or x < 0:
                raise ValueError("a time limit is a whole number of days or months")
        if self.jours and self.mois:
            raise ValueError("give a time limit in days or in months, not both")

    def fin(self, depart: date, calendrier: Calendrier = CALENDRIER_ORDINAIRE, pause: int = 0) -> date:
        """The last day to act, counted from an event whose own day is left out. `pause` is a number of suspended days."""
        rang = depart.month - 1 + self.mois
        annee, mois = depart.year + rang // 12, rang % 12 + 1
        jour = date(annee, mois, min(depart.day, calendar.monthrange(annee, mois)[1]))
        jour += timedelta(days=self.jours + self.franc + pause)
        while self.report and not calendrier.ouvre(jour):
            jour += timedelta(days=1)
        return jour

    def au_plus_tard(self, evenement: date) -> date:
        """The last day to send something that must precede an event, such as a notice of meeting."""
        if self.mois:
            raise ValueError("a time limit before an event is counted in days")
        return evenement - timedelta(days=self.jours + self.franc)


def lire_delai(valeurs: dict | None, ou: str) -> Delai | None:
    return None if valeurs is None else construire(Delai, valeurs, ou)
