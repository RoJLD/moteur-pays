"""France's groupings and communes one by one, each commune under its own grouping, for `modules/etages`.

python -m packs.fr.un_a_un      # freeze both from the ministry of finance's accounts and the official map of communes

A grouping is added up by the same rules as in `packs/fr/etages`. A commune's receipts and spending come from the ministry's
individual accounts, which count depreciation and sales as well: its savings here are not those of `packs/fr/etages`.
"""

import json
from collections import defaultdict
from functools import cache
from pathlib import Path

from modules.etages.etage import Membre
from packs.commun import Dossier
from packs.etages_par_fiche import additionner_par_plan, fiche_etage
from packs.fr.donnees_publiques import exporter, fiche, telecharger

RACINE = Path(__file__).parent / "etages"
GROUPEMENTS, COMMUNES = "groupements_un_a_un", "communes_une_a_une"
SOMMES = "sum(obnetdeb) as d,sum(obnetcre) as c,sum(oobdeb) as od,sum(oobcre) as oc"
# Guadeloupe, Guiana, Martinique, Réunion, Mayotte: the ministry does not order them as the national statistics office does.
OUTRE_MER = {"101": "971", "102": "973", "103": "972", "104": "974", "106": "976"}
VOISIN = f"fr/etages/{GROUPEMENTS}"


def dossier(code: str) -> Dossier:
    return Dossier(RACINE / code)


@cache
def _flux() -> dict[str, dict]:
    return dossier(COMMUNES).toml("etage.toml")["voisins"][VOISIN]


def _verse(x: dict[str, str]) -> float:
    return float(x["d"] or 0) - float(x["od"] or 0) - float(x["c"] or 0) + float(x["oc"] or 0)


def extraire_groupements() -> None:
    e, d = dossier(GROUPEMENTS).toml("etage.toml"), dossier(GROUPEMENTS)
    categories = ",".join(f'"{c}"' for c in e["categories"])
    champs = "siren,lbudg,compte"
    ou = f'cbudg="1" and exer="{e["annee"]}" and categ in ({categories})'
    lignes = [x | {"ident": x["siren"]} for x in exporter(e["jeu"], select=f"{champs},{SOMMES}", group_by=champs, where=ou)]
    noms = {x["siren"]: x["lbudg"].title() for x in lignes}
    verses: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for x in lignes:
        for sorte, f in _flux().items():
            if x["compte"].startswith(tuple(f["verse"])):
                verses[x["siren"]][sorte] += _verse(x)
    sortes = list(e["transferts"])
    table = [
        (
            k,
            noms[k],
            *(round(m[c]) for c in ("recettes", "depenses", "remboursement", *sortes)),
            *(round(verses[k][s]) for s in _flux()),
        )
        for k, m in sorted(additionner_par_plan(fiche_etage(e["comme"]), lignes).items())
    ]
    colonnes = ("siren", "nom", "recettes", "depenses", "remboursement", *sortes, *(f"verse_{s}" for s in _flux()))
    d.ecrire_manifeste({"membres": d.figer_table("membres", colonnes, table, {"nom": e["nom"], **fiche(e["jeu"])})})


def extraire_communes() -> None:
    e, d = dossier(COMMUNES).toml("etage.toml"), dossier(COMMUNES)
    groupement = {x["code"]: x.get("codeEpci", "") for x in json.loads(telecharger(e["appartenance"]))}
    recus: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    comptes = {c: s for s, f in _flux().items() for c in f["recu"]}
    for compte, sorte in comptes.items():
        champs = "ndept,insee"
        ou = f'cbudg="1" and compte like "{compte}*"'
        for x in exporter(e["jeu"], select=f"{champs},{SOMMES}", group_by=champs, where=ou):
            recus[_insee(x["ndept"], x["insee"])][sorte] -= _verse(x)
    table = []
    for x in exporter(e["reperes"], select="dep,icom,inom,prod,charge"):
        code = _insee(x["dep"], x["icom"])
        if x["prod"] and float(x["prod"]) > 0:
            milliers = (round(1000 * float(x[c] or 0)) for c in ("prod", "charge"))
            table.append(
                (code, x["inom"].title(), groupement.get(code, ""), *milliers, *(round(recus[code][s]) for s in _flux()))
            )
    notice = {"nom": e["nom"], "licence": fiche("")["licence"]}
    notice["source"] = [fiche(e["jeu"])["source"], fiche(e["reperes"])["source"], e["appartenance"]]
    colonnes = ("code", "nom", "groupement", "recettes", "depenses", *_flux())
    d.ecrire_manifeste({"membres": d.figer_table("membres", colonnes, sorted(table), notice)})


def _insee(departement: str, commune: str) -> str:
    """The ministry writes a department on three characters, with its own codes overseas."""
    if departement in OUTRE_MER:
        return OUTRE_MER[departement] + commune[1:]
    return departement[1:] + commune


def membres(code: str) -> list[Membre]:
    lignes = dossier(code).lire_table("membres")
    if code == GROUPEMENTS:
        sortes = dossier(code).toml("etage.toml")["transferts"]
        return [
            Membre(f"{x['nom']} ({x['siren']})", float(x["recettes"]), float(x["depenses"]), float(x["remboursement"]),
                   {s: float(x[s]) for s in sortes}, cle=x["siren"])
            for x in lignes
        ]  # fmt: skip
    return [
        Membre(f"{x['nom']} ({x['code']})", float(x["recettes"]), float(x["depenses"]), 0.0, {},
               voisins={VOISIN: {s: float(x[s]) for s in _flux()}}, cle=x["groupement"])
        for x in lignes
    ]  # fmt: skip


def miroir_voisins(code: str, voisin: str) -> dict[str, dict[str, tuple[float, float]]]:
    """By grouping: what it says it pays its communes, and what they say they get, added up."""
    recus: dict[str, dict[str, float]] = {s: defaultdict(float) for s in _flux()}
    for m in membres(code):
        for s, v in m.voisins[voisin].items():
            recus[s][m.cle] += v
    lignes = dossier(Path(voisin).name).lire_table("membres")
    noms = {x["siren"]: x["nom"] for x in lignes}
    sortie = {}
    for s in _flux():
        verses = {x["siren"]: float(x[f"verse_{s}"]) for x in lignes}
        sortie[s] = {noms.get(k, k or "sans groupement"): (verses.get(k, 0.0), recus[s][k]) for k in sorted({*verses, *recus[s]})}
    return sortie


if __name__ == "__main__":
    extraire_groupements()
    extraire_communes()
    print(f"{len(membres(GROUPEMENTS))} groupements et {len(membres(COMMUNES))} communes figés")
