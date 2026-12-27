"""The statutes of an association: fees, gifts, and a result carried over. See `institution/pieces/`."""

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from modules.institution.pieces.cotisations import Periode, StatutsCotisations, Tarif
from modules.institution.pieces.dons import Recus, StatutsDons
from modules.institution.pieces.report import StatutsReport
from modules.institution.statuts import REGLES
from modules.reglement import construire, lire_fiche

__all__ = ["GESTES", "REGLES", "Periode", "Recus", "Statuts", "Tarif", "lire_statuts"]


@dataclass(frozen=True, kw_only=True)
class Statuts(StatutsCotisations, StatutsDons, StatutsReport):
    GESTES_EN_PLUS: ClassVar[dict[str, str]] = {"encaisser": "appeler et encaisser les cotisations et les dons"}


GESTES = Statuts.GESTES


def lire_statuts(chemin: Path | str) -> Statuts:
    """Statutes from a file, or from the name of one of `regles/associations`."""
    chemin = Path(chemin) if str(chemin).endswith(".toml") else REGLES / "associations" / f"{chemin}.toml"
    return construire(Statuts, lire_fiche(chemin), chemin.name)
