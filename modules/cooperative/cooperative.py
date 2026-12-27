"""A cooperative from day to day: shares, sales, a surplus shared out, and a review from time to time.

The money is in the pieces of `institution/pieces/`; only the review is written here.
"""

from datetime import date
from pathlib import Path

from modules.cooperative.statuts import StatutsCooperative
from modules.institution.institution import d_un_bloc, lire_institution
from modules.institution.pieces.partage import Partage
from modules.reglement import Irregularite


class Cooperative(Partage):
    def __init__(self, statuts: StatutsCooperative, institution: str):
        super().__init__(statuts, institution)
        self.revue: date | None = None  # last review

    @d_un_bloc
    def noter_revision(self, jour: date, reference: str, auteur: str) -> None:
        """Note that an approved reviewer checked that it works as a cooperative should."""
        self._exiger(auteur, "declarer", jour)
        if not reference.strip():
            raise Irregularite("Une révision porte la référence de son rapport")
        self._noter(jour, "revision", auteur, reference=reference)

    def _a_revision(self, c: dict, jour: date) -> None:
        self.revue = jour

    def _taches(self, jour: date) -> list[tuple[date | None, str]]:
        s, taches = self.statuts, super()._taches(jour)
        if s.revision and ((limite := s.revision.fin(self.revue or self._fondation())) - jour).days <= 180:
            taches.append((limite, "Faire faire la révision coopérative"))
        return taches


def lire_cooperative(dossier: Path, statuts: StatutsCooperative, institution: str) -> Cooperative:
    return lire_institution(Cooperative, dossier, statuts, institution)
