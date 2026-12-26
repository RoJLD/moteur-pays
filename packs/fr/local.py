"""France's local accounts, read as flows: each kind of local authority as a whole, or a single municipality.

`python -m packs.fr.local extraire` downloads the accounts of 2025 added up by kind of authority.
`python -m packs.fr.local` rebuilds the ledger files from them.
`python -m packs.fr.local commune 21490007800012 angers` describes one municipality, from its SIRET number, as a pack of its
own in `packs/fr/communes/`.

Only main budgets are read: the annex budgets (water, transport, housing estates) are separate books that receive part of
their money from the main one. Each kind of authority is a set of its own, since both sides declare what they pay each other.
"""

import sys
from functools import cache
from pathlib import Path

from packs.commun import Dossier
from packs.format import Livre
from packs.fr.donnees_publiques import exporter, fiche

DOSSIER = Dossier(Path(__file__).parent / "local")
COMMUNES = Path(__file__).parent / "communes"
ANNEE = 2025
CROISE = (
    "balances-comptables-des-collectivites-et-des-etablissements-publics-locaux-avec-la-presentation-croisee-nature-fonction-2025"
)
# The datasets, how each one writes the year, and the kinds of authority they hold.
JEUX = {
    "communes": ("balances-comptables-des-communes-en-2025", "", ("Commune", "PARIS")),
    "departements": ("balances-comptables-des-departements", f"exer=date'{ANNEE}'", ("DEPT", "ML")),
    "regions": ("balances-comptables-des-regions-", f"exer=date'{ANNEE}'", ("REG", "CTU")),
    "intercommunalites": (
        "balances-comptables-des-groupements-a-fiscalite-propre-depuis-2010", f'exer="{ANNEE}"', ("GFP", "EPT"),
    ),
}  # fmt: skip
SOMMES = "sum(obnetdeb) as d,sum(obnetcre) as c,sum(oobdeb) as od,sum(oobcre) as oc"
CHAMPS = ("categ", "compte", "d", "c", "od", "oc")
CHAMPS_COMMUNE = ("fonction", "compte", "d", "c", "od", "oc")
AUTRES_LOCALES, NON_PUBLIE = "S1313", "S1N"


@cache
def _table() -> dict:
    return DOSSIER.toml("comptes.toml")


def _plus_long(code: str, regles: dict):
    return next((regles[code[:n]] for n in range(len(code), 0, -1) if code[:n] in regles), None)


def extraire() -> None:
    fiches, lignes = {}, {}
    for jeu, ou, _ in JEUX.values():
        criteres = {"select": f"categ,compte,{SOMMES}", "group_by": "categ,compte", "where": f'cbudg="1"{ou and " and " + ou}'}
        for x in exporter(jeu, **criteres):
            lignes[x["categ"], x["compte"]] = tuple(x[c] for c in CHAMPS)
        fiches[jeu] = fiche(jeu)["source"]
    entete = {"titre": "Balances comptables par catégorie de collectivité, budgets principaux", "source": list(fiches.values())}
    entete["licence"] = fiche("")["licence"]
    table = DOSSIER.figer_table("balances", CHAMPS, [lignes[k] for k in sorted(lignes)], entete)
    DOSSIER.ecrire_manifeste({"balances": table})


def _flux(livre: Livre, qui: str, lignes: list[dict[str, str]]) -> dict[str, float]:
    """Add the accounts of one authority, or of alike ones, and return the money of the accounts that no rule covers."""
    regles, restes = _table(), {}
    for x in lignes:
        compte = x["compte"]
        # Entries that only move amounts between the two halves of the budget are taken off both sides.
        debit, credit = float(x["d"] or 0) - float(x["od"] or 0), float(x["c"] or 0) - float(x["oc"] or 0)
        if compte[0] not in "1267" or _plus_long(compte, regles["hors_flux"]) or not (debit or credit):
            continue
        regle = _plus_long(compte, regles["comptes"])
        if regle is None:
            restes[compte] = debit - credit
            continue
        autre = regle.get("autre", NON_PUBLIE)
        if autre == qui:
            autre = AUTRES_LOCALES
        fonction = _plus_long(x["fonction"], regles["fonctions"]) if x.get("fonction") not in (None, "", "01") else None
        details = {"fonction": fonction or "", "detail": regle["nom"]}
        sens = regle.get("sens", "depense" if compte[0] in "26" else "recette")
        if sens != "recette":
            livre.ecrire(ANNEE, qui, autre, regle["operation"], debit - (0 if sens == "deux" else credit), **details)
        if sens != "depense":
            livre.ecrire(ANNEE, autre, qui, regle["operation"], credit - (0 if sens == "deux" else debit), **details)
    return restes


def categories() -> tuple[dict[str, str], dict[str, dict[str, float]]]:
    """The ledger file of each kind of authority, and what no rule covers."""
    lignes, textes, restes = DOSSIER.lire_table("balances"), {}, {}
    for qui, (_, _, categories_) in JEUX.items():
        livre = Livre()
        restes[qui] = _flux(livre, qui, [x for x in lignes if x["categ"] in categories_])
        textes[f"{qui}_{ANNEE}.csv"] = livre.texte()
    return textes, restes


def commune(code: str) -> dict[str, str]:
    """The files of a municipality's pack, from its own extract."""
    dossier = Dossier(COMMUNES / code)
    meta, livre = dossier.manifeste()["balance"], Livre()
    _flux(livre, code, dossier.lire_table("balance"))
    nom, source = meta["nom"], f"Balance comptable {ANNEE}, présentation croisée nature-fonction, data.economie.gouv.fr"
    acteur = f'[acteurs.{code}]\nnom = "{nom}"\nnature = "collectivite"\nechelon = "communal"\nmodele = "communes"\n'
    acteur += f'source = "{source}"\nidentifiants = {{ siret = "{meta["siret"]}", insee = "{meta["insee"]}" }}\n'
    acteur += f'\n[[relations]]\ntype = "fait_partie_de"\nde = "{code}"\nvers = "collectivites"\nsource = "{source}"\n'
    entete = "# Written by packs/fr/local.py from the extract. Add the municipality's own bodies in another file.\n"
    pack = f'format = 1\nnom = "{nom}"\nmonnaie = "€"\nparent = "fr"\ninstitutions = ["institutions.toml"]\n'
    pack += f'\n[jeux.budget]\nnom = "Budget principal exécuté en {ANNEE}"\nsource = "{source}"\netape = "execute"\n'
    pack += 'fichier = "budget.csv"\n'
    return {"institutions.toml": entete + "\n" + acteur, "pack.toml": entete + pack, "budget.csv": livre.texte()}


def extraire_commune(siret: str, code: str) -> None:
    lignes = exporter(
        CROISE, select=f"lbudg,ndept,insee,fonction,compte,{SOMMES}", group_by="lbudg,ndept,insee,fonction,compte",
        where=f'ident="{siret}"',
    )  # fmt: skip
    if not lignes:
        raise SystemExit(f"{siret}: no such budget. This dataset holds the authorities that present their accounts by function.")
    une, dossier = lignes[0], Dossier(COMMUNES / code)
    dossier.racine.mkdir(parents=True, exist_ok=True)
    entete = {"nom": une["lbudg"].title(), "siret": siret, "insee": une["ndept"][-2:] + une["insee"], **fiche(CROISE)}
    table = sorted(tuple(x[c] for c in CHAMPS_COMMUNE) for x in lignes)
    dossier.ecrire_manifeste({"balance": dossier.figer_table("balance", CHAMPS_COMMUNE, table, entete)})


def _ecrire(racine: Path, textes: dict[str, str]) -> None:
    for nom, texte in textes.items():
        (racine / nom).write_text(texte, encoding="utf-8", newline="\n")


def main(arguments: list[str]) -> None:
    if arguments[:1] == ["commune"]:
        _, siret, code = arguments
        extraire_commune(siret, code)
        _ecrire(COMMUNES / code, commune(code))
        return
    if arguments == ["extraire"]:
        extraire()
    textes, restes = categories()
    _ecrire(DOSSIER.racine, textes)
    for qui, comptes in restes.items():
        print(qui, "not covered:", {k: round(v / 1e6) for k, v in comptes.items() if abs(v) > 5e6})


if __name__ == "__main__":
    main(sys.argv[1:])
