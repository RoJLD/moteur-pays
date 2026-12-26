"""Cost a proposal with the simulator, and keep the figures with it.

The file is the one the simulator's page gives. It comes from a member, so it may only hold amounts: a field that names other
files on the machine is refused.
"""

import math
import tomllib
from dataclasses import dataclass

from modules.circuit.economie import lire_economie
from modules.circuit.lecture import dette
from modules.menages.effets import apres_reactions, au_depart, perdants, pib, resumer
from modules.menages.population import construire
from modules.reformes.reforme import activite, lire_reforme, selon_les_ecoles
from modules.reglement import Irregularite
from packs.menages import QUINTILES

MESURES_MAX = 20


@dataclass(frozen=True)
class Fiche:
    """A file that lives in the group's events rather than on disk: readers only ask for its name and its text."""

    name: str
    texte: str

    def read_text(self, encoding: str = "utf-8") -> str:
        return self.texte


def chiffrer(texte: str) -> dict:
    """What the reform costs, what follows for activity and debt, and who gains or loses, in the last year projected."""
    try:
        contenu = tomllib.loads(texte)
    except tomllib.TOMLDecodeError as e:
        raise Irregularite(f"Ce fichier de réforme n'est pas lisible : {e}") from e
    if contenu.get("cas") or contenu.get("regles"):
        raise Irregularite("Ce fichier change des règles de la loi. L'app ne chiffre pour l'instant que des montants")
    if contenu.get("pays", "fr") != "fr":
        raise Irregularite("Le simulateur ne chiffre pour l'instant que la France")
    mesures = contenu.get("mesures")
    if not isinstance(mesures, list) or not 1 <= len(mesures) <= MESURES_MAX:
        raise Irregularite(f"Un chiffrage contient de 1 à {MESURES_MAX} mesures")
    try:
        r = lire_reforme(Fiche("réforme", texte))
        annees, etats = activite(r)
        pop, eco = construire(r.plan.pays), lire_economie(r.plan.pays)
        parts = r.montants(annees[-1])
        premier, apres = au_depart(pop, parts), apres_reactions(pop, eco, etats[-1], parts)
        cout = sum(p.montant for p in parts)
        resultat = {
            "nom": r.plan.nom,
            "hypothese": r.plan.hypothese,
            "pays": r.plan.pays,
            "annee": annees[-1],
            "annee_menages": pop.annee,
            "cout_points": cout,
            "cout_milliards": cout * pib(pop) / 1e5,
            "pib": etats[-1].pib,
            "emploi": etats[-1].emploi,
            "dette": dette(r.plan.pays, etats)[-1][1],
            "quintiles": [
                [nom, resumer(premier, "quintile")[q][1], resumer(apres, "quintile")[q][1]] for q, nom in QUINTILES.items()
            ],
            "perdants": perdants(premier)[1],
            "ecoles": [[nom, *x] for nom, x in selon_les_ecoles(r).items()],
        }
    except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RuntimeError, OSError) as e:
        raise Irregularite(f"Le simulateur refuse ce fichier : {e}") from e
    nombres = [v for v in resultat.values() if isinstance(v, float)] + [x for q in resultat["quintiles"] for x in q[1:]]
    if not all(math.isfinite(x) and abs(x) < 1e6 for x in nombres):
        raise Irregularite("Ces montants sortent de ce que le simulateur sait lire")
    return resultat
