"""France's private economy: what households, companies, banks and non-profits receive and pay.

`python -m packs.fr.economie` downloads the extracts into `packs/fr/economie/extraits/`.
`niveau_economie()` turns them into one level of the map of flows, in the format that `ecran/carte.py` checks. What is drawn, its
names and its groups are in `economie/economie.toml`: a line added there needs no change here.

Two tables of the national accounts are joined. The accounts by sector give what each receives and pays; household spending by
purpose details one of their lines. A sector's two sides meet on what it lends or borrows, which is published too.
"""

from collections import defaultdict
from functools import cache
from pathlib import Path

from packs.commun import Dossier
from packs.ocde import PackOCDE, table

DOSSIER = Dossier(Path(__file__).parent / "economie")
PAYS = "FRA"
SEUIL = 5e-4  # half a million euros: below, a flow is a rounding
COTES = {"entrees": ("C", "e", 0), "sorties": ("D", "s", 2)}  # side of the accounts, first letter of a code, column


@cache
def _fiche() -> dict:
    return DOSSIER.toml("economie.toml")


def _tables() -> dict[str, tuple[str, str, str]]:
    f, c = _fiche(), _fiche()["consommation"]
    operations = {o for cote in COTES for p in f[cote].values() for o in p["operations"]} | {f["solde"]["operation"]}
    listes = {
        "secteurs": "+".join(f["secteurs"]),
        "operations": "+".join(sorted(operations)),
        "transactions": "+".join([c["total"], *c["plus"], *c["moins"]]),
    }
    return {nom: (t["titre"], t["jeu"], t["cle"].format(**listes)) for nom, t in f["tables"].items()}


def extraire() -> None:
    fiches = {}
    for nom in (tables := _tables()):
        observations, x = table(nom, PAYS, _fiche()["debut"], tables)
        fiches[nom] = DOSSIER.figer(nom, [y for y in observations if y[2] and float(y[2])], x)
        print(f"{nom}: {fiches[nom]['observations']} observations")
    DOSSIER.ecrire_manifeste(fiches)


def _lire(nom: str, *champs: str) -> dict[tuple, float]:
    """(year, then these dimensions) -> billions of euros."""
    v: dict[tuple, float] = {}
    for x in PackOCDE(DOSSIER.racine, PAYS, {}).lire(nom):
        cle = (x["annee"], *(x.get(c, "_T") for c in champs))
        if v.setdefault(cle, x["valeur"] / 1e3) != x["valeur"] / 1e3:
            raise ValueError(f"{nom}: several values for {cle}")
    return v


@cache
def comptes() -> dict[tuple[int, str, str, str], float]:
    """(year, sector, C received or D paid, operation) -> billions of euros."""
    return _lire("secteurs", "SECTOR", "ACCOUNTING_ENTRY", "TRANSACTION")


@cache
def _achats() -> dict[int, dict[str, float]]:
    """What households buy each year, by the finest purposes published, less what they have in common with tourists."""
    c, sortie = _fiche()["consommation"], defaultdict(dict)
    v = _lire("consommation", "TRANSACTION", "EXPENDITURE")
    codes = {e for _, _, e in v if e != "_T"}
    fins = {e for e in codes if not any(x != e and x.startswith(e) for x in codes)}
    for (annee, transaction, usage), montant in v.items():
        if transaction == c["total"] and usage in fins:
            sortie[annee][usage] = montant
        elif transaction in c["plus"]:
            sortie[annee][transaction] = montant
        elif transaction in c["moins"]:
            sortie[annee][transaction] = -montant
    return dict(sortie)


def _postes(annee: int) -> list[tuple[str, str, str, float, bool]]:
    """(side, line, sector, amount, whether it adds up several operations) for one year."""
    v, lignes = comptes(), []
    for cote, (sens, _, _) in COTES.items():
        for code, p in _fiche()[cote].items():
            for s in p.get("secteurs", _fiche()["secteurs"]):
                montants = [v.get((annee, s, sens, o), 0.0) for o in p["operations"]]
                lignes.append((cote, code, s, sum(montants), sum(map(bool, montants)) > 1))
    return lignes


def _flux(annee: int) -> list[list]:
    f, lignes = _fiche(), []

    def ecrire(cote: str, code: str, secteur: str, operation: str, montant: float, statut: str = "publie", source="secteurs"):
        """A negative amount is a correction, written as a flow the other way."""
        if abs(montant) < SEUIL:
            return
        noeud = f"{COTES[cote][1]}_{code}"
        bouts = (noeud, secteur) if (cote == "entrees") == (montant > 0) else (secteur, noeud)
        lignes.append([*bouts, operation, round(abs(montant), 4), statut, source])

    for cote, code, s, montant, somme in _postes(annee):
        p = f[cote][code]
        operation = "+".join(p["operations"])
        if p.get("detail") and annee in _achats():
            achats = _achats()[annee]
            for usage, x in achats.items():
                ecrire(cote, f"{code}_{usage}", s, operation, x, source="consommation")
            # The two tables are published together; should one be revised first, the gap is said, not hidden.
            if abs(ecart := montant - sum(achats.values())) > f["consommation"]["tolerance"]:
                ecrire(cote, f"{code}_ecart", s, operation, ecart, "inconnu", "secteurs+consommation")
        else:
            ecrire(cote, f"{code}_total" if p.get("detail") else code, s, operation, montant, "calcule" if somme else "publie")
    solde = f["solde"]
    for s in f["secteurs"]:
        montant = comptes().get((annee, s, "D", solde["operation"]), 0.0)
        cote, bout = ("sorties", solde["sortie"]) if montant > 0 else ("entrees", solde["entree"])
        ecrire(cote, bout["code"], s, solde["operation"], abs(montant))
    return lignes


def _noeuds() -> dict[str, dict]:
    f, c = _fiche(), _fiche()["consommation"]
    noeuds = {s: {"nom": x["nom"], "note": x["note"], "colonne": 1, "source": "secteurs"} for s, x in f["secteurs"].items()}
    for cote, (_, lettre, colonne) in COTES.items():
        for g, nom in f["groupes"][cote].items():
            noeuds[f"{lettre}_g_{g}"] = {"nom": nom, "colonne": colonne}
        for code, p in f[cote].items():
            if p.get("detail"):
                continue
            n = {"nom": p["nom"], "colonne": colonne, "source": "secteurs", "note": p.get("note"), "ouvre": p.get("ouvre")}
            noeuds[f"{lettre}_{code}"] = n | {"parent": f"{lettre}_g_{p['groupe']}" if "groupe" in p else None}
        bout = f["solde"]["entree" if cote == "entrees" else "sortie"]
        noeuds[f"{lettre}_{bout['code']}"] = {"nom": bout["nom"], "note": bout["note"], "colonne": colonne, "source": "secteurs"}
    parent, commun = "s_g_conso", {"colonne": 2, "source": "consommation"}
    for famille, nom in c["familles"].items():
        noeuds[f"{parent}_{famille}"] = {"nom": nom, "colonne": 2, "parent": parent}
    for usage in {u for achats in _achats().values() for u in achats}:
        famille = next((x for x in c["familles"] if usage.startswith(x)), None)
        nom = (c["postes"] | c["plus"] | c["moins"]).get(usage, c["sans_nom"].format(code=usage))
        note = c["note_moins"] if usage in c["moins"] else c["notes"].get(usage)
        noeuds[f"s_conso_{usage}"] = commun | {"nom": nom, "note": note, "parent": f"{parent}_{famille}" if famille else parent}
    noeuds["s_conso_total"] = {"nom": "Détail pas encore publié", "colonne": 2, "parent": parent, "source": "secteurs"}
    noeuds["s_conso_ecart"] = {
        "nom": "Écart entre les deux tableaux", "colonne": 2, "parent": parent, "source": "secteurs+consommation"
    }  # fmt: skip
    return noeuds


def _entetes(annee: int) -> list[str]:
    totaux = defaultdict(float)
    for _, code, _, montant, _ in _postes(annee):
        totaux[code] += montant
    noms = {c: f"{x:,.0f}".replace(",", "\u202f") for c, x in totaux.items()}
    return [_fiche()[k].format(annee=annee, **noms) for k in ("entete", "chapeau")]


def niveau_economie() -> dict:
    f = _fiche()
    annees = sorted({k[0] for k in comptes()})
    flux = {a: _flux(a) for a in annees}
    noeuds, gardes = _noeuds(), {c for lignes in flux.values() for x in lignes for c in x[:2]}
    while hauts := {p for c in gardes if (p := noeuds[c].get("parent"))} - gardes:
        gardes |= hauts
    return {
        "titre": f["titre"],
        "unite": "Md€",
        "annees": annees,
        "noeuds": {c: {k: y for k, y in x.items() if y is not None} for c, x in noeuds.items() if c in gardes},
        "flux": flux,
        "suivi": False,
        "invite": f["invite"],
        "entetes": {a: _entetes(a) for a in annees},
        "sources": {
            c: {"titre": x["titre"], "producteur": x["producteur"], "url": x["url"], "extrait_le": x["extrait_le"]}
            for c, x in DOSSIER.manifeste().items()
        },
        "absents": [{"nom": nom, "raison": raison} for nom, raison in f["absents"].items()],
    }


if __name__ == "__main__":
    extraire()
