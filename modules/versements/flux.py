"""Money that moved, one line at a time, added up as entries of the ledger."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from socle.grand_livre import Ecriture

MENAGES, ENTREPRISES = "S1M", "S11"


@dataclass(frozen=True)
class Mouvement:
    jour: date
    de: str  # code of an institution or of a sector
    vers: str
    operation: str
    montant: float  # in units of the currency, below zero when it comes back
    objet: str  # the benefit, the fee: never a person
    programme: str | None = None


def totaliser(mouvements: Iterable[Mouvement]) -> list[Ecriture]:
    """Totals by year, in millions. Nobody is named in them; with very few people a total may still tell."""
    totaux: dict[tuple, float] = {}
    for m in mouvements:
        cle = (m.jour.year, m.de, m.vers, m.operation, m.objet, m.programme)
        totaux[cle] = totaux.get(cle, 0.0) + m.montant
    return [
        Ecriture(annee, de, vers, operation, round(total, 2) / 1e6, detail=objet, programme=programme)
        for (annee, de, vers, operation, objet, programme), total in sorted(totaux.items(), key=lambda x: str(x[0]))
    ]
