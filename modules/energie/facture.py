"""A regulated electricity bill, and how much of it is tax."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from pathlib import Path

from modules.reglement import Irregularite, construire, lire_fiche, lire_part


@dataclass(frozen=True)
class Grille:
    depuis: date
    abonnement: Mapping[int, float]  # power in kVA to the yearly price, tax included
    kwh: Mapping[int, float]  # power in kVA to the price of one kWh, tax included
    accise: float  # by kWh, before VAT
    tva: Fraction

    def __post_init__(self):
        object.__setattr__(self, "tva", lire_part(self.tva))
        for x in ("abonnement", "kwh"):
            object.__setattr__(self, x, {int(k): v for k, v in getattr(self, x).items()})
        if self.abonnement.keys() != self.kwh.keys():
            raise ValueError("`abonnement` and `kwh` give a price for the same powers")


@dataclass(frozen=True)
class Tarif:
    nom: str
    source: str
    grilles: tuple[Grille, ...]

    def __post_init__(self):
        lues = [construire(Grille, g, "grilles") if isinstance(g, dict) else g for g in self.grilles]
        object.__setattr__(self, "grilles", tuple(sorted(lues, key=lambda g: g.depuis)))


def lire_tarif(chemin: Path) -> Tarif:
    return construire(Tarif, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Facture:
    total: float
    tva: float
    accise: float

    @property
    def energie_et_reseau(self) -> float:
        """What pays for the electricity and the grid, and a small levy on the grid charge that the price does not tell."""
        return round(self.total - self.tva - self.accise, 2)


def facturer(tarif: Tarif, debut: date, fin: date, puissance: int, kwh: float) -> Facture:
    """`fin` is the first day not billed. The price of the first day holds throughout."""
    if fin <= debut or kwh < 0:
        raise Irregularite("Une facture porte sur des jours et des kilowattheures")
    grilles = [g for g in tarif.grilles if g.depuis <= debut]
    if not grilles:
        raise Irregularite(f"Aucun prix connu avant le {tarif.grilles[0].depuis:%d/%m/%Y}")
    g = grilles[-1]
    if any(debut < x.depuis < fin for x in tarif.grilles):
        raise Irregularite("Le prix change pendant la période : faire deux factures")
    if puissance not in g.kwh:
        raise Irregularite(f"Puissance sans prix : {puissance} kVA. Prévues : {', '.join(map(str, g.kwh))}")
    total = round(g.abonnement[puissance] * (fin - debut).days / 365 + g.kwh[puissance] * kwh, 2)
    return Facture(total, tva=round(total * float(g.tva / (1 + g.tva)), 2), accise=round(g.accise * kwh, 2))
