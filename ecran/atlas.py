"""Build the atlas: one HTML file with each country's institutions, and what each level of government receives and pays."""

import json
from pathlib import Path

from modules.dette_publique.scenarios import charger_pack
from packs.commun import Dossier
from packs.flux_publics import ECART, SOUS_SECTEURS, raccords
from packs.format import ICI as PACKS
from packs.format import Pack, lire_pack
from packs.rapprochement import rapprocher
from socle.grand_livre import ETAPES
from socle.institutions import Institutions
from socle.nomenclature import commune

ICI = Path(__file__).parent
PAYS = ("fr", "de", "it", "us", "jp", "kr", "br")  # display order
JEU = "comptes_nationaux"
ETAPES_BUDGET = ("budget_execute_2024", "budget_vote_2025", "budget_projet_2026")
NIVEAUX = {
    "fr": {"S1311": "État", "S1313": "Collectivités locales", "S1314": "Sécurité sociale"},
    "us": {"S1311": "État fédéral", "S1312": "États et collectivités"},
    "br": {"S1311": "État fédéral", "S1312": "États fédérés", "S1313": "Communes"},
}


def _institutions(x: Institutions) -> dict:
    def dates(y) -> list[str | None]:
        return [y.debut and y.debut.isoformat(), y.fin and y.fin.isoformat()]

    return {
        "echelons": [[c, e.nom] for c, e in sorted(x.echelons.items(), key=lambda kv: kv[1].rang)],
        "natures": {c: n.nom for c, n in x.natures.items()},
        "roles": {c: r.nom for c, r in x.roles.items()},
        "types": {c: [t.nom, t.inverse] for c, t in x.types_relation.items()},
        "competences": {c: [y.nom, y.parent] for c, y in x.competences.items()},
        "acteurs": {
            c: {
                "nom": a.nom, "nature": a.nature, "echelon": a.echelon, "dates": dates(a), "source": a.source,
                "nombre": a.nombre, "secteur": a.secteur, "compte": x.secteur_de(c),
            }
            for c, a in x.acteurs.items()
        },
        "attributions": [[y.acteur, y.competence, y.role, y.source, dates(y)] for y in x.attributions],
        "relations": [[y.type, y.de, y.vers, y.source, dates(y)] for y in x.relations],
    }  # fmt: skip


def _livres(pack: Pack) -> dict:
    """Every publication but the national accounts, in thousandths of a billion."""
    return {
        code: {
            "nom": j.nom, "source": j.source, "etape": ETAPES[j.etape], "annee": j.annees[-1],
            "flux": [[x.de, x.vers, x.operation, round(x.montant / 1e3, 5), x.detail, x.programme] for x in j.ecritures],
        }
        for code, j in pack.jeux.items()
        if code != JEU
    }  # fmt: skip


def _missions(pack: Pack) -> list[list]:
    """The State's general budget by mission at each stage: name, then spent, voted and proposed amounts."""
    if not pack.programmes or not set(ETAPES_BUDGET) <= set(pack.jeux):
        return []
    total: dict[str, list[float]] = {}
    for i, code in enumerate(ETAPES_BUDGET):
        for x in pack.jeux[code].ecritures:
            lignee = pack.programmes.lignee(x.programme) if x.programme else []
            if lignee and lignee[-1] == "BG":
                total.setdefault(lignee[1], [0.0] * len(ETAPES_BUDGET))[i] += x.montant / 1e3
    noms = pack.programmes.postes
    return sorted(([noms[c].nom, *(round(v, 4) for v in t)] for c, t in total.items()), key=lambda x: -x[-1])


def _rapprochement(code: str, pack: Pack) -> list[dict]:
    chemin = PACKS / code / "rapprochement.toml"
    if not chemin.exists():
        return []
    lignes = rapprocher(pack, chemin.read_text(encoding="utf-8"))
    return [{"nom": x.nom, "budgets": x.budgets / 1e3, "comptes": x.comptes / 1e3, "raisons": x.raisons} for x in lignes]


def _pays(code: str, pack: Pack) -> dict:
    jeu, operations = pack.jeux[JEU], commune("operations")
    echelle, unite = (1e3, "Md") if code not in ("jp", "kr") else (1e6, "mille Md")
    flux: dict[int, list] = {a: [] for a in jeu.annees}
    for x in jeu.ecritures:
        flux[x.annee].append([x.de, x.vers, x.operation, round(x.montant / echelle, 4), int(x.detail == ECART)])
    secteurs = commune("secteurs").postes
    presents = [s for s in SOUS_SECTEURS if any(x.de == s for x in jeu.ecritures)]
    noms = {s: NIVEAUX.get(code, {}).get(s, secteurs[s].nom) for s in presents}
    ensemble = [x for x in raccords(code) if x["secteur"] == "S13" and x["sens"] == "D"]
    fiche = Dossier(PACKS / code / "flux").manifeste()["administrations"]
    return {
        "nom": pack.nom,
        "pib": {a: x.pib / echelle for a, x in charger_pack(code).charger().apu.items() if a in jeu.annees},
        "livres": _livres(pack),
        "programmes": {c: [p.nom, p.parent] for c, p in pack.programmes.postes.items()} if pack.programmes else {},
        "missions": _missions(pack),
        "rapprochement": _rapprochement(code, pack),
        "unite": f"{unite}{pack.monnaie}",
        "niveaux": noms,
        "flux": flux,
        "depense": {x["annee"]: round(x["publie"] / echelle, 4) for x in ensemble},
        "ecarts": {x["annee"]: x["obtenu"] / x["publie"] - 1 for x in ensemble},
        "source": f"{jeu.source}, extrait le {fiche['extrait_le']}",
        "racines": {c: operations.lignee(c)[-1] for c in operations.postes},
        "institutions": _institutions(pack.institutions) if pack.institutions.acteurs else None,
        "lacunes": sum("date" in x for x in pack.institutions.lacunes()),
    }


def _communes(institutions: dict) -> tuple[dict, dict]:
    """The municipalities described as packs of their own, opened like any other institution of their country."""
    acteurs, livres = {}, {}
    for chemin in sorted((PACKS / "fr" / "communes").glob("*/pack.toml")):
        pack, code = lire_pack(chemin.parent), chemin.parent.name
        decrit = _institutions(pack.institutions)
        acteurs[code] = decrit["acteurs"][code]
        institutions["relations"] += [r for r in decrit["relations"] if code in r[1:3]]
        # A city shares the powers of the kind it is a case of.
        modele = pack.institutions.acteurs[code].modele
        institutions["attributions"] += [[code, *a[1:]] for a in institutions["attributions"] if a[0] == modele]
        livres |= {f"{code}_{k}": x for k, x in _livres(pack).items()}
    return acteurs, livres


def donnees() -> dict:
    pays = {code: _pays(code, lire_pack(PACKS / code)) for code in PAYS}
    acteurs, livres = _communes(pays["fr"]["institutions"])
    pays["fr"]["institutions"]["acteurs"] |= acteurs
    pays["fr"]["livres"] |= livres
    return {
        "operations": {c: p.nom for c, p in commune("operations").postes.items()},
        "secteurs": {c: p.nom for c, p in commune("secteurs").postes.items()},
        "pays": pays,
    }


def construire() -> Path:
    # "<" is escaped so that no value can close the script element.
    json_sur = json.dumps(donnees(), ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    page = (ICI / "gabarit_atlas.html").read_text(encoding="utf-8").replace("/*DONNEES*/null", json_sur)
    sortie = ICI.parent / "sorties" / "atlas.html"
    sortie.parent.mkdir(exist_ok=True)
    sortie.write_text(page, encoding="utf-8", newline="\n")
    return sortie
