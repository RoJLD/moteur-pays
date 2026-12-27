"""The statutes of a cooperative: shares, sales and how a surplus is shared out (`institution/pieces/`), and its review."""

from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

from modules.institution.pieces.partage import StatutsPartage
from modules.institution.statuts import REGLES
from modules.reglement import Delai, construire, lire_fiche

__all__ = ["REGLES", "StatutsCooperative", "lire_statuts"]


@dataclass(frozen=True, kw_only=True)
class StatutsCooperative(StatutsPartage):
    GESTES_EN_PLUS: ClassVar[dict[str, str]] = {"encaisser": "encaisser et rembourser les parts"}
    DELAIS_EN_PLUS: ClassVar[tuple[str, ...]] = ("revision",)

    revision: Delai | None = None  # time between two reviews by an approved reviewer


def lire_statuts(chemin: Path | str) -> StatutsCooperative:
    """Statutes from a file, or from the name of one of `regles/cooperatives`."""
    chemin = Path(chemin) if str(chemin).endswith(".toml") else REGLES / "cooperatives" / f"{chemin}.toml"
    return construire(StatutsCooperative, lire_fiche(chemin), chemin.name)
