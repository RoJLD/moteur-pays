"""Who holds what: the financial actors and government at the end of each year, one level of the map of flows.

`python -m packs.fr.finance` downloads the extracts into `packs/fr/finance/extraits/`. `niveau_finance()` turns them into a
level in the format that `ecran/carte.py` checks. What is drawn, its names and its tables are in `finance/finance.toml`.

The ECB's quarterly sector accounts give financial assets and debts; the OECD gives what government owns besides, and its three
tiers. What an actor owes and what it is worth add up to what it owns: the two sides of the drawing meet by construction, and
the tests check them against the published totals. The debt in the Maastricht definition is read from the French pack.
"""

import csv
import io
from collections import defaultdict
from functools import cache
from pathlib import Path

from packs.bce import API, LICENCE
from packs.commun import Dossier
from packs.ocde import PackOCDE, table, telecharger

DOSSIER = Dossier(Path(__file__).parent / "finance")
PAYS = Dossier(Path(__file__).parent)  # the French pack, for the debt as defined in Maastricht
CODE_OCDE = "FRA"
SEUIL = 5e-4  # half a million euros: below, an amount is a rounding
COTES = {"doit": ("L", "d", 0), "possede": ("A", "p", 2)}  # side of the accounts, first letter of a code, column
INSTRUMENTS = ("F", "F1", "F2", "F3", "F4", "F5", "F51", "F511", "F512", "F519", "F6", "F7", "F8")
DETTE = "GFS.A.N.FR.{}.S13.{}.C.L.LE.GD.T._Z.XDC._T.F.V.N._T"
AJUSTEMENT = "GFS.A.N.FR.W0.S13.S1._Z.N.GDXB9._Z._Z._Z.XDC._Z._X.V.N._T"


@cache
def _fiche() -> dict:
    return DOSSIER.toml("finance.toml")


# Download


def _codes() -> list[str]:
    return sorted({c for x in _fiche()["secteurs"].values() for c in (*x["plus"], *x.get("moins", []))} | {"S12"})


def _bce(nom: str, titre: str, cles: list[str], garder=lambda periode: True) -> dict:
    lignes, urls = [], []
    for cle in cles:
        url = f"{API}/QSA/Q.N.FR.{cle}._Z.XDC._T.S.V.N._T?startPeriod={_fiche()['debut']}-Q4&detail=dataonly&format=csvdata"
        lues = [(x["KEY"], x["TIME_PERIOD"], x["OBS_VALUE"]) for x in csv.DictReader(io.StringIO(telecharger(url, "*/*")))]
        if not lues:
            raise RuntimeError(f"{nom}: no answer for {cle}")
        lignes += [x for x in lues if x[2] and garder(x[1])]
        urls.append(url)
    source = {"titre": titre, "source": "BCE, ECB Data Portal, jeu QSA", "producteur": "Banque de France", "licence": LICENCE}
    return DOSSIER.figer(nom, lignes, source | {"url": " ".join(urls)})


def extraire() -> None:
    secteurs, f = "+".join(_codes()), "+".join(INSTRUMENTS)

    def fin(periode: str) -> bool:
        return periode.endswith("-Q4")

    fiches = {
        "avoirs": _bce(
            "avoirs", "Ce que la finance et les administrations possèdent et doivent, fin d'année, en M€",
            [f"W0.{secteurs}.S1.N.A+L.LE.{f}._Z+T"], fin,
        ),
        "operations": _bce(
            "operations", "Achats, emprunts (F) et changements de valeur (K) des administrations, par trimestre, en M€",
            [f"W0.S13.S1.N.A+L.F+K.{f}._Z+T"], lambda periode: periode[:4] > _fiche()["debut"],
        ),
        "qui_a_qui": _bce(
            "qui_a_qui", "Obligations et prêts de chaque acteur financier, par emprunteur, fin d'année, en M€",
            [f"W2.{secteurs}.S11+S12+S13+S1M.N.A.LE.F3+F4.T", f"W1.{secteurs}.S1.N.A.LE.F3+F4.T"], fin,
        ),
    }  # fmt: skip
    tables = {nom: (t["titre"], t["jeu"], t["cle"].format()) for nom, t in _fiche()["tables"].items()}
    for nom in tables:
        observations, fiche = table(nom, CODE_OCDE, _fiche()["debut"], tables)
        fiches[nom] = DOSSIER.figer(nom, [x for x in observations if x[2]], fiche)
    DOSSIER.ecrire_manifeste(fiches)
    for nom, fiche in fiches.items():
        print(f"{nom}: {fiche['observations']} observations")


# Reading: everything below is in billions of euros


@cache
def _lire(nom: str) -> dict[tuple, float]:
    """(year, area, holder, partner, side, kind, instrument) -> amount. The quarters of a flow are added up."""
    v: dict[tuple, float] = defaultdict(float)
    for x in DOSSIER.lire(nom):
        # QSA.Q.N.FR.area.sector.partner.N.side.kind.instrument...
        _, _, _, _, zone, secteur, partenaire, _, sens, nature, instrument, *_ = x["cle"].split(".")
        v[x["annee"], zone, secteur, partenaire, sens, nature, instrument] += x["valeur"] / 1e3
    return dict(v)


@cache
def reels() -> dict[int, dict[str, float]]:
    """What government owns besides its placements: {year: {asset: amount}}."""
    v: dict[int, dict] = defaultdict(dict)
    for x in PackOCDE(DOSSIER.racine, CODE_OCDE, {}).lire("reels"):
        v[x["annee"]][x["INSTR_ASSET"]] = x["valeur"] / 1e3
    return dict(v)


@cache
def etages() -> dict[tuple[int, str, str], float]:
    lignes = PackOCDE(DOSSIER.racine, CODE_OCDE, {}).lire("etages")
    return {(x["annee"], x["SECTOR"], x["ACCOUNTING_ENTRY"]): x["valeur"] / 1e3 for x in lignes}


@cache
def _maastricht() -> dict[tuple[str, int], float]:
    return {(x["cle"], x["annee"]): x["valeur"] / 1e3 for nom in ("dette", "ajustement") for x in PAYS.lire(nom)}


def _creance(annee: int, zone: str = "W0", detenteur: str = "S1") -> float:
    return _maastricht()[DETTE.format(zone, detenteur), annee]


def montant(annee: int, code: str, sens: str, instrument: str, nature: str = "LE") -> float | None:
    """One sector of the accounts. What it does not publish is None, unless its published total leaves only that."""
    v = _lire("operations" if nature != "LE" else "avoirs")

    def lu(i: str) -> float | None:
        return v.get((annee, "W0", code, "S1", sens, nature, i))

    if instrument == "F52":  # fund shares are what is left of F5 once shares are taken away
        tout, actions = montant(annee, code, sens, "F5", nature), lu("F51")
        return tout - actions if tout is not None and actions is not None else 0.0
    if instrument == "F51" and lu("F51") is None:
        return montant(annee, code, sens, "F5", nature)
    if instrument == "F5" and lu("F5") is None and lu("F") is not None:
        return lu("F") - sum(lu(i) or 0.0 for i in ("F1", "F2", "F3", "F4", "F6", "F7", "F8"))
    return lu(instrument)


def acteur(annee: int, code: str, sens: str, instrument: str) -> float | None:
    """One actor of the drawing, which may add up several sectors. None when one of them does not publish it."""
    x = _fiche()["secteurs"][code]
    parts = [(1, montant(annee, c, sens, instrument)) for c in x["plus"]]
    parts += [(-1, montant(annee, c, sens, instrument)) for c in x.get("moins", [])]
    return None if any(m is None for _, m in parts) else sum(signe * m for signe, m in parts)


def annees() -> list[int]:
    lues = {a for a, *_ in _lire("avoirs")} & set(reels()) & {a for a, *_ in etages()} & {a for _, a in _maastricht()}
    return sorted(a for a in lues if a - 1 in lues)


# The level


def _nom(p: dict, cote: str) -> str:
    return p["nom"][cote] if isinstance(p["nom"], dict) else p["nom"]


def _postes(annee: int, code: str, cote: str) -> list[tuple[str, str, float]]:
    """(node, instrument, amount) for one actor and one side."""
    sens, lettre, _ = COTES[cote]
    lignes = []
    for p, x in _fiche()["postes"].items():
        for instrument in x["codes"]:
            detail = {i: acteur(annee, code, sens, i) for i in x.get("detail", {})}
            if detail and None not in detail.values():
                lignes += [(f"{lettre}_{p}_{i}", i, m) for i, m in detail.items()]
            elif (m := acteur(annee, code, sens, instrument) or 0.0) or detail:
                lignes.append((f"{lettre}_{p}", instrument, m))
    return lignes


def _flux(annee: int) -> list[list]:
    lignes = []

    def ecrire(cote: str, noeud: str, code: str, operation: str, montant: float, statut: str, source: str = "avoirs"):
        """A negative amount is a correction, written as a flow the other way."""
        if abs(montant) >= SEUIL:
            bouts = (noeud, code) if (cote == "doit") == (montant > 0) else (code, noeud)
            lignes.append([*bouts, operation, round(abs(montant), 4), statut, source])

    for code, x in _fiche()["secteurs"].items():
        seul, totaux = len(x["plus"]) == 1 and "moins" not in x, {}
        for cote, (sens, _, _) in COTES.items():
            for noeud, instrument, m in _postes(annee, code, cote):
                publie = seul and (annee, "W0", code, "S1", sens, "LE", instrument) in _lire("avoirs")
                ecrire(cote, noeud, code, instrument, m, "publie" if publie else "calcule")
                totaux[cote] = totaux.get(cote, 0.0) + m
        source = "avoirs"
        if code == _fiche()["reels"]["secteur"]:
            for noeud, asset, m in _reels(annee):
                ecrire("possede", noeud, code, asset, m, "calcule" if noeud == "p_reels_reste" else "publie", "reels")
                totaux["possede"] += m
            source = "avoirs+reels"
        net = totaux["possede"] - totaux["doit"]
        cote = "doit" if net > 0 else "possede"
        ecrire(cote, f"{COTES[cote][1]}_solde", code, "B90", abs(net), "calcule", source)
    return lignes


def _reels(annee: int) -> list[tuple[str, str, float]]:
    r, v = _fiche()["reels"], reels()[annee]
    lignes = [(f"p_reels_{c}", c, v[c]) for c in r["postes"]]
    return [*lignes, ("p_reels_reste", r["total"], v[r["total"]] - sum(m for *_, m in lignes))]


def _noeuds() -> dict[str, dict]:
    f = _fiche()
    noeuds = {c: {"nom": x["nom"], "note": x["note"], "colonne": 1, "source": "avoirs"} for c, x in f["secteurs"].items()}
    for cote, (_, lettre, colonne) in COTES.items():
        commun = {"colonne": colonne, "source": "avoirs"}
        for g, nom in f["groupes"].items():
            noeuds[f"{lettre}_g_{g}"] = {"nom": _nom({"nom": nom}, cote), "colonne": colonne}
        for code, p in f["postes"].items():
            dans = {"parent": f"{lettre}_g_{p['groupe']}"} if "groupe" in p else {}
            nom = p.get("sans_detail") or _nom(p, cote)
            noeuds[f"{lettre}_{code}"] = commun | dans | {"nom": nom, "note": p.get("note")}
            for i, detail in p.get("detail", {}).items():
                noeuds[f"{lettre}_{code}_{i}"] = commun | dans | {"nom": detail, "note": p.get("notes", {}).get(i)}
        noeuds[f"{lettre}_solde"] = commun | f["solde"][cote]
    for code, p in (f["reels"]["postes"] | {"reste": f["reels"]["reste"]}).items():
        noeuds[f"p_reels_{code}"] = {"parent": "p_g_reels", "colonne": 2, "source": "reels"} | p
    return noeuds


# The tables under the level


def _tableau_bilan(p: dict, annee: int) -> list[list]:
    lignes, sommes = [], {}

    def ajouter(nom: str, avant: float, achats: float | str, fin: float):
        prix = fin - avant - achats if isinstance(achats, float) else ""
        lignes.append([nom, *(round(x, 4) if isinstance(x, float) else x for x in (avant, achats, prix, fin))])

    for _, asset, fin in _reels(annee):
        nom = (_fiche()["reels"]["postes"].get(asset) or _fiche()["reels"]["reste"])["nom"]
        ajouter(nom, next(m for _, a, m in _reels(annee - 1) if a == asset), "", fin)
    for cote, (sens, _, _) in COTES.items():
        sommes[cote] = [montant(a, "S13", sens, "F") for a in (annee - 1, annee)]
    for cote in ("possede", "doit"):
        sens = COTES[cote][0]
        for x in _fiche()["postes"].values():
            avant, fin = (sum(montant(a, "S13", sens, i) or 0.0 for i in x["codes"]) for a in (annee - 1, annee))
            achats = float(sum(montant(annee, "S13", sens, i, "F") or 0.0 for i in x["codes"]))
            if max(abs(avant), abs(fin)) >= SEUIL:
                nom = _nom(x, cote)
                ajouter(p["doit"].format(nom=nom) if cote == "doit" else nom, avant, achats, fin)
    total = _fiche()["reels"]["total"]
    possede = [x + reels()[a][total] for a, x in zip((annee - 1, annee), sommes["possede"], strict=True)]
    ajouter(p["total_possede"], possede[0], "", possede[1])
    ajouter(p["total_doit"], sommes["doit"][0], montant(annee, "S13", "L", "F", "F"), sommes["doit"][1])
    ajouter(p["reste"], possede[0] - sommes["doit"][0], "", possede[1] - sommes["doit"][1])
    return lignes[-3:] + lignes[:-3]  # the totals first: the table is long


def hausses() -> dict[int, tuple[float, float, float]]:
    """{year: (rise of the Maastricht debt, deficit, the rest)}. The rest is published; the deficit is what it leaves."""
    sortie = {}
    for a in annees():
        hausse, reste = _creance(a) - _creance(a - 1), _maastricht()[AJUSTEMENT, a]
        sortie[a] = hausse, hausse - reste, reste
    return sortie


def _tableau_hausse(p: dict) -> list[list]:
    return [
        [str(a), *(round(x, 4) for x in (_creance(a), *parts, *(montant(a, "S13", "A", i, "F") for i in p["instruments"])))]
        for a, parts in reversed(hausses().items())
    ]


def _tableau_creanciers(p: dict, annee: int) -> list[list]:
    lignes = []
    for cle, nom in _fiche()["creanciers"].items():
        x, avant = (_creance(a, *cle.split("_")) for a in (annee, annee - 1))
        lignes.append([nom, round(x, 4), round(avant, 4), f"{100 * x / _creance(annee):.0f}\u00a0%"])
    return sorted(lignes, key=lambda x: -x[1])


def _tableau_etages(p: dict, annee: int) -> list[list]:
    v = etages()
    return [
        [nom, *(round(x, 4) for x in (v[annee, c, "L"], v[annee, c, "A"], v[annee, c, "A"] - v[annee, c, "L"]))]
        for c, nom in _fiche()["etages"].items()
    ]


def _tableau_prets(p: dict, annee: int) -> list[list]:
    v = _lire("qui_a_qui")
    return [
        [nom, *(
            round(sum(v.get((annee, zone, s, partenaire, "A", "LE", i), 0.0) for s in cle.split("_") for i in ("F3", "F4")), 4)
            for cle in _fiche()["preteurs"]
        )]
        for (zone, partenaire), nom in ((c.split("_"), nom) for c, nom in _fiche()["emprunteurs"].items())
    ]  # fmt: skip


def _panneaux() -> dict[str, dict]:
    sortie = {}
    for code, p in _fiche()["panneaux"].items():
        x = {k: p[k] for k in ("texte", "note", "source")}
        x["colonnes"] = p.get("colonnes") or [p["colonne"], *_fiche()["preteurs"].values()]
        if code == "hausse":
            sortie[code] = x | {"titre": p["titre"], "lignes": _tableau_hausse(p)}
            continue
        lignes = {"bilan": _tableau_bilan, "creanciers": _tableau_creanciers, "etages": _tableau_etages, "prets": _tableau_prets}
        sortie[code] = x | {
            "par_annee": {a: {"titre": p["titre"].format(annee=a), "lignes": lignes[code](p, a)} for a in annees()}
        }
    return sortie


def _entete(annee: int) -> list[str]:
    batis = reels()[annee][_fiche()["reels"]["total"]]
    placements = montant(annee, "S13", "A", "F")
    valeurs = {"possede": batis + placements, "doit": montant(annee, "S13", "L", "F"), "batis": batis}
    valeurs |= {"placements": placements, "maastricht": _creance(annee)}
    mots = {k: f"{x:,.0f}".replace(",", "\u202f") for k, x in valeurs.items()}
    return [_fiche()[k].format(annee=annee, **mots) for k in ("entete", "chapeau")]


def niveau_finance() -> dict:
    f, flux = _fiche(), {a: _flux(a) for a in annees()}
    noeuds, gardes = _noeuds(), {c for lignes in flux.values() for x in lignes for c in x[:2]}
    gardes |= {p for c in gardes if (p := noeuds[c].get("parent"))}
    manifestes = DOSSIER.manifeste() | {k: PAYS.manifeste()[k] for k in ("dette", "ajustement")}
    return {
        "titre": f["titre"],
        "unite": "Md€",
        "annees": list(flux),
        "noeuds": {c: {k: y for k, y in x.items() if y is not None} for c, x in noeuds.items() if c in gardes},
        "flux": flux,
        "suivi": False,
        "verbes": f["verbes"],
        "invite": f["invite"],
        "entetes": {a: _entete(a) for a in flux},
        "panneaux": _panneaux(),
        "sources": {
            c: {k: x[k] for k in ("titre", "producteur", "extrait_le")} | {"url": x["url"].split(" ")[0]}
            for c, x in manifestes.items()
        },
        "absents": [{"nom": nom, "raison": raison} for nom, raison in f["absents"].items()],
    }


if __name__ == "__main__":
    extraire()
