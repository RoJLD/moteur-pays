"""What the simulator page needs to compute a reform by itself: the circuit, forty kinds of households, and the dated rules.

The circuit is linear: the effect of a reform is the sum of the effects of its steps, each scaled by its amount and shifted to
its year. The page therefore holds the answer to one point of each measure, not the model.
"""

import ast
from dataclasses import asdict

from ecran.analyses import mondes_js, niveaux_js, territoires_js
from modules.circuit.boucle import lien
from modules.circuit.calage import TOLERANCE, lire_comportements, lire_variantes
from modules.circuit.economie import lire_economie
from modules.circuit.modele import MESURES, simuler
from modules.circuit.trimestre import (
    PAR_AN,
    RYTHMES,
    comportements,
    ecarts_publies,
    lire_multiplicateurs,
    lire_reglages,
    multiplicateur,
    simuler_trimestres,
)
from modules.dette_publique.scenarios import base, charger_pack
from modules.dsge.lecture import reponse
from modules.dsge.modele import lire_choix
from modules.dsge.modele import simuler as simuler_dsge
from modules.foyers.cout import NOMS, SEUIL
from modules.foyers.cout import pib as pib_des_regles
from modules.foyers.echantillon import AGE_RSA, hypotheses, lire_echantillon
from modules.generations.lecture import NAISSANCES, selon_la_naissance
from modules.generations.modele import DEPART
from modules.menages.effets import AU_CHOIX, CLES, HORS_SALAIRES, Part, apres_reactions, au_depart, pib
from modules.menages.population import construire
from modules.plans.hypotheses import ecoles, leviers
from modules.plans.plan import assiettes, vieillissement
from modules.reformes.reforme import CORRESPONDANCES, Reforme, poste, reformes
from modules.regles.cas_types import JOUR, lire_cas_types, loi_du_pays
from modules.regles.legislation import Legislation
from packs.menages import QUINTILES, TYPES

SUIVIS = ("pib", "emploi", "prix_consommation", "solde_public", "pib_valeur")
SUIVIS_TRIMESTRE = SUIVIS[:4]
# Shown first on the page; every other figure of the law can be added.
VEDETTES = (
    "rsa_base", "prime_bonification", "prime_part", "af_deux", "aspa_seul", "aspa_couple",
    "csg_non_deductible", "vieillesse_plafonnee", "reduction_grande", "plafond_demi_part",
)  # fmt: skip
SYMBOLES = {
    ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/",
    ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!=",
}  # fmt: skip


def _court(x: float) -> float:
    return float(f"{x:.9g}")


def noyaux(pays: str) -> dict:
    """One point of GDP of each measure: activity year after year, then euros gained by each group of households."""
    eco, c, pop = lire_economie(pays), lire_comportements(), construire(pays)
    n = len(base(pays)[1].annees)
    activite, apres, depart = {}, {}, {}
    for m in MESURES:
        etats = simuler(eco, c, {m: (1.0,)}, n)
        activite[m] = {x: [_court(getattr(e, x)) for e in etats] for x in SUIVIS}
        apres[m] = [[_court(e.argent) for e in apres_reactions(pop, eco, etat, [Part(m, 1.0)])] for etat in etats]
        effets = {cle: au_depart(pop, [Part(m, 1.0, cle)]) for cle in (CLES if m in AU_CHOIX else ("actuelle",))}
        depart[m] = {cle: [_court(e.argent) for e in x] for cle, x in effets.items()}
    anticipe = {m: list(zip(*reponse(pays, [(m, 0, 1.0)], n), strict=True)) for m in MESURES}
    for m, (pib_, heures) in anticipe.items():
        activite[m] |= {"pib_dsge": [_court(x) for x in pib_], "emploi_dsge": [_court(x) for x in heures]}
    services = [_court(e.services) for e in au_depart(pop, [Part("fonctionnement", 1.0)])]
    return {"activite": activite, "depart": depart, "apres": apres, "services": services}


def noyaux_trimestriels(pays: str) -> dict:
    """The same answers to one point of each measure, quarter by quarter, with speeds a third slower and faster beside."""
    eco, n, sortie = lire_economie(pays), len(base(pays)[1].annees), {}
    for m in MESURES:
        un = {m: (1.0,)}
        etats = {r: simuler_trimestres(eco, comportements(r), un, n) for r in RYTHMES}
        noms = {r: "" if r == "central" else f"_{r}" for r in RYTHMES}
        sortie[m] = {x + noms[r]: [_court(getattr(e, x)) for e in etats[r]] for x in SUIVIS_TRIMESTRE for r in RYTHMES}
        anticipe = simuler_dsge(pays, lire_choix(), un, n, par_trimestre=True)
        sortie[m] |= {f"{x}_dsge": [_court(getattr(e, x)) for e in anticipe] for x in ("pib", "emploi")}
    return sortie


def valeur_trimestres(pays: str) -> dict:
    """How the page draws the quarters, and what they are worth beside published figures."""
    k, r = lire_multiplicateurs(), lire_reglages()
    return {
        "montres": PAR_AN * r["annees_montrees"],
        "annees": r["annees_montrees"],
        "marge": r["marge"],
        "tolerance": TOLERANCE,
        "variantes": len(lire_variantes()),
        "ecarts": ecarts_publies(pays),
        "source": k.source,
        "multiplicateurs": [
            {"trimestres": n, "central": c, "bas": b, "haut": h, "trouve": _court(multiplicateur(pays, n))}
            for n, c, b, h in zip(k.trimestres, k.central, k.bas, k.haut, strict=True)
        ],
    }


def naissances(pays: str) -> dict:
    """One point of GDP of each measure from each year on: euros won over the rest of life by year of birth, points of debt in 2070."""
    annees, sortie = base(pays)[1].annees, {}
    for m, part in dict.fromkeys(CORRESPONDANCES.values()):
        cle, signe = poste(m, part)
        if cle not in sortie:
            series = [(0.0,) * (a - DEPART) + (signe,) for a in annees]
            lus = [selon_la_naissance(pays, {cle: s}) for s in series]
            sortie[cle] = [[_court(x) for x in (*effets.values(), points)] for effets, points in lus]
    postes = {m: {"actuelle": poste(m, "actuelle")[0], "retraites": poste(m, "retraites")[0]} for m in MESURES}
    return {"annees": NAISSANCES, "effets": sortie, "postes": postes}


def arbre(n: ast.expr) -> list:
    """A formula, already checked when it was read, as lists that ecran/regles.js walks through."""
    match n:
        case ast.Constant():
            return ["nb", float(n.value)]
        case ast.Name():
            return ["nom", n.id]
        case ast.Attribute():
            return ["groupe", n.value.id, n.attr]
        case ast.BinOp():
            return ["op", SYMBOLES[type(n.op)], arbre(n.left), arbre(n.right)]
        case ast.UnaryOp():
            return ["neg" if isinstance(n.op, ast.USub) else "non", arbre(n.operand)]
        case ast.BoolOp():
            return ["et" if isinstance(n.op, ast.And) else "ou", *map(arbre, n.values)]
        case ast.IfExp():
            return ["si", arbre(n.test), arbre(n.body), arbre(n.orelse)]
        case ast.Compare():
            return ["compare", [SYMBOLES[type(o)] for o in n.ops], [arbre(x) for x in (n.left, *n.comparators)]]
        case ast.Call():
            sur_un_nom = n.func.id in ("bareme", "somme", "compte")
            return ["appel", n.func.id, n.args[0].id if sur_un_nom else None, [arbre(a) for a in n.args[sur_un_nom:]]]
    raise AssertionError(n)


def loi_js(loi: Legislation) -> dict:
    """The rules in force on the day of the typical households."""

    def texte(t, contenu) -> dict:
        v = t.au(JOUR)
        return {"nom": t.nom, "unite": t.unite, "source": v.source, "lien": v.lien, "valeur": contenu(v.contenu)}

    return {
        "entites": {k: e.membres for k, e in loi.entites.items()},
        "donnees": {k: {"entite": d.entite, "defaut": d.defaut} for k, d in loi.donnees.items()},
        "parametres": {k: texte(t, float) for k, t in loi.parametres.items()},
        "baremes": {k: texte(t, list) for k, t in loi.baremes.items()},
        "regles": {k: texte(t, lambda f: arbre(f.arbre)) | {"entite": t.entite} for k, t in loi.regles.items()},
    }


def _ecarts_de_regles(r: Reforme) -> dict:
    """The figures and scales a reform changes. Changed formulas would need the page to be rebuilt: none so far."""
    avant, apres = loi_js(loi_du_pays(r.plan.pays)), loi_js(loi_du_pays(r.plan.pays, *r.regles))
    if any(apres["regles"][k]["valeur"] != avant["regles"].get(k, {}).get("valeur") for k in apres["regles"]):
        raise ValueError(f"{r.plan.nom}: the page changes figures, not formulas")
    return {
        genre: {k: v["valeur"] for k, v in apres[genre].items() if v["valeur"] != avant[genre][k]["valeur"]}
        for genre in ("parametres", "baremes")
    }


def reforme_js(r: Reforme) -> dict:
    mesures = [asdict(m) | {"part": cle} for m, cle in zip(r.plan.mesures, r.parts, strict=True)]
    return {"nom": r.plan.nom, "hypothese": r.plan.hypothese, "mesures": mesures, "regles": _ecarts_de_regles(r)}


def foyers_js(pays: str) -> dict:
    """The sample of modules/foyers, so that the page can cost any change of figures.

    Applying the law to all of them is the slowest step: the page does it itself, once, when a figure of the law first changes.
    """
    champs = (
        "poids", "union", "salaire_1", "salaire_2", "pension_1", "pension_2", "age_1", "age_2", "enfants", "autres_1", "autres_2",
        "capital", "demi_parts", "aide_logement", "effectif_50", "unites", "type", "heberge",
    )  # fmt: skip
    deux = lambda v: (*v, *([0] * (2 - len(v))))
    lignes = [
        (
            m.poids, m.union, *deux(m.salaires), *deux(m.pensions), *deux(m.ages), m.enfants, *deux(m.autres), m.capital,
            m.demi_parts, int(m.aide_logement), int(m.effectif_50), m.unites, m.type, int(m.genre == "heberge"),
        )
        for m in lire_echantillon(pays)
    ]  # fmt: skip
    h = hypotheses()
    return {
        "champs": champs,
        "lignes": lignes,
        "recours": {
            "rsa": h["recours_rsa"]["central"],
            "minimum_vieillesse": h["recours_minimum_vieillesse"]["central"],
            "prime": h["recours_prime"],
        },
        "part_privee": h["part_privee"]["central"],
        "age_rsa": AGE_RSA,
        "seuil": SEUIL,
        "pib": pib_des_regles(pays),
        "debut": JOUR.year + 1,
        "noms": NOMS,
    }


def donnees_simulateur(pays: str = "fr") -> dict:
    depart, t = base(pays)
    pop = construire(pays)
    vieux = vieillissement(pays, "publie", t.annees).values()
    return {
        "pays": charger_pack(pays).NOM,
        "depart": asdict(depart),
        "trajectoire": asdict(t),
        "vieux": [sum(p[i] for p in vieux) / 100 for i in range(len(t.annees))],
        "leviers": {k: v for k, v in leviers().items() if k in CORRESPONDANCES},
        "assiettes": assiettes(pays),
        "correspondances": CORRESPONDANCES,
        "hors_salaires": HORS_SALAIRES,
        "parts": CLES,
        "ecoles": [asdict(e) for e in ecoles().values()],
        "lien": asdict(lien()),
        "lien_haut": asdict(lien("haut")),
        "noyaux": noyaux(pays),
        "trimestres": noyaux_trimestriels(pays),
        "valeur_trimestres": valeur_trimestres(pays),
        "naissances": naissances(pays),
        "groupes": [[g.quintile, g.type, g.menages, g.unites, _court(g.revenu)] for g in pop.groupes],
        "annee_menages": pop.annee,
        "pib_menages": pib(pop),
        "quintiles": QUINTILES,
        "types": TYPES,
        "loi": loi_js(loi_du_pays(pays)),
        "foyers": foyers_js(pays),
        "niveaux": niveaux_js(pays),
        "territoires": territoires_js(),
        "mondes": mondes_js(),
        "jour": JOUR,
        "vedettes": VEDETTES,
        "cas_types": {k: asdict(c) for k, c in lire_cas_types(pays).items()},
        # A reform with its own reactions needs the circuit itself: only the command line reads it.
        "reformes": {k: reforme_js(r) for k, r in reformes().items() if not r.reactions and r.plan.pays == pays},
    }
