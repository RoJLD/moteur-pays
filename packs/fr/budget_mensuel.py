"""The State's budget month by month, added up since January: `python -m packs.fr.budget_mensuel`.

Totals come from Insee's data bank, since 2013; their detail from the ministry of finance, since 2024. Both are cumulated and
in euros of the budget's own accounts, not of the national accounts: tax credits, cash dates and the deficit differ.
Insee's four totals add up every month but April 2019, where they are 1.6 bn EUR apart: kept as published.
"""

import re
from pathlib import Path

from packs.commun import Dossier
from packs.fr import insee
from packs.fr.donnees_publiques import exporter, fiche
from packs.ocde import telecharger

DOSSIER = Dossier(Path(__file__).parent / "budget_mensuel")
JEU = "situations-mensuelles-budgetaires-series-longues"
PREFIXE = "Situation mensuelle du budget de l'État - "
TOTAUX = {
    "001717257": (f"{PREFIXE}Recettes", "6"),
    "001717256": (f"{PREFIXE}Dépenses", "6"),
    "001717258": (f"{PREFIXE}Solde des comptes spéciaux", "6"),
    "001717255": (f"{PREFIXE}Solde général d'exécution", "6"),
}
RECETTES, DEPENSES, COMPTES_SPECIAUX, SOLDE = TOTAUX
# The finest lines that add up to the balance: how each is named here, and whether it raises (1) or lowers (-1) the balance.
POSTES = {
    "Impôt sur le revenu": ("Impôt sur le revenu", 1),
    "Impôt sur les sociétés": ("Impôt sur les sociétés", 1),
    "Taxe sur la valeur ajoutée": ("TVA", 1),
    "Taxe intérieure de consommation sur les produits énergétiques": ("Taxe sur les produits énergétiques", 1),
    "Autres recettes fiscales": ("Autres impôts", 1),
    "Total recettes non fiscales": ("Recettes non fiscales", 1),
    "Fonds de concours et attribution de produits": ("Fonds de concours", 1),
    "Dotation des pouvoirs publics": ("Dotation des pouvoirs publics", -1),
    "Dépenses de personnel": ("Personnel", -1),
    "Dépenses de fonctionnement": ("Fonctionnement", -1),
    "Charges de la dette de l’Etat": ("Charge de la dette", -1),
    "Dépenses d’investissement": ("Investissement", -1),
    "Dépenses d’intervention": ("Interventions", -1),
    "Dépenses d’opérations financières": ("Opérations financières", -1),
    "PSR au profit des collectivités territoriales": ("Versé aux collectivités sur les recettes", -1),
    "PSR au profit de l'Union européenne": ("Versé à l'Union européenne", -1),
    "Solde des comptes spéciaux": ("Comptes spéciaux", 1),
}
DATE = re.compile(r"\d\d_(\d\d)_(\d{4})")  # the day is not always the month's last


def lire_postes(lignes: list[dict[str, str]]) -> list[tuple[str, str, str]]:
    par_nom = {x["ligne_d_information"]: x for x in lignes}
    if absents := POSTES.keys() - par_nom.keys():
        raise RuntimeError(f"monthly budget: lines not found, {', '.join(sorted(absents))}")
    mois = {c: f"{m[2]}-{m[1]}" for c in lignes[0] if (m := DATE.fullmatch(c))}
    if len(set(mois.values())) != len(mois):
        raise RuntimeError("monthly budget: two columns for one month")
    return [(POSTES[n][0], periode, par_nom[n][c]) for n in POSTES for c, periode in mois.items() if par_nom[n][c]]


def rafraichir() -> None:
    url = f"{insee.API}/{'+'.join(TOTAUX)}?startPeriod=2013-01"
    entete = {
        "titre": "Budget de l'État : recettes, dépenses, comptes spéciaux et solde, cumul depuis janvier, M€",
        "source": "Insee, Banque de données macroéconomiques, d'après la DGFiP",
        "producteur": "DGFiP",
        "licence": "Licence Ouverte 2.0 : https://www.insee.fr/fr/information/2008466",
        "url": url,
    }
    totaux = insee.lire_reponse(telecharger(url, "application/xml"), TOTAUX)
    detail = fiche(JEU) | {"titre": "Budget de l'État par poste, cumul depuis janvier, en euros", "producteur": "DGFiP"}
    fiches = {
        "totaux": DOSSIER.figer("totaux", totaux, entete),
        "postes": DOSSIER.figer("postes", lire_postes(exporter(JEU)), detail),
    }
    DOSSIER.ecrire_manifeste(fiches)
    for nom, x in fiches.items():
        print(f"{nom}: {x['observations']} observations")


def totaux() -> dict[str, dict[str, float]]:
    """{series: {month: bn EUR since January}}"""
    return _lire("totaux", 1e3)


def postes() -> dict[str, dict[str, float]]:
    """{line: {month: bn EUR since January}}, spending counted as positive."""
    return _lire("postes", 1e9)


def _lire(nom: str, echelle: float) -> dict[str, dict[str, float]]:
    sortie: dict[str, dict[str, float]] = {}
    for x in DOSSIER.lire(nom):
        sortie.setdefault(x["cle"], {})[x["periode"]] = x["valeur"] / echelle
    return sortie


if __name__ == "__main__":
    rafraichir()
