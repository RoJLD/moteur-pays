"""Long futures, until 2070: a climate, a population and a productivity put together, on top of `generations`.

Climate enters by three doors: activity lost to a warmer world, public money for the transition and adaptation, and duties on fuels
that nobody burns any more. The rest (pensions, care, school, debt) is computed by `generations`, year by year and age by age.
"""

import tomllib
from dataclasses import dataclass
from functools import cache
from itertools import pairwise

from modules.circuit.calage import Reaction
from modules.generations.modele import ANNEES, DEPART, FIN, HYPOTHESES, Projection, lire_choix, projeter

DIMENSIONS = ("climat", "demographie", "productivite")
CENTRE = {"climat": "stable", "demographie": "central", "productivite": "centrale"}
PAYS = "fr"
Ajouts = tuple[tuple[str, tuple[float, ...]], ...]


@dataclass(frozen=True)
class Monde:
    nom: str
    climat: str = CENTRE["climat"]
    demographie: str = CENTRE["demographie"]
    productivite: str = CENTRE["productivite"]

    def __post_init__(self):
        for d in DIMENSIONS:
            if getattr(self, d) not in brut()[d]:
                raise ValueError(f"unknown {d} « {getattr(self, d)} », choose among {', '.join(brut()[d])}")


@cache
def brut() -> dict:
    return tomllib.loads((HYPOTHESES / "prospective.toml").read_text(encoding="utf-8"))


@cache
def depense_tenue() -> Reaction:
    x = brut()["depense_tenue"]
    return Reaction("depense_tenue", **{**x, "plage": tuple(x["plage"])})


def mondes() -> dict[str, Monde]:
    return {k: Monde(**x) for k, x in brut()["mondes"].items()}


def _serie(points: dict[str, float] | None) -> tuple[float, ...]:
    """One value a year: straight lines between the years given, flat outside."""
    if not points:
        return (0.0,) * len(ANNEES)
    x = sorted((int(a), float(v)) for a, v in points.items())
    sortie = []
    for annee in ANNEES:
        avant = [p for p in x if p[0] <= annee]
        apres = [p for p in x if p[0] > annee]
        if not avant or not apres:
            sortie.append((avant or apres)[-1 if avant else 0][1])
            continue
        (a, u), (b, v) = avant[-1], apres[0]
        sortie.append(u + (v - u) * (annee - a) / (b - a))
    return tuple(sortie)


def _ajouter(*listes: Ajouts) -> Ajouts:
    total: dict[str, list[float]] = {}
    for liste in listes:
        for poste, valeurs in liste:
            # A series shorter than the horizon holds its last value.
            longue = [valeurs[min(i, len(valeurs) - 1)] for i in range(len(ANNEES))]
            total[poste] = [a + b for a, b in zip(total.get(poste, [0.0] * len(ANNEES)), longue, strict=True)]
    return tuple((k, tuple(v)) for k, v in sorted(total.items()) if any(v))


@cache
def simuler(
    m: Monde,
    leviers: tuple[tuple[str, float], ...] = (),
    ajouts: Ajouts = (),
    tenue: float | None = None,
    accises: bool = True,
) -> Projection:
    """`leviers` and `ajouts` as in `generations.projeter`. `tenue` replaces the choice of prospective.toml.

    Without `accises`, another tax makes up for the duties on fuels, as some studies suppose.
    """
    tenue = depense_tenue().valeur if tenue is None else tenue
    climat, p = brut()["climat"][m.climat], brut()["productivite"][m.productivite]
    c = lire_choix({"productivite": p["croissance"]})
    # A share of GDP lost is a fall in what an hour of work makes: its growth is lower on the way.
    niveau = [1 - x / 100 for x in _serie(climat.get("pertes"))]
    dommages = [0.0, *(100 * (b / a - 1) for a, b in pairwise(niveau))]
    en_plus = [a + b + d for a, b, d in zip(_serie(p.get("en_plus")), _serie(climat.get("productivite")), dommages, strict=True)]
    population = brut()["demographie"][m.demographie]["population"]
    perdues = _serie(climat.get("recettes_perdues") if accises else None)
    couts = [("commun", _serie(climat.get("depenses"))), ("consommation", tuple(-x for x in perdues))]
    if tenue and any(x < 1 for x in niveau):
        # Spending that does not follow weighs more in a smaller GDP. Pensions already do: they are tied to prices.
        sans = projeter(PAYS, c, population)
        couts.append(
            (
                "commun",
                tuple(
                    tenue * (1 / n - 1) * (sum(a.depenses.values()) - a.depenses["retraites"])
                    for n, a in zip(niveau, sans.annees, strict=True)
                ),
            )
        )
    annuelle = tuple(en_plus) if any(en_plus) else ()
    return projeter(PAYS, c, population, leviers, _ajouter(tuple(couts), ajouts), annuelle)


def effort(m: Monde, cible: float | None = None, ajouts: Ajouts = (), tenue: float | None = None) -> float:
    """Points of GDP to find every year, reached over ten years from 2028, for the debt of 2070 to be `cible` (by default, the debt of 2025).

    Debt answers in a straight line to what is levied, since nothing here says how activity reacts to it.
    """
    sans = simuler(m, ajouts=ajouts, tenue=tenue)
    cible = sans[DEPART].dette if cible is None else cible
    avec = simuler(m, (("impots", 1.0),), ajouts, tenue)
    return (sans[FIN].dette - cible) / (sans[FIN].dette - avec[FIN].dette)
