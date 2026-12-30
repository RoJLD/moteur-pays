"""How wrong the debt would have been, a few years out, for whoever knew growth and balances but not the rest.

A projection lets the debt rise by the deficit alone, plus what the country is known to borrow to hold assets. Here that
assumption is tried on every past year, with the growth and the balances that came: what is left is what the debt gained
or lost outside the deficit. So this measures one error among several, and a forecast would add those on growth and balances.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from statistics import mean

from socle.comptes import AnneeAPU

RECENTES = 5  # years over which the recent pace is taken
RECUL_MINIMAL = 4  # years needed before a starting year


@dataclass(frozen=True)
class Erreur:
    """In points of GDP."""

    ecart_moyen: float
    biais: float  # above zero when the debt was projected too high
    essais: int


def hors_deficit(apu: dict[int, AnneeAPU]) -> dict[int, float]:
    """What the debt gained beyond the deficit each year, share of GDP."""
    return {a: (x.dette - apu[a - 1].dette + x.solde) / x.pib for a, x in apu.items() if a - 1 in apu}


def _prolonger(apu: dict[int, AnneeAPU], depart: int, horizon: int, ajout: float, depots: float = 0.0) -> float:
    ratio = apu[depart].dette / apu[depart].pib
    for a in range(depart + 1, depart + horizon + 1):
        recul_pib = apu[a - 1].pib / apu[a].pib
        ratio = ratio * recul_pib - apu[a].solde / apu[a].pib + ajout + depots * (1 - recul_pib)
    return ratio


def _erreur(ecarts: Iterable[float]) -> Erreur:
    points = [100 * e for e in ecarts]
    return Erreur(mean(map(abs, points)), mean(points), len(points))


def recul(apu: dict[int, AnneeAPU], horizon: int, depots: dict[int, float] | None = None) -> dict[str, Erreur]:
    """The error under each assumption: the deficit alone, or the pace of the years just before added to it.

    With `depots`, the government's cash and deposits as a share of GDP, a third one: it borrows what keeps that share where
    it stood at the start.
    """
    passe = hors_deficit(apu)
    departs = [a for a in sorted(apu) if a + horizon in apu and sum(x <= a for x in passe) >= RECUL_MINIMAL]
    if not departs:
        raise ValueError("not enough years to look back")

    def ecart(depart: int, ajout: float, garde: float = 0.0) -> float:
        fin = apu[depart + horizon]
        return _prolonger(apu, depart, horizon, ajout, garde) - fin.dette / fin.pib

    def rythme(depart: int) -> float:
        return mean([passe[a] for a in sorted(passe) if a <= depart][-RECENTES:])

    essais = {
        "deficit_seul": _erreur(ecart(a, 0.0) for a in departs),
        "rythme_recent": _erreur(ecart(a, rythme(a)) for a in departs),
    }
    if depots is not None:
        essais["depots_gardes"] = _erreur(ecart(a, 0.0, depots[a]) for a in departs)
    return essais
