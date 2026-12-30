"""Build the exploration screen: one HTML file holding every country's extracts, the model, the settings and the checks."""

import json
from dataclasses import asdict
from pathlib import Path
from types import ModuleType

from ecran.simulateur import donnees_simulateur
from modules.dette_publique.controles import TOLERANCE_REJEU, bilan, controler, mention
from modules.dette_publique.parametres import PERIMETRES, SECTIONS, Parametres, lire_parametres
from modules.dette_publique.rejeu import rejouer
from modules.dette_publique.scenarios import RACINE, au_taux_du_marche, base, charger_pack, lancer, multiplicateurs
from modules.plans.branches import annee_des_branches, filieres, poids_des_usages, prix_de_la_tonne
from modules.plans.hypotheses import Ecole, ecoles, etudes, leviers, profils, revue
from modules.plans.lecture import comparer_aux_modeles
from modules.plans.plan import SERIES, Monde, assiettes, mondes, plans, vieillissement
from packs.structure import INDICATEURS, structure
from packs.structure import PAYS as PAYS_STRUCTURE
from socle.comptes import INSTRUMENTS_QUI_A_QUI, SECTEURS, Comptes

ICI = Path(__file__).parent
PAYS = ("fr", "de", "it", "us", "jp", "kr", "br")  # display order; each country's colour is set in gabarit.html


def _unite(c: Comptes) -> tuple[float, int]:
    """Millions per displayed unit, and decimals kept: a won or a yen is worth too little for billions to be readable."""
    return (1e6, 3) if c.apu[max(c.apu)].pib > 1e8 else (1e3, 1)


def _definition(code: str, pack: ModuleType, perimetre: str) -> dict:
    """What depends on how debt is counted."""
    c = pack.charger(perimetre)
    echelle, decimales = _unite(c)

    def md(x: float | None) -> float | None:
        return None if x is None else round(x / echelle, decimales)

    rejeu = rejouer(c.apu, 2015, max(c.apu))
    ecarts = [(x.dette - c.apu[a - 1].dette + x.solde) / x.pib for a, x in c.apu.items() if a >= 2016]
    # The published adjustment only covers a country's own definition; the other one is rebuilt from net borrowing.
    origine = pack.ORIGINE_AJUSTEMENT if perimetre == pack.PERIMETRES[0] else "tiré des emprunts nets des comptes financiers"
    return {
        "ajustement": origine,
        "depart": asdict(base(code, p=Parametres(perimetre=perimetre))[0]),
        "ratios": {a: r for a, r in c.ratios.items() if a >= 2010},
        "emprunt_passe": sum(ecarts) / len(ecarts),
        "rejeu": [asdict(x) for x in rejeu],
        "rejeu_exact": max(abs(x.avec_ajustement - x.observe) for x in rejeu) <= TOLERANCE_REJEU,
        "detenteurs": {a: {n: md(v) for n, v in d.items()} for a, d in c.detenteurs.items() if a >= 2010},
        "sous_secteurs": {a: {pack.SOUS_SECTEURS[s]: md(v[1]) for s, v in x.items()} for a, x in c.sous_secteurs.items()},
    }


def _pays(code: str) -> dict:
    """What does not depend on it."""
    pack = charger_pack(code)
    c, calibrage, controles = pack.charger(), pack.toml("calibrage.toml"), controler(code)
    echelle, decimales = _unite(c)

    def md(x: float | None) -> float | None:
        return None if x is None else round(x / echelle, decimales)

    manifestes = [pack.manifeste()] + ([pack.OCDE.manifeste()] if hasattr(pack, "OCDE") else [])
    return {
        "nom": pack.NOM,
        "unite": ("Md" if echelle == 1e3 else "mille Md") + pack.MONNAIE,
        "echelle": echelle,
        "mention": mention(controles),
        "bilan": bilan(controles),
        "controles": [
            {"nom": x.nom, "etat": x.etat, "origine": x.origine, "lignes": [asdict(y) for y in x.lignes]} for x in controles
        ],
        "trajectoire": asdict(base(code)[1]),
        "marche": asdict(marche) if (marche := au_taux_du_marche(code)) else None,
        "definitions": {p: _definition(code, pack, p) for p in pack.PERIMETRES},
        "pib": {a: md(x.pib) for a, x in c.apu.items()},
        "flux": {
            a: {
                s: [md(v) for v in (f.revenu, f.consommation, f.investissement, f.transferts, f.solde, f.solde_financier)]
                for s, f in secteurs.items()
            }
            for a, secteurs in c.flux.items()
        },
        "stocks": {
            a: {s: {i: [md(v) for v in paire] for i, paire in x.items()} for s, x in secteurs.items()}
            for a, secteurs in c.stocks.items()
        },
        "qui": {
            a: {i: {d: {e: md(v) for e, v in x.items()} for d, x in lignes.items()} for i, lignes in m.items()}
            for a, m in c.qui_a_qui.items()
        },
        "calibrage": {k: v for k, v in calibrage.items() if k in {*SECTIONS, "prix_indexation"}},
        "sources": [
            {"titre": f["titre"], "producteur": f["producteur"], "source": f["source"], "date": f["extrait_le"]}
            for m in manifestes
            for f in m.values()
        ],
    }


def _comparaison(p: Parametres) -> dict:
    """One settings file applied to every country that publishes its debt that way."""
    pays, absents = {}, []
    for code in PAYS:
        if not p.disponible(charger_pack(code)):
            absents.append(charger_pack(code).NOM)
            continue
        depart, trajectoire = base(code, p=p)
        pays[code] = {
            "definition": p.perimetre_de(charger_pack(code)),
            "depart": asdict(depart),
            "trajectoire": asdict(trajectoire),
        }
    return {"nom": p.nom, "raison": p.raison, "pays": pays, "absents": absents}


def donnees() -> dict:
    scenarios = [lancer(p) for p in sorted((RACINE / "scenarios").glob("*.toml"))]
    scenarios.sort(key=lambda s: (s.reglages.effort, s.reglages.taux))  # the baseline first
    reglages = [lire_parametres(p, list(PAYS)) for p in sorted((RACINE / "parametres").glob("*.toml"))]
    # One definition for all comes first, the one that covers most countries ahead; each country's own comes last.
    reglages.sort(key=lambda p: -sum(p.disponible(charger_pack(code)) for code in PAYS))
    return {
        "secteurs": SECTEURS,
        "instruments": INSTRUMENTS_QUI_A_QUI,
        "definitions": PERIMETRES,
        "multiplicateurs": list(multiplicateurs().values()),
        "scenarios": [{"nom": s.nom, "hypothese": s.hypothese, "reglages": asdict(s.reglages)} for s in scenarios],
        "comparaisons": [_comparaison(p) for p in (*reglages, Parametres())],
        "pays": {code: _pays(code) for code in PAYS},
    }


def ecole_js(e: Ecole) -> dict:
    """A school as ecran/plans.js reads it."""
    return asdict(e)


def monde_js(m: Monde, annees: tuple[int, ...]) -> dict:
    """A world as ecran/plans.js reads it: one value per year."""
    r = revue()
    return {
        "code": m.code,
        "nom": m.nom,
        "description": m.description,
        **{k: [m.series.get(k, {}).get(a, 0.0) for a in annees] for k in SERIES},
        "part_indexee": r["part_indexee"]["central"] / 100,
        "repercussion_prix": r["repercussion_prix"]["central"] / 100 if m.repercussion_prix is None else m.repercussion_prix,
    }


def donnees_plans(pays: str = "fr") -> dict:
    """Everything the page of plans needs to compute them again in the browser."""
    depart, t = base(pays)
    c, s = charger_pack(pays).charger(), structure(pays)
    tableaux = {code: structure(code).tableau_de_bord() for code in PAYS_STRUCTURE}
    return {
        "pays": charger_pack(pays).NOM,
        "mention": mention(controler(pays)),
        "depart": asdict(depart),
        "trajectoire": asdict(t),
        "ratios": {a: r for a, r in c.ratios.items() if a >= 2010},
        "leviers": leviers(),
        "assiettes": assiettes(pays),
        "annee_assiettes": max(set(s.depenses()) & set(s.impots()) & set(c.apu)),
        "poids": {k: asdict(p) for k, p in poids_des_usages(pays).items()},
        "filieres": [asdict(f) for f in filieres(pays)],
        "prix_tonne": prix_de_la_tonne(pays),
        "annee_branches": annee_des_branches(pays),
        "ecoles": [ecole_js(e) for e in ecoles().values()],
        "etudes": {k: {"titre": e["titre"], "url": e["url"], "lecture": e.get("lecture", ""), "deduit": e.get("melange", {}).get("deduit")} for k, e in etudes().items() if k != "age"},
        "profils": {k: [asdict(p) for p in profils(k)] for k in leviers() if k != "age"},
        "revue": revue(),
        "mondes": [monde_js(m, t.annees) for m in mondes().values()],
        "ages": {
            "publie": {**_fiche_age(pays, "publie"), "postes": vieillissement(pays, "publie", t.annees)},
            "demographie": {**_fiche_age(pays, "demographie"), "postes": vieillissement(pays, "demographie", t.annees)},
            "aucun": {"nom": "Ne pas en tenir compte", "source": "", "limite": "", "postes": {}},
        },
        "plans": [{"code": k, **asdict(p)} for k, p in plans().items()],
        "modeles": [{**asdict(x), "ecart": x.ecart} for x in comparer_aux_modeles(pays)],
        "indicateurs": {
            k: {
                "nom": nom, "unite": unite,
                "pays": {charger_pack(code).NOM: [max(x[k]), x[k][max(x[k])]] for code, x in tableaux.items() if x[k]},
            }
            for k, (nom, unite, _) in INDICATEURS.items()
        },
    }  # fmt: skip


def _fiche_age(pays: str, lecture: str) -> dict:
    f = charger_pack(pays).toml("vieillissement.toml")[lecture]
    return {k: f[k] for k in ("nom", "source", "limite")}


def _page(gabarit: str, scripts: tuple[str, ...], valeurs: dict, nom: str) -> Path:
    # "<" is escaped so that no value can close the script element.
    json_sur = json.dumps(valeurs, ensure_ascii=False, separators=(",", ":"), default=str).replace("<", "\\u003c")
    code = "\n".join((ICI / x).read_text(encoding="utf-8") for x in scripts)
    page = (ICI / gabarit).read_text(encoding="utf-8").replace("/*MOTEUR*/", code).replace("/*DONNEES*/null", json_sur)
    sortie = ICI.parent / "sorties" / nom
    sortie.parent.mkdir(exist_ok=True)
    sortie.write_text(page, encoding="utf-8", newline="\n")
    return sortie


def construire() -> Path:
    return _page("gabarit.html", ("moteur.js",), donnees(), "index.html")


def construire_plans() -> Path:
    return _page("plans.html", ("moteur.js", "plans.js"), donnees_plans(), "plans.html")


def construire_simulateur() -> Path:
    scripts = ("moteur.js", "plans.js", "regles.js", "foyers.js", "simulateur.js", "analyses.js")
    return _page("simulateur.html", scripts, donnees_simulateur(), "simulateur.html")
