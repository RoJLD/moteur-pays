"""France's local authorities one by one, as members of a level under the State.

python -m packs.fr.etages regions        # freeze the accounts of every region
python -m packs.fr.etages departements

Accounts are read with the rules of `packs/fr/local`: the same chart, the same reading. Main budgets only.
"""

import sys
from functools import cache
from pathlib import Path

from modules.etages.etage import Membre
from packs.commun import Dossier
from packs.format import Livre
from packs.fr.donnees_publiques import exporter, fiche
from packs.fr.local import _flux, _table

RACINE = Path(__file__).parent / "etages"
CHAMPS = ("ident", "compte", "d", "c", "od", "oc")
SOMMES = "sum(obnetdeb) as d,sum(obnetcre) as c,sum(oobdeb) as od,sum(oobcre) as oc"
CAPITAL = {"P5", "NP", "D9", "F4", "F5"}  # operations of the investment section; every other one is current


def dossier(code: str) -> Dossier:
    return Dossier(RACINE / code)


@cache
def fiche_etage(code: str) -> dict:
    return dossier(code).toml("etage.toml")


def extraire(code: str) -> None:
    """Freeze each member's accounts. Accounts are cut to the longest prefix a rule reads, which keeps the file small."""
    e, regles = fiche_etage(code), _table()
    long = max(len(k) for nom in ("comptes", "hors_flux") for k in regles[nom])
    categories = ",".join(f'"{c}"' for c in e["categories"])
    lignes = exporter(
        e["jeu"], select=f"ident,lbudg,compte,{SOMMES}", group_by="ident,lbudg,compte",
        where=f'cbudg="1" and categ in ({categories}) and {e["annee_ou"]}',
    )  # fmt: skip
    sommes: dict[tuple[str, str], list[float]] = {}
    for x in lignes:
        cumul = sommes.setdefault((x["ident"], x["compte"][:long]), [0.0] * 4)
        for i, c in enumerate(CHAMPS[2:]):
            cumul[i] += float(x[c] or 0)
    table = [(ident, compte, *(repr(round(v, 2)) for v in s)) for (ident, compte), s in sorted(sommes.items())]
    noms = sorted({(x["ident"], x["lbudg"].title()) for x in lignes})
    d = dossier(code)
    d.ecrire_manifeste(
        {
            "balances": d.figer_table("balances", CHAMPS, table, {"nom": e["nom"], **fiche(e["jeu"])}),
            "membres": d.figer_table("membres", ("ident", "nom"), noms, {"nom": "Nom de chaque budget", **fiche(e["jeu"])}),
        }
    )


def membres(code: str) -> list[Membre]:
    """Each authority's current receipts and spending, the principal it repays, and what the State hands it, by kind."""
    e, d = fiche_etage(code), dossier(code)
    noms = {x["ident"]: x["nom"] for x in d.lire_table("membres")}
    sortes = {detail: sorte for sorte, details in e["transferts"].items() for detail in details}
    par_membre: dict[str, list[dict[str, str]]] = {}
    for x in d.lire_table("balances"):
        par_membre.setdefault(x["ident"], []).append(x)
    sortie = []
    for ident, lignes in par_membre.items():
        livre = Livre()
        _flux(livre, ident, lignes)
        recettes = depenses = remboursement = 0.0
        recus = dict.fromkeys(e["transferts"], 0.0)
        for (_, de, vers, operation, _, detail, _), montant in livre.montants.items():
            if operation == "F4" and de == ident and detail == e["emprunts"]:
                remboursement += montant
            if operation in CAPITAL:
                continue
            if vers == ident:
                recettes += montant
                if de == e["au_dessus"] and detail in sortes:
                    recus[sortes[detail]] += montant
            else:
                depenses += montant
        sortie.append(Membre(noms[ident].removeprefix(e.get("prefixe", "")), recettes, depenses, remboursement, recus))
    return sorted(sortie, key=lambda m: m.nom)


if __name__ == "__main__":
    for nom in sys.argv[1:]:
        extraire(nom)
        print(f"{nom}: {len(membres(nom))} membres figés dans {RACINE / nom / 'extraits'}")
