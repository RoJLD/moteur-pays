"""The accounts of the services an authority runs in books of their own: water, sewerage, waste, transport, heat.

`python -m packs.fr.services 244900015 angers-loire-metropole` freezes them from the authority's SIREN number, in
`packs/fr/services/<code>/`. `python -m packs.fr.services` refreshes every authority already there.
"""

import sys
from functools import cache
from pathlib import Path

from modules.services_publics.comptes import Comptes
from packs.commun import Dossier
from packs.fr.donnees_publiques import exporter, fiche

RACINE = Path(__file__).parent / "services"
ANNEE = 2025
JEU = "balances-comptables-des-groupements-a-fiscalite-propre-depuis-2010"
CHAMPS = ("ident", "lbudg", "nomen", "cacti", "compte", "d", "c", "od", "oc")
SOMMES = "sum(obnetdeb) as d,sum(obnetcre) as c,sum(oobdeb) as od,sum(oobcre) as oc"


@cache
def _regles() -> dict:
    return Dossier(RACINE).toml("comptes.toml")


def _plus_long(compte: str, regles: dict):
    return next((regles[compte[:n]] for n in range(len(compte), 0, -1) if compte[:n] in regles), None)


def _role(compte: str, plan: dict) -> str | None:
    """The post of an account: the longest prefix, whichever table holds it, the chart's own table winning ties."""
    return _plus_long(compte, _regles()["commun"] | plan)


def extraire(siren: str, code: str) -> None:
    if not siren.isdigit():
        raise SystemExit(f"{siren}: a SIREN number is made of digits")
    cles = "ident,lbudg,nomen,cacti,compte"
    # `cbudg` 3 marks the annex budgets.
    ou = f'exer="{ANNEE}" and siren="{siren}" and cbudg="3"'
    lignes = exporter(JEU, select=f"{cles},{SOMMES}", group_by=cles, where=ou)
    if not lignes:
        raise SystemExit(f"{siren}: no such annex budgets in {ANNEE}")
    dossier = Dossier(RACINE / code)
    dossier.racine.mkdir(parents=True, exist_ok=True)
    table = sorted(tuple(x[c] for c in CHAMPS) for x in lignes)
    entete = {"siren": siren, "annee": ANNEE} | fiche(JEU)
    dossier.ecrire_manifeste({"balance": dossier.figer_table("balance", CHAMPS, table, entete)})


def lire(code: str) -> tuple[dict[str, Comptes], dict[str, float]]:
    """Each service's posts, and what no rule covers. Entries that move no money are taken off."""
    dossier, regles = Dossier(RACINE / code), _regles()
    postes: dict[str, dict[str, float]] = {}
    noms: dict[str, str] = {}
    restes: dict[str, float] = {}
    annee = dossier.manifeste()["balance"]["annee"]
    for x in dossier.lire_table("balance"):
        compte = x["compte"]
        debit, credit = float(x["d"] or 0) - float(x["od"] or 0), float(x["c"] or 0) - float(x["oc"] or 0)
        noms[x["ident"]] = x["lbudg"]
        ici = postes.setdefault(x["ident"], {})
        if compte[0] not in "1267" or _plus_long(compte, regles["hors_flux"]) or not (debit or credit):
            continue
        if _plus_long(compte, regles["emprunts"]):
            for role, montant in (("emprunts", credit), ("remboursements", debit)):
                ici[role] = ici.get(role, 0.0) + montant
            continue
        role = _role(compte, regles[regles["plans"][x["nomen"]]])
        if role is None:
            restes[f"{x['lbudg']} {compte}"] = debit - credit
            continue
        ici[role] = ici.get(role, 0.0) + (debit - credit if compte[0] in "26" else credit - debit)
    return {i: Comptes(i, noms[i], annee, p) for i, p in postes.items()}, restes


def main(arguments: list[str]) -> None:
    if arguments:
        siren, code = arguments
        extraire(siren, code)
        return
    for chemin in sorted(RACINE.glob("*/extraits/manifeste.json")):
        code = chemin.parents[1].name
        extraire(Dossier(RACINE / code).manifeste()["balance"]["siren"], code)


if __name__ == "__main__":
    main(sys.argv[1:])
