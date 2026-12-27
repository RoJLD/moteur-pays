"""The statutes of a cooperative as data: its shares, how a surplus is shared out, and how much it may sell to others."""

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import ClassVar

from modules.institution.statuts import REGLES, StatutsInstitution
from modules.reglement import Delai, construire, lire_fiche, lire_part


@dataclass(frozen=True)
class Parts:
    valeur: int | str  # exact: 20 or "15.50"
    minimum: int = 1
    minimum_organisation: int = 1
    plancher: Fraction | None = None  # the capital stays above this share of the highest it reached

    def __post_init__(self):
        for champ in ("minimum", "minimum_organisation"):
            if type(n := getattr(self, champ)) is not int or n < 1:
                raise ValueError(f"`{champ}`: a member holds one share at least")
        if self.plancher is not None:
            object.__setattr__(self, "plancher", lire_part(self.plancher))


@dataclass(frozen=True)
class Partage:
    reserve: Fraction  # least share of a surplus kept, until the reserves reach the capital
    interet_max: Fraction  # yearly, on the shares
    pertes_sur_reserves: bool = True  # whether the reserves absorb losses before the shares of whoever leaves

    def __post_init__(self):
        for champ in ("reserve", "interet_max"):
            object.__setattr__(self, champ, lire_part(getattr(self, champ)))


@dataclass(frozen=True)
class Clients:
    part_max: Fraction | None = None  # of the sales, to people who are not members; None for no limit

    def __post_init__(self):
        if self.part_max is not None:
            object.__setattr__(self, "part_max", lire_part(self.part_max))


@dataclass(frozen=True, kw_only=True)
class StatutsCooperative(StatutsInstitution):
    GESTES: ClassVar[Mapping[str, str]] = StatutsInstitution.GESTES | {
        "encaisser": "encaisser et rembourser les parts",
        "vendre": "enregistrer les ventes",
    }
    COMPTES: ClassVar[tuple[str, ...]] = ("capital", "banque", "ventes", "legale", "statutaire", "dus", "deficit")
    DELAIS: ClassVar[tuple[str, ...]] = (*StatutsInstitution.DELAIS, "revision")

    parts: Parts
    partage: Partage
    clients: Clients = Clients()
    revision: Delai | None = None  # time between two reviews by an approved reviewer

    def __post_init__(self):
        for champ, classe in (("parts", Parts), ("partage", Partage), ("clients", Clients)):
            self._objet(champ, classe)
        super().__post_init__()

    def _verifier(self) -> None:
        super()._verifier()
        if self.valeur <= 0:
            raise ValueError("parts: a share is worth something")
        if not self.regles_comptables.de_tresorerie(self.comptes["banque"]):
            raise ValueError("comptes: `banque` is not an account of cash or bank")

    @property
    def valeur(self) -> int:
        """What a share is worth, in the smallest unit."""
        return self.regles_comptables.lire_montant(self.parts.valeur)


def lire_statuts(chemin: Path | str) -> StatutsCooperative:
    """Statutes from a file, or from the name of one of `regles/cooperatives`."""
    chemin = Path(chemin) if str(chemin).endswith(".toml") else REGLES / "cooperatives" / f"{chemin}.toml"
    return construire(StatutsCooperative, lire_fiche(chemin), chemin.name)
