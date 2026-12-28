"""France's local authorities one by one, as members of a level under the State.

python -m packs.fr.etages regions        # freeze the accounts of every region
python -m packs.fr.etages departements

Accounts are read with the rules of `packs/fr/local`: the same chart, the same reading. Main budgets only.
"""

import sys
from functools import cache
from pathlib import Path

from modules.etages.etage import Membre
from packs import etages_par_fiche
from packs.commun import Dossier
from packs.etages_par_fiche import membres_par_plan
from packs.fr.donnees_publiques import exporter, fiche
from packs.fr.local import DOSSIER as DOSSIER_LOCAL
from packs.fr.local import _table

RACINE = Path(__file__).parent / "etages"
CHAMPS = ("ident", "compte", "d", "c", "od", "oc")
SOMMES = "sum(obnetdeb) as d,sum(obnetcre) as c,sum(oobdeb) as od,sum(oobcre) as oc"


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
    # A level whose members are groups of authorities names the column that tells the groups apart.
    cle = e.get("cle", "ident")
    champs = "ident,lbudg" if cle == "ident" else cle
    ou = f'cbudg="1" and categ in ({categories})' + (e["annee_ou"] and f" and {e['annee_ou']}")
    lignes = exporter(e["jeu"], select=f"{champs},compte,{SOMMES}", group_by=f"{champs},compte", where=ou)
    sommes: dict[tuple[str, str], list[float]] = {}
    for x in lignes:
        cumul = sommes.setdefault((x[cle], x["compte"][:long]), [0.0] * 4)
        for i, c in enumerate(CHAMPS[2:]):
            cumul[i] += float(x[c] or 0)
    # A line with nothing on it says nothing: left out.
    table = [(ident, compte, *(repr(round(v, 2)) for v in s)) for (ident, compte), s in sorted(sommes.items()) if any(s)]
    if cle == "ident":
        noms = sorted({(x["ident"], x["lbudg"].title()) for x in lignes})
    else:
        noms = sorted({(x[cle], e["nom_membre"].format(cle=x[cle])) for x in lignes})
    d = dossier(code)
    d.ecrire_manifeste(
        {
            "balances": d.figer_table("balances", CHAMPS, table, {"nom": e["nom"], **fiche(e["jeu"])}),
            "membres": d.figer_table("membres", ("ident", "nom"), noms, {"nom": "Nom de chaque budget", **fiche(e["jeu"])}),
        }
    )


def membres(code: str) -> list[Membre]:
    """Each authority's current receipts and spending, the principal it repays, and what the State hands it, by kind.

    The level's own file says how its accounts add up; `packs/etages_par_fiche` reads them by the chart's rules.
    """
    return membres_par_plan(f"fr/etages/{code}")


def miroir_voisins(code: str, voisin: str) -> dict[str, dict[str, tuple[float, float]]]:
    return etages_par_fiche.miroir_voisins(f"fr/etages/{code}", voisin)


def ecarts_au_total(code: str) -> dict[str, float]:
    """Account by account, the members added up less the total `packs/fr/local` froze for their kind, in euros."""
    e, long = fiche_etage(code), max(len(x["compte"]) for x in dossier(code).lire_table("balances"))
    sommes: dict[str, float] = {}
    for signe, lignes in ((1, dossier(code).lire_table("balances")), (-1, DOSSIER_LOCAL.lire_table("balances"))):
        for x in lignes:
            if signe == 1 or x["categ"] in e["categories"]:
                cle = x["compte"][:long]
                sommes[cle] = sommes.get(cle, 0.0) + signe * (float(x["d"] or 0) - float(x["c"] or 0))
    return sommes


if __name__ == "__main__":
    for nom in sys.argv[1:]:
        extraire(nom)
        print(f"{nom}: {len(membres(nom))} membres figés dans {RACINE / nom / 'extraits'}")
