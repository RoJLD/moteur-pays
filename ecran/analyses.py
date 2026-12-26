"""What the simulator page needs beyond the circuit: poverty, departments, branches, and worlds until 2070.

As for the circuit, the page holds answers and not the models. The model of branches is not linear, so its answer to public purchases is
a curve drawn through five solutions; a carbon tax has three, one per price offered.
"""

from modules.equilibre.lecture import essayer
from modules.equilibre.modele import Choc, Equilibre, lire_choix
from modules.foyers.echantillon import hypotheses
from modules.foyers.niveaux import PAUVRE, TYPES, niveau, publies
from modules.menages.effets import AU_CHOIX, CLES, EN_ARGENT, Part
from modules.prospective.lecture import bilan
from modules.prospective.modele import mondes, simuler
from modules.territoires.lecture import ANNEE_BRANCHES, argent, carbone, effets, region
from modules.territoires.modele import lire_departements
from socle.branches import BRANCHES

PRIX_CARBONE = (50, 100, 200)
# Public consumption and public works, in points of GDP: enough to draw a curve of the second degree in both.
ACHATS = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1))


def _arrondi(x: float, chiffres: int = 6) -> float:
    return float(f"{x:.{chiffres}g}")


def _par_branche(q: Equilibre) -> dict[str, list[float]]:
    prix = [p / q.prix_menages for p in q.prix]
    return {
        k: [_arrondi(100 * (x - 1)) for x in v] for k, v in (("production", q.production), ("emplois", q.emplois), ("prix", prix))
    }


def _lieux(choc: Choc) -> dict:
    q = essayer("fr", lire_choix(), choc, ANNEE_BRANCHES)
    rien = [0.0] * len(lire_departements())
    return _par_branche(q) | {
        "pib": _arrondi(100 * (q.pib - 1)),
        "departements": [_arrondi(e.part_des_emplois) for e in effets(rien, choc)],
    }


def territoires_js() -> dict:
    d, base = lire_departements(), effets([0.0] * len(lire_departements()), Choc())
    parts = {
        m: {cle: [_arrondi(x) for x in argent([Part(m, 1.0, cle)])] for cle in (CLES if m in AU_CHOIX else ("actuelle",))}
        for m in EN_ARGENT
    }
    # A share given by amounts for each group follows, in each department, the number of people of each fifth.
    return {
        "lignes": [
            [x.nom, region(x), round(x.personnes), _arrondi(e.revenu), round(e.emplois_depart)]
            for x, e in zip(d, base, strict=True)
        ],
        "cinquiemes": [[_arrondi(x.personnes * c) for c in x.cinquiemes] for x in d],
        "argent": parts,
        "carbone": [_arrondi(x) for x in carbone(1.0, False)],
        "annee": ANNEE_BRANCHES,
        "branches": [BRANCHES[b] for b in essayer("fr", lire_choix(), Choc(), ANNEE_BRANCHES).economie.branches],
        "achats": [_lieux(Choc(depense=x, investissement=y)) for x, y in ACHATS],
        "taxes": {p: _lieux(Choc(carbone=float(p))) for p in PRIX_CARBONE},
    }


def niveaux_js(pays: str) -> dict:
    p = publies(pays)
    return {
        "types": TYPES,
        "noms": {k: t["nom"] for k, t in p["types"].items()},
        "personnes": {t: p["types"][t]["personnes"] for t in dict.fromkeys(TYPES.values())},
        "courbes": {t: niveau(t, pays).valeurs() for t in dict.fromkeys(TYPES.values())},
        "hausse": hypotheses()["croissance_revenus"]["central"],
        "pauvre": PAUVRE,
        "annee": p["annee"],
        "publie": p["ensemble"]["pauvrete"],
    }


def mondes_js() -> list[dict]:
    """Seven futures without the reform. `pente`: points of debt in 2070 that one point of GDP found every year takes away."""
    sortie = []
    for m in mondes().values():
        b = bilan(m)
        pente = b.dette - simuler(m, (("impots", 1.0),)).annees[-1].dette
        sortie.append(
            {
                "nom": m.nom,
                "pib": b.pib_par_habitant,
                "retraites": b.retraites,
                "dette": b.dette,
                "effort": b.effort,
                "pente": pente,
            }
        )
    return sortie
