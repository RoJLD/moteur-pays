"""Debt, rates, activity: a reform that is not paid for ends up making the State borrow at a higher price, and that weighs back.

The circuit runs with fixed rates. Its answer raises or lowers public debt; lenders ask for more when debt is higher
(`reaction_taux` in hypotheses/revue.toml); a higher long rate holds activity back (`frein_taux_activite` in
hypotheses/monde.toml, already used between countries); lost activity costs revenue, which adds to debt. Both figures are read in
studies and neither is fitted here.

The drag is the answer of a whole model, demand included, so it is added to GDP and never sent back through the circuit: it would
count twice. Jobs, prices and the balance before interest stay those of the circuit; debt counts the revenue lost and the interest.
"""

from dataclasses import dataclass

from modules.circuit.modele import Etat
from modules.dette_publique.dynamique import Depart, Reglages, Trajectoire, projeter
from modules.dette_publique.scenarios import base
from modules.monde.essai import hypotheses
from modules.monde.pays import perte
from modules.plans.hypotheses import revue


@dataclass(frozen=True)
class Lien:
    reaction: float  # points of long rate for each point of GDP of debt above the path
    frein: tuple[float, ...]  # % of GDP lost one, two... years after a rise of one point; the last one holds


@dataclass(frozen=True)
class Retour:
    """One year, as departures from the baseline."""

    annee: int
    pib: float  # %, the circuit's answer and the drag together
    dette: float  # points of GDP
    taux: float  # points, on what the State borrows for more than a year
    frein: float  # % of GDP that the rate alone takes away or gives


def lien(cas: str = "central") -> Lien:
    """`cas`: central, bas (no reaction at all) or haut."""
    f = hypotheses()["frein_taux_activite"]
    echelle = f["valeur" if cas == "central" else cas]
    return Lien(revue()["reaction_taux"][cas] / 100, tuple(echelle * x for x in f["long"]))


def boucler(code: str, etats: list[Etat], x: Lien | None = None) -> list[Retour]:
    """The measure starts in the first projected year. A year's rate looks at the debt of the year before, so nothing is circular."""
    depart, t = base(code)
    n, x = min(len(etats), len(t.annees)), x or lien()
    tenus = [*etats[:n], *[etats[n - 1]] * (len(t.annees) - n)]
    sans, primes, pertes = projeter(depart, t), [0.0] * len(t.annees), [0.0] * len(t.annees)
    for i in range(len(t.annees)):
        ratios = _dette(depart, t, tenus, primes, pertes)
        primes[i] = x.reaction * (ratios[i - 1] - sans[i - 1].ratio) if i else 0.0
        pertes[i] = perte(primes, x.frein, i)
    ratios = _dette(depart, t, tenus, primes, pertes)
    return [
        Retour(b.annee, e.pib - 100 * p, 100 * (d - b.ratio), 100 * prime, -100 * p)
        for e, d, b, prime, p in list(zip(tenus, ratios, sans, primes, pertes, strict=True))[:n]
    ]


def _dette(depart: Depart, t: Trajectoire, etats: list[Etat], primes: list[float], pertes: list[float]) -> list[float]:
    prix = [(e.pib_valeur - e.pib) / 100 for e in etats]
    reglages = Reglages(
        # The debt engine takes the balance before any effect on activity, and adds itself the revenue that activity brings.
        solde_an=tuple((e.solde_public - depart.recettes * e.pib) / 100 for e in etats),
        activite_an=tuple(e.pib / 100 - p for e, p in zip(etats, pertes, strict=True)),
        prix_an=tuple((1 + p) / (1 + q) - 1 for p, q in zip(prix, [0.0, *prix], strict=False)),
        taux_long_an=tuple(primes),
    )
    return [a.ratio for a in projeter(depart, t, reglages)]
