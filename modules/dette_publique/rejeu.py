"""Replay the past: start from one year's debt, apply observed rates, growth and balances, and compare."""

from dataclasses import dataclass

from modules.dette_publique.dynamique import ratio_suivant
from socle.comptes import AnneeAPU


@dataclass(frozen=True)
class AnneeRejouee:
    annee: int
    observe: float
    sans_ajustement: float  # what rates, growth and balances alone explain
    avec_ajustement: float  # with the stock-flow adjustment the statisticians publish


def rejouer(apu: dict[int, AnneeAPU], debut: int, fin: int) -> list[AnneeRejouee]:
    """Stops at the last year whose adjustment is published, when that comes before `fin`."""
    fin = min(fin, max(a for a, x in apu.items() if x.ajustement_publie is not None))
    sans = avec = apu[debut].dette / apu[debut].pib
    sortie = []
    for a in range(debut + 1, fin + 1):
        avant, x = apu[a - 1], apu[a]
        r, g = x.interets / avant.dette, x.pib / avant.pib - 1
        sp = (x.solde + x.interets) / x.pib
        sans = ratio_suivant(sans, r, g, sp, 0.0)
        avec = ratio_suivant(avec, r, g, sp, x.ajustement_publie / x.pib)
        sortie.append(AnneeRejouee(a, x.dette / x.pib, sans, avec))
    return sortie
