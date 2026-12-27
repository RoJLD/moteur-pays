"""The statutes of an association as data: fees, who votes, who runs it, and which rule files it borrows for the rest."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import ClassVar

from modules.institution.statuts import REGLES, StatutsInstitution
from modules.reglement import Delai, construire, lire_fiche

GESTES = StatutsInstitution.GESTES | {"encaisser": "appeler et encaisser les cotisations et les dons"}
TRENTE_JOURS, AUCUN_DELAI = Delai(jours=30), Delai()


@dataclass(frozen=True)
class Tarif:
    nom: str
    montant: int | str  # exact: 40 or "12.50"
    age_min: int | None = None
    age_max: int | None = None
    organisation: bool = False  # for an organisation, not a person
    libre: bool = False  # the member may give more

    @property
    def selon_age(self) -> bool:
        return self.age_min is not None or self.age_max is not None


@dataclass(frozen=True)
class Periode:
    """What a fee covers."""

    mois: int = 12
    debut: tuple[int, int] | None = None  # month and day it starts for all; None, the day each member joins

    def __post_init__(self):
        if type(self.mois) is not int or self.mois < 1:
            raise ValueError("a period lasts a whole number of months")
        if self.debut is not None:
            object.__setattr__(self, "debut", tuple(self.debut))
            date(2001, *self.debut)
            if 12 % self.mois:
                raise ValueError("periods that start on a fixed day must fit in a year")

    def fin(self, debut: date) -> date:
        """The first day after it."""
        return Delai(mois=self.mois).fin(debut)

    def contenant(self, jour: date) -> date:
        """The first day of the period of someone who joins that day."""
        if self.debut is None:
            return jour
        debut = date(jour.year - 1, *self.debut)
        while (suivant := self.fin(debut)) <= jour:
            debut = suivant
        return debut


@dataclass(frozen=True)
class Recus:
    """Receipts that give donors a tax relief."""

    habilitee: bool = False  # whether the association may issue any
    cotisations: bool = False  # whether fees count, when members get nothing in return


@dataclass(frozen=True, kw_only=True)
class Statuts(StatutsInstitution):
    GESTES: ClassVar[Mapping[str, str]] = GESTES
    COMPTES: ClassVar[tuple[str, ...]] = ("cotisations", "dons", "excedent", "deficit")
    DELAIS: ClassVar[tuple[str, ...]] = (*StatutsInstitution.DELAIS, "echeance", "tolerance")

    tarifs: dict[str, Tarif]
    periode: Periode = Periode()
    echeance: Delai = TRENTE_JOURS
    tolerance: Delai = AUCUN_DELAI
    relances: tuple[int, ...] = ()
    appel_comptabilise: bool = False
    recus: Recus = Recus()

    def __post_init__(self):
        self._objets("tarifs", Tarif)
        self._objet("periode", Periode)
        self._objet("recus", Recus)
        object.__setattr__(self, "relances", tuple(sorted(self.relances)))
        super().__post_init__()

    def _verifier(self) -> None:
        if not self.tarifs:
            raise ValueError("an association needs at least one fee, even of 0")
        super()._verifier()
        for code in self.tarifs:
            self.montant(code)

    def _selon_age(self) -> bool:
        return super()._selon_age() or any(t.selon_age for t in self.tarifs.values())

    def montant(self, tarif: str) -> int:
        if (m := self.regles_comptables.lire_montant(self.tarifs[tarif].montant)) < 0:
            raise ValueError(f"tarifs.{tarif}: a fee is not negative")
        return m


def lire_statuts(chemin: Path | str) -> Statuts:
    """Statutes from a file, or from the name of one of `regles/associations`."""
    chemin = Path(chemin) if str(chemin).endswith(".toml") else REGLES / "associations" / f"{chemin}.toml"
    return construire(Statuts, lire_fiche(chemin), chemin.name)
