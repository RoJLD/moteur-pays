"""The Union's member States as members of a level: what each pays the Union, beside its own accounts when it has a pack.

A State's receipts, spending and size are those its own engine projects for the year, with nothing changed. A State
without a pack, or with another currency, has its payments only: no rule can be read on it.
"""

import csv
from functools import cache
from pathlib import Path

from modules.dette_publique.dynamique import Reglages, projeter
from modules.dette_publique.scenarios import base
from modules.etages.etage import Membre
from packs.commun import Dossier
from packs.monde import donnees
from packs.organisations.lecture import etats as donnees_etats

RACINE = Path(__file__).parent / "etages"
PACKS = Path(__file__).parent.parent


@cache
def fiche_etage(code: str) -> dict:
    return Dossier(RACINE / code).toml("etage.toml")


def _versements(code: str) -> dict[str, dict[str, float]]:
    """versements[state][kind], in the currency's unit."""
    e = fiche_etage(code)
    sortes = {detail: sorte for sorte, details in e["versements"].items() for detail in details}
    sortie: dict[str, dict[str, float]] = {}
    with (PACKS / e["grand_livre"]).open(encoding="utf-8", newline="") as f:
        for x in csv.DictReader(f):
            if int(x["annee"]) == e["annee"] and x["vers"] == e["au_dessus"]:
                if x["detail"] not in sortes:
                    raise ValueError(f"{e['grand_livre']}: no kind of payment for « {x['detail']} »")
                etat = sortie.setdefault(x["de"], dict.fromkeys(e["versements"], 0.0))
                etat[sortes[x["detail"]]] += 1e6 * float(x["montant"])
    return sortie


def _comptes(etat: str, annee: int, monnaie: str) -> tuple[float, float, float]:
    """Receipts, spending and GDP the State's own engine projects for the year; zeros when it has none in this currency."""
    registre = donnees.registre()
    if etat not in registre or registre[etat]["monnaie"] != monnaie:
        return 0.0, 0.0, 0.0
    depart, trajectoire = base(etat)
    (an,) = (a for a in projeter(depart, trajectoire, Reglages()) if a.annee == annee)
    recettes = depart.recettes * an.pib
    return 1e6 * recettes, 1e6 * (recettes + an.deficit * an.pib), 1e6 * an.pib


def membres(code: str) -> list[Membre]:
    e, sortie = fiche_etage(code), []
    for etat, verses in sorted(_versements(code).items()):
        recettes, depenses, pib = _comptes(etat, e["annee"], e["monnaie_iso"])
        sortie.append(Membre(donnees_etats().get(etat, etat), recettes, depenses, 0.0, {}, verses, pib))
    return sortie


def ecarts_au_total(code: str) -> dict[str, float]:
    """What all members pay, less the total the source publishes."""
    paye = sum(sum(v.values()) for v in _versements(code).values())
    return {"total": paye - 1e6 * fiche_etage(code)["total_publie"]}
