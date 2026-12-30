"""Why a country's projected debt is not the IMF's: its starting point, growth, deficits, or what it borrows beyond them.

Debt as a share of GDP follows from those four and nothing else, so swapping ours for the IMF's one at a time accounts for
the whole gap. It says where to look, not who is right.
"""

from dataclasses import dataclass
from itertools import pairwise

from modules.dette_publique.dynamique import projeter
from modules.dette_publique.scenarios import base, chemin_fmi


@dataclass(frozen=True)
class Ecart:
    """Debts in % of GDP in `annee`, then points of ours above the IMF's that come from each cause."""

    annee: int
    ici: float
    fmi: float
    depart: float
    croissance: float
    deficit: float
    hors_deficit: float


def ecart_au_fmi(nom_pack: str) -> Ecart | None:
    fmi = chemin_fmi(nom_pack)
    if fmi is None:
        return None
    fin = max(fmi.dette)
    d, t = base(nom_pack, fin)
    chemin = projeter(d, t)
    notres = {
        "depart": d.dette / d.pib,
        "croissance": {x.annee: x.croissance for x in chemin},
        "deficit": {x.annee: x.deficit for x in chemin},
        "hors_deficit": dict(zip(t.annees, t.placements or (0.0,) * len(t.annees), strict=True)),
    }
    leurs = {
        "depart": fmi.dette[d.annee],
        "croissance": fmi.croissance,
        "deficit": fmi.deficit,
        "hors_deficit": fmi.hors_deficit(),
    }

    def arrivee(x: dict) -> float:
        ratio = x["depart"]
        for a in t.annees:
            ratio = ratio / (1 + x["croissance"][a]) + x["deficit"][a] + x["hors_deficit"][a]
        return 100 * ratio

    causes = list(leurs)
    etapes = [arrivee({c: (leurs if j < i else notres)[c] for j, c in enumerate(causes)}) for i in range(len(causes) + 1)]
    return Ecart(fin, etapes[0], etapes[-1], *(avant - apres for avant, apres in pairwise(etapes)))
