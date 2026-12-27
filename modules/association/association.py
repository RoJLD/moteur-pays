"""An association from day to day: fees, gifts and receipts, and a result carried over. Each is a piece of `institution/pieces/`."""

from datetime import date
from pathlib import Path

from modules.association.statuts import Statuts
from modules.institution.institution import BUDGET, COMPTES, DISCUSSION, ELECTION, RESOLUTION, Reunion, lire_institution
from modules.institution.pieces.cotisations import TARIFS, Appel, Cotisations
from modules.institution.pieces.dons import Dons
from modules.institution.pieces.encaissements import Don
from modules.institution.pieces.report import Report

__all__ = ["BUDGET", "COMPTES", "DISCUSSION", "ELECTION", "RESOLUTION", "TARIFS", "Appel", "Association", "Don", "Reunion"]


class Association(Cotisations, Dons, Report):
    def adherer(
        self, jour: date, fiche: dict | str, tarif: str, auteur: str, montant=None, distincte: bool = False
    ) -> str:  # fmt: skip
        """Enrol a member and call the first fee. `montant` is for a member who gives more, where the fee allows it."""
        return super().adherer(jour, fiche, {"tarif": tarif, "montant": montant}, auteur, distincte=distincte)


def lire_association(dossier: Path, statuts: Statuts, institution: str) -> Association:
    return lire_institution(Association, dossier, statuts, institution)
