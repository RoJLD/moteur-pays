"""What a target such as "3.5 % of GDP by 2035" costs, year by year, and what it does to the debt if nothing pays for it."""

from dataclasses import dataclass

from modules.dette_publique.dynamique import projeter
from modules.dette_publique.scenarios import base
from modules.plans.lecture import Fourchette, dette
from modules.plans.plan import Mesure, Plan
from modules.regalien.lecture import derniere_annee, domaines, part_du_pib
from packs.structure import PAYS


@dataclass(frozen=True)
class Trajectoire:
    depart: float  # % of GDP
    annee_depart: int | None  # None when the starting point was given
    points: dict[int, float]  # share of GDP aimed at, each year
    montants: dict[int, float]  # millions more than with a constant share, at the prices of the year
    dettes: Fourchette | None  # points of GDP added in the last projected year, by school; None where plans do not run


def viser(pays: str, domaine: str, cible: float, fin: int, debut: int = 2027, depart: float | None = None) -> Trajectoire:
    """Equal steps from `debut` to `fin`, then the share holds."""
    annee_depart = None
    if depart is None:
        annee_depart = derniere_annee(pays)
        depart = part_du_pib(pays, domaines()[domaine].fonctions, annee_depart)
        if depart is None:
            raise ValueError(f"« {domaines()[domaine].nom} » n'est pas publié à part pour ce pays : donner depart=")
    debut_dette, t = base(pays)
    if not t.annees[0] <= debut <= fin <= t.annees[-1]:
        raise ValueError(f"La projection va de {t.annees[0]} à {t.annees[-1]}")
    duree, ecart = fin - debut + 1, cible - depart
    pibs = {a.annee: a.pib for a in projeter(debut_dette, t)}
    points = {a: depart + ecart * min(a - debut + 1, duree) / duree for a in t.annees if a >= debut}
    montants = {a: (x - depart) / 100 * pibs[a] for a, x in points.items()}
    dettes = None
    if pays in PAYS:
        # Only France has published the cost of ageing: elsewhere it is left out on both sides.
        plan, age = Plan("", "", (Mesure("fonctionnement", -ecart, debut, duree),), pays), "publie" if pays == "fr" else "aucun"
        avec, sans = (dette(p, t.annees[-1], age=age).par_ecole for p in (plan, Plan("", "", pays=pays)))
        dettes = Fourchette({c: avec[c] - sans[c] for c in avec})
    return Trajectoire(depart, annee_depart, points, montants, dettes)
