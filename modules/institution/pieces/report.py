"""A result carried over to the next year, or split between accounts as the general meeting decides."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar

from modules.institution.institution import COMPTES, Institution
from modules.institution.statuts import StatutsInstitution


@dataclass(frozen=True, kw_only=True)
class StatutsReport(StatutsInstitution):
    COMPTES_EN_PLUS: ClassVar[tuple[str, ...]] = ("excedent",)


class Report(Institution):
    POINTS_EN_PLUS: ClassVar[dict] = {COMPTES: ((), ("parts",))}

    def _affectation(self, point: dict, resultat: int, repartition) -> Mapping[str, object]:
        return point.get("parts") or {self.statuts.comptes["excedent" if resultat > 0 else "deficit"]: self._signe(resultat)}

    def _absorbe(self) -> int:
        return super()._absorbe() - self.comptes.solde(self.statuts.comptes["excedent"])
