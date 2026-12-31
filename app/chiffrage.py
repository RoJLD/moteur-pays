"""Cost a proposal with the simulator, and keep the figures with it.

The file is the one the simulator's page gives: a reform, then the figures of the law it changes. It comes from a member, so it
may hold amounts and figures only. A field that names files on the machine is never followed, and a formula is refused.
"""

import hashlib
import math
import re
import tempfile
import tomllib
from dataclasses import asdict, dataclass, replace
from functools import cache
from pathlib import Path

from modules.circuit.boucle import boucler
from modules.circuit.economie import lire_economie
from modules.deliberation.fabrique import BAREMES, Changement, en_toml, lire_changements
from modules.foyers.cout import pib as pib_courant
from modules.menages.effets import apres_reactions, au_depart, perdants, resumer
from modules.menages.population import construire
from modules.reformes.reforme import activite, chiffree, lire_reforme, selon_les_ecoles
from modules.reglement import Irregularite
from modules.regles.cas_types import JOUR, ecarts, loi_du_pays
from packs.menages import QUINTILES

MESURES_MAX = 20
# How the simulator separates the two files it gives
SECOND_FICHIER = re.compile(r"^# reformes/regles/.*$", re.MULTILINE)


@dataclass(frozen=True)
class Fiche:
    """A file that lives in the group's events rather than on disk: readers only ask for its name and its text."""

    name: str
    texte: str

    def read_text(self, encoding: str = "utf-8") -> str:
        return self.texte


@cache
def _dossier() -> tempfile.TemporaryDirectory:
    """Gone when the app stops. The simulator reads rules from files, so they go through one."""
    return tempfile.TemporaryDirectory(prefix="regles-")


def _en_fichier(changements: list[Changement]) -> Path:
    texte = en_toml("Règles de la réforme", changements, JOUR, "Proposition")
    chemin = Path(_dossier().name) / f"{hashlib.sha256(texte.encode()).hexdigest()}.toml"
    chemin.write_text(texte, encoding="utf-8")
    return chemin


def changements(chiffrage: dict | None) -> list[Changement]:
    """The figures of the law that a costing kept in the group's events changes."""

    def lire(c: dict) -> Changement:
        if c["genre"] == BAREMES:
            c = c | {k: tuple(map(tuple, c[k])) for k in ("avant", "apres")}
        return Changement(**c)

    return [lire(c) for c in (chiffrage or {}).get("regles", ())]


def chiffrer(texte: str) -> dict:
    """What the reform costs, what follows for activity and debt, and who gains or loses, in the last year projected."""
    texte, *suite = SECOND_FICHIER.split(texte, maxsplit=1)
    try:
        contenu = tomllib.loads(texte)
    except tomllib.TOMLDecodeError as e:
        raise Irregularite(f"Ce fichier de réforme n'est pas lisible : {e}") from e
    if contenu.get("cas"):
        raise Irregularite("Ce fichier renvoie à d'autres fichiers. L'app ne chiffre que ce que donne le simulateur")
    if bool(contenu.get("regles")) != bool(suite):
        raise Irregularite("Cette réforme change des règles de la loi : collez aussi le second fichier, à la suite du premier")
    if contenu.get("pays", "fr") != "fr":
        raise Irregularite("Le simulateur ne chiffre pour l'instant que la France")
    regles = lire_changements(suite[0], loi_du_pays("fr"), JOUR) if suite else []
    mesures = contenu.get("mesures", [])
    if not isinstance(mesures, list) or len(mesures) > MESURES_MAX or not (mesures or regles):
        raise Irregularite(f"Un chiffrage contient de 1 à {MESURES_MAX} mesures")
    try:
        fichier = _en_fichier(regles) if regles else None
        lue = lire_reforme(Fiche("réforme", re.sub(r"(?m)^regles\s*=.*$", "", texte)))
        r, cout_regles = chiffree(replace(lue, regles=(fichier,) if fichier else ()))
        annees, etats = activite(r)
        pop, eco = construire(r.plan.pays), lire_economie(r.plan.pays)
        retour = boucler(r.plan.pays, etats)[-1]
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
            "cout_milliards": cout * pib_courant(r.plan.pays) / 1e5,
            "euros": JOUR.year,
            "pib": retour.pib,
            "emploi": etats[-1].emploi,
            "dette": retour.dette,
            "quintiles": [
                [nom, resumer(premier, "quintile")[q][1], resumer(apres, "quintile")[q][1]] for q, nom in QUINTILES.items()
            ],
            "perdants": perdants(premier)[1],
            "ecoles": [[nom, *x] for nom, x in selon_les_ecoles(r).items()],
        }
        if fichier:
            resultat |= {
                "regles": [asdict(c) for c in regles],
                "foyers": [cout_regles.gagnants / 1000, cout_regles.perdants / 1000],  # millions that gain, that lose
                "cas_types": [[cas.nom, gain] for cas, gain, *_ in ecarts(lue.plan.pays, [fichier])],
            }
    except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RuntimeError, OSError) as e:
        raise Irregularite(f"Le simulateur refuse ce fichier : {e}") from e
    # A figure that a rule makes huge is caught here too.
    nombres = [v for v in resultat.values() if isinstance(v, float)] + [x for q in resultat["quintiles"] for x in q[1:]]
    if not all(math.isfinite(x) and abs(x) < 1e6 for x in nombres):
        raise Irregularite("Ces montants sortent de ce que le simulateur sait lire")
    return resultat
