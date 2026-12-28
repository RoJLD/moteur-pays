"""Who holds whose public debt: what a country's interest pays to its partners' residents, and what they stand to lose.

A reading of the countries' results, not a link: holders are assumed to keep their share of each debt, to be paid the
debt's average rate, and the countries' relative sizes are held at the year of the table. No country is named here.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Creances:
    annee: int
    parts: dict[str, dict[str, float]]  # parts[holder][issuer]: share of the issuer's public debt; a silent holder is absent
    tailles: dict[str, float]  # each country's GDP that year, in one currency
    dettes: dict[str, float]  # each country's public debt that year, share of its GDP

    def _echelle(self, detenteur: str, emetteur: str) -> float:
        """From a share of the issuer's GDP to a share of the holder's, for the part of the debt the holder has."""
        return self.parts[detenteur][emetteur] * self.tailles[emetteur] / self.tailles[detenteur]

    def recu(self, detenteur: str, emetteur: str, verse: tuple[float, ...]) -> tuple[float, ...]:
        """`verse` is the interest the issuer pays, share of its GDP; the result is a share of the holder's GDP."""
        return tuple(self._echelle(detenteur, emetteur) * x for x in verse)

    def exposition(self, detenteur: str, emetteur: str) -> float:
        """What the holder has of the issuer's debt, share of the holder's GDP."""
        return self._echelle(detenteur, emetteur) * self.dettes[emetteur]

    def reevaluation(self, detenteur: str, emetteur: str, cours_detenteur: float, cours_emetteur: float) -> float:
        """What the holder gains when currencies move, share of its GDP, were the whole debt in the issuer's currency."""
        return self.exposition(detenteur, emetteur) * ((1 + cours_emetteur) / (1 + cours_detenteur) - 1)

    def de_l_etranger(self, emetteur: str) -> float:
        """The share of the issuer's debt held by all the known holders together."""
        return sum(p[emetteur] for p in self.parts.values() if emetteur in p)
