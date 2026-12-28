"""Reads what a country's pack says of its State's upkeep: `packs/<country>/etat/`, and the rules named there."""

import re
from dataclasses import dataclass
from functools import cache

from modules.dette_publique.scenarios import RACINE
from modules.etat.immobilier import Lot
from modules.etat.numerique import Avis, Releve
from modules.reglement import construire, lire_fiche
from packs.commun import Dossier

NOMBRE = re.compile(r"\d+(?:[.,]\d+)?")


@dataclass(frozen=True)
class Ministere:
    nom: str
    emplois: dict[int, float]  # full-time posts by year
    cout: float  # money units for one post and one year, pension contributions included


def pays_couverts() -> list[str]:
    return sorted(p.parents[1].name for p in (RACINE / "packs").glob("*/etat/etat.toml"))


def _dossier(pays: str) -> Dossier:
    if pays not in pays_couverts():
        raise ValueError(f"Pays inconnu : {pays}. Au choix : {', '.join(pays_couverts())}")
    return Dossier(RACINE / "packs" / pays / "etat")


@cache
def fiche(pays: str) -> dict:
    return _dossier(pays).toml("etat.toml")


@cache
def hypothese(pays: str) -> dict:
    return _dossier(pays).toml("hypothese.toml")


@cache
def ministeres(pays: str) -> list[Ministere]:
    annee = fiche(pays)["emplois"]["annee_du_cout"]
    salaires = {x["ministere"]: 1e6 * float(x["millions"]) for x in _dossier(pays).lire_table("salaires")}
    lus = []
    for x in fiche(pays)["emplois"]["ministeres"]:
        emplois = {int(a): float(v) for a, v in x.items() if a.isdigit()}
        lus.append(Ministere(x["nom"], emplois, sum(salaires[str(c)] for c in x["credits"]) / emplois[annee]))
    return lus


@cache
def lots(pays: str) -> list[Lot]:
    return [
        Lot(x["ministere"], x["type"], x["type_proprietaire"], x["etat_de_sante"], int(x["biens"]), float(x["surface_m2"]))
        for x in _dossier(pays).lire_table("parc")
    ]


def _nombre(texte: str) -> float | None:
    """A cost or a duration as published. "En cadrage" (still being defined), "NA" and an empty cell are not zero: they are None."""
    return float(texte.replace(",", ".")) if NOMBRE.fullmatch(texte) else None


@cache
def releves(pays: str) -> list[Releve]:
    return [
        Releve(x["edition"], x["ministere"], x["projet"], _nombre(x["cout"]), _nombre(x["duree"]))
        for x in _dossier(pays).lire_table("projets")
    ]


@cache
def regles(pays: str) -> dict:
    chemin = RACINE / fiche(pays)["regles"]
    lue = lire_fiche(chemin)
    if inconnus := set(lue) - {"nom", "source", "avis", "bureaux"}:
        raise ValueError(f"{chemin.name}: unknown field {', '.join(sorted(inconnus))}")
    return lue | {"avis": [construire(Avis, x, chemin.name) for x in lue["avis"]]}
