"""Read plans under every school: the range between schools, what weighs most in it, and the gap with official models."""

from dataclasses import dataclass, replace

from modules.dette_publique.dynamique import Annee
from modules.dette_publique.scenarios import base
from modules.plans.hypotheses import Ecole, ecoles, etudes, leviers, profils, revue
from modules.plans.plan import CALME, Monde, Plan, simuler


@dataclass(frozen=True)
class Fourchette:
    """One figure under every school. No average: the schools are not votes, nor draws of one unknown."""

    par_ecole: dict[str, float]

    @property
    def bas(self) -> tuple[str, float]:
        return min(self.par_ecole.items(), key=lambda x: x[1])

    @property
    def haut(self) -> tuple[str, float]:
        return max(self.par_ecole.items(), key=lambda x: x[1])


def lire(plan: Plan, monde: Monde = CALME, age: str = "publie") -> dict[str, list[Annee]]:
    depuis = base(plan.pays)
    return {code: simuler(plan, e, monde, age, depuis) for code, e in ecoles().items()}


def dette(plan: Plan, annee: int = 2035, monde: Monde = CALME, age: str = "publie") -> Fourchette:
    """Debt in % of GDP in one year."""
    return Fourchette({c: 100 * next(a.ratio for a in t if a.annee == annee) for c, t in lire(plan, monde, age).items()})


def poids(plan: Plan, ecole: Ecole, annee: int = 2035, monde: Monde = CALME) -> list[tuple[str, float, float]]:
    """What the debt of `annee` becomes when one assumption alone goes from one end of its range to the other.

    Largest gap first. The other assumptions keep the school's values.
    """
    depuis = base(plan.pays)

    def fin(e: Ecole = ecole, age: str = "publie", p: Plan = plan, m: Monde = monde) -> float:
        return 100 * next(a.ratio for a in simuler(p, e, m, age, depuis) if a.annee == annee)

    sortie = []
    for levier in dict.fromkeys(m.levier for m in plan.mesures if m.levier != "age"):
        valeurs = [fin(replace(ecole, leviers=ecole.leviers | {levier: p})) for p in profils(levier)]
        sortie.append((levier, min(valeurs), max(valeurs)))
    if any(m.levier == "age" for m in plan.mesures):
        valeurs = [fin(replace(ecole, age=e.age)) for e in ecoles().values()]
        sortie.append(("age", min(valeurs), max(valeurs)))
    r = revue()["reaction_taux"]
    valeurs = [fin(replace(ecole, reaction_taux=v)) for v in (r["bas"], r["haut"])]
    sortie.append(("reaction_taux", min(valeurs), max(valeurs)))
    valeurs = [fin(age=x) for x in ("publie", "demographie")]
    sortie.append(("vieillissement", min(valeurs), max(valeurs)))
    return sorted(sortie, key=lambda x: x[1] - x[2])


@dataclass(frozen=True)
class Comparaison:
    """One published shock: the model is given the GDP path of the study, and must find its public balance."""

    nom: str
    etude: str
    annees: tuple[int, ...]
    publie: tuple[float, ...]
    obtenu: tuple[float, ...]

    @property
    def ecart(self) -> float:
        return max(abs(a - b) for a, b in zip(self.publie, self.obtenu, strict=True))


def comparer_aux_modeles(pays: str = "fr") -> list[Comparaison]:
    """The primary balance after a permanent shock of 1 point of GDP that costs the budget, in points of GDP.

    Only the balance tests the model: the GDP path comes from the study itself.
    """
    recettes = base(pays)[0].recettes
    sortie = []
    for e in etudes().values():
        chocs = [(leviers()[k]["nom"], e["effets"][k], publie) for k, publie in e.get("soldes", {}).items()]
        if m := e.get("melange"):
            chocs.insert(0, (m["nom"], m["effet"], m["solde"]))
        for choc, effet, publie in chocs:
            obtenu = tuple(-1 + recettes * x for x in effet)
            sortie.append(Comparaison(choc, e["titre"], tuple(e["annees"]), tuple(publie), obtenu))
    return sortie
