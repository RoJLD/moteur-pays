"""How long a body keeps what it knows of people, and whom they can turn to, as data."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.reglement import Delai, construire, lire_delai, lire_fiche


@dataclass(frozen=True)
class ReglesViePrivee:
    nom: str
    source: str
    journal_acces: Delai  # each line of the access log
    courrier: Delai  # an exchange of letters, once it has ended
    sauvegardes: int  # daily copies kept: someone erased stays in them until the last one goes
    demandes: Delai | None = None  # a request, once it was answered and no appeal is awaited
    autorite: str = ""  # who hears complaints in this country
    base: str = ""  # why the body may keep these data, in the words of its law

    def __post_init__(self):
        for champ in ("journal_acces", "courrier", "demandes"):
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, lire_delai(valeur, champ))
        if type(self.sauvegardes) is not int or self.sauvegardes < 1:
            raise ValueError("`sauvegardes` is a number of copies, 1 at least")


def lire_vie_privee(chemin: Path) -> ReglesViePrivee:
    return construire(ReglesViePrivee, lire_fiche(chemin), chemin.name)


def passe(delai: Delai, depart: str, jour: date) -> bool:
    """Whether what started that day has been kept long enough."""
    return delai.fin(date.fromisoformat(depart[:10])) < jour


def en_mots(delai: Delai) -> str:
    return f"{delai.mois} mois" if delai.mois else f"{delai.jours} jours"
