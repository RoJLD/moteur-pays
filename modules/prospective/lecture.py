"""What each future asks for, which of its pieces matters most, and whether a reform holds in all of them."""

from dataclasses import dataclass, replace
from itertools import product
from pathlib import Path
from statistics import fmean, pvariance

from modules.generations.modele import DEPART, FIN, lire_population
from modules.prospective.modele import CENTRE, DIMENSIONS, Ajouts, Monde, brut, depense_tenue, effort, mondes, simuler

TOLERANCE = 0.25  # of the published figure


@dataclass(frozen=True)
class Bilan:
    monde: Monde
    pib: float  # % above 2025, in volume
    pib_par_habitant: float  # the same per head
    retraites: float  # % of GDP in FIN
    dette: float
    effort: float  # points of GDP a year for the debt of FIN to be that of DEPART


def _habitants(m: Monde, annee: int) -> float:
    return sum(lire_population("fr")[brut()["demographie"][m.demographie]["population"]][annee - DEPART])


def bilan(m: Monde, ajouts: Ajouts = (), tenue: float | None = None) -> Bilan:
    p = simuler(m, ajouts=ajouts, tenue=tenue)[FIN]
    tete = p.pib * _habitants(m, DEPART) / _habitants(m, FIN)
    return Bilan(m, 100 * (p.pib - 1), 100 * (tete - 1), p.depenses["retraites"], p.dette, effort(m, ajouts=ajouts, tenue=tenue))


def une_par_une() -> dict[str, dict[str, Bilan]]:
    """{dimension: {choice: outcome}}, the two others staying at the centre."""
    return {d: {k: bilan(Monde(x["nom"], **CENTRE | {d: k})) for k, x in brut()[d].items()} for d in DIMENSIONS}


def poids_des_dimensions() -> tuple[dict[str, float], float, float]:
    """({dimension: share of the differences in effort it explains alone}, lowest effort, highest), over every combination.

    Each choice counts once: the share depends on which choices are in prospective.toml, not on how likely they are.
    """
    choix = [list(brut()[d]) for d in DIMENSIONS]
    efforts = {x: effort(Monde("", *x)) for x in product(*choix)}
    total = pvariance(efforts.values())
    parts = {}
    for i, d in enumerate(DIMENSIONS):
        parts[d] = pvariance([fmean(v for x, v in efforts.items() if x[i] == k) for k in choix[i]]) / total
    return parts, min(efforts.values()), max(efforts.values())


def reforme(chemin: Path) -> tuple[str, dict[str, tuple[float, float, float]]]:
    """(name, {world: (points of debt in FIN, effort left without the reform, with it)})."""
    from modules.reformes.reforme import chiffree, lire_reforme, par_poste

    r = chiffree(lire_reforme(chemin))[0]
    if r.plan.pays != "fr":
        raise ValueError(f"{chemin.name}: futures are written for France only")
    ajouts = tuple(sorted(par_poste(r).items()))
    sortie = {}
    for k, m in mondes().items():
        sans, avec = simuler(m), simuler(m, ajouts=ajouts)
        sortie[k] = (avec[FIN].dette - sans[FIN].dette, effort(m), effort(m, sans[DEPART].dette, ajouts))
    return r.plan.nom, sortie


@dataclass(frozen=True)
class Controle:
    nom: str
    publie: float
    obtenu: float
    unite: str
    source: str

    @property
    def tenu(self) -> bool:
        return abs(self.obtenu - self.publie) <= TOLERANCE * abs(self.publie)


def controles() -> list[Controle]:
    stable = Monde("")
    climat = {k: replace(stable, climat=k) for k in ("transition", "rechauffement")}
    # No duties lost: neither study counts them.
    solde = simuler(climat["rechauffement"], tenue=1.0, accises=False)[2050].solde_primaire - simuler(stable)[2050].solde_primaire
    dette = simuler(climat["transition"], accises=False)[2040].dette - simuler(stable)[2040].dette
    obtenus = {"tresor": solde, "pisani": dette}
    return [Controle(x["nom"], x["publie"], obtenus[k], x["unite"], x["source"]) for k, x in brut()["publie"].items()]


def selon_la_depense(m: Monde) -> tuple[float, float]:
    """Effort if all public spending follows the activity lost to the climate, then if none of it does."""
    bas, haut = depense_tenue().plage
    return effort(m, tenue=bas), effort(m, tenue=haut)
