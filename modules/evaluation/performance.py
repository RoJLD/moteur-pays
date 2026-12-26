"""The targets a State sets itself for each budget programme, set beside what it reached: is its own mark the one arithmetic gives?

A country is in as soon as `packs/<code>/performance/extraits/` holds one table per year, `performance_<year>.csv`, with the
columns of `packs/fr/performance.py`. Figures are read as published, so many cannot be read: words, two figures in one cell.
They are counted, never guessed.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache

from modules.dette_publique.scenarios import RACINE
from packs.commun import Dossier

HAUSSE, BAISSE = "Hausse", "Baisse"
ATTEINTE, AMELIORATION, SANS_AMELIORATION = "cible atteinte", "amélioration", "absence amélioration"
AVIS = (ATTEINTE, AMELIORATION, SANS_AMELIORATION)
ILLISIBLE = re.compile(r"#{5,}")  # a wording lost by the publisher's own export


def lire_nombre(texte: str) -> float | None:
    """A figure as the reports write them, a note in brackets and a unit left out. None when it is not one figure."""
    x = re.sub(r"\s*\([^)]*\)\s*$", "", texte.strip())
    if m := re.fullmatch(r"(\d+) mois(?: et (\d+) jours?)?", x):
        return int(m[1]) + int(m[2] or 0) / 30.5
    x = re.sub(r"\s", "", x).replace(",", ".").replace("−", "-")
    m = re.fullmatch(r"(?:[<>]=?|[≤≥~])?([+-]?\d+(?:\.\d+)?)[%p*]?", x)
    return float(m[1]) if m else None


@dataclass(frozen=True)
class Indicateur:
    mission: str
    programme: str  # its code
    nom_programme: str
    indicateur: str
    sous_indicateur: str
    unite: str
    sens: str | None  # Hausse, Baisse, or None when neither the publisher nor the target tells
    avant: float | None
    cible: float | None
    constat: float | None
    cible_suivante: float | None
    avis: str  # the publisher's own mark

    @property
    def nom(self) -> str:
        connus = [x for x in dict.fromkeys((self.indicateur, self.sous_indicateur)) if not ILLISIBLE.search(x)]
        return " : ".join(connus) or "libellé illisible à la source"

    @property
    def cle(self) -> tuple[str, str, str]:
        return self.programme, *(re.sub(r"\W+", " ", x).strip().lower() for x in (self.indicateur, self.sous_indicateur))

    @property
    def calcul(self) -> str | None:
        """The mark arithmetic gives, in the publisher's own words. None when a figure or the direction is missing."""
        if None in (self.sens, self.avant, self.cible, self.constat):
            return None
        signe = 1 if self.sens == HAUSSE else -1
        if signe * (self.constat - self.cible) >= 0:
            return ATTEINTE
        return AMELIORATION if signe * (self.constat - self.avant) > 0 else SANS_AMELIORATION


def _sens(dit: str, cible: str) -> str | None:
    if dit in (HAUSSE, BAISSE):
        return dit
    # Only a target written as a bound says the direction by itself. Its place beside last year's figure does not: a target
    # below last year's result is often a target already met, not a wish to go down.
    return {">": HAUSSE, "≥": HAUSSE, "<": BAISSE, "≤": BAISSE}.get(cible.strip()[:1]) if not dit else None


def pays_couverts() -> dict[str, list[int]]:
    sortie: dict[str, list[int]] = {}
    for c in sorted((RACINE / "packs").glob("*/performance/extraits/performance_*.csv")):
        sortie.setdefault(c.parents[2].name, []).append(int(c.stem.rpartition("_")[2]))
    return sortie


@cache
def indicateurs(pays: str, annee: int) -> tuple[Indicateur, ...]:
    """The publisher's indicators of result: those it gives for context alone are left out."""
    lignes = Dossier(RACINE / "packs" / pays / "performance").lire_table(f"performance_{annee}")
    return tuple(
        Indicateur(
            x["mission"], str(int(float(x["code_programme"]))), x["programme"], x["indicateur"], x["sous_indicateur"], x["unite"],
            _sens(x["sens"], x["cible"]), *(lire_nombre(x[c]) for c in ("avant", "cible", "constat", "cible_suivante")), x["avis"],
        )
        for x in lignes
        if x["contexte"] != "Oui"
    )  # fmt: skip


@dataclass(frozen=True)
class Bilan:
    total: int
    sans_avis: int  # the publisher gives no mark: figure missing, or set aside
    avis: Counter  # among the marked ones

    @property
    def part_atteinte(self) -> float:
        return self.avis[ATTEINTE] / self.avis.total() if self.avis.total() else 0.0


def bilan(lus: Iterable[Indicateur]) -> Bilan:
    lus = list(lus)
    avis = Counter(x.avis for x in lus if x.avis in AVIS)
    return Bilan(len(lus), len(lus) - avis.total(), avis)


def par_mission(pays: str, annee: int) -> dict[str, Bilan]:
    groupes: dict[str, list[Indicateur]] = {}
    for x in indicateurs(pays, annee):
        groupes.setdefault(x.mission, []).append(x)
    return {m: bilan(xs) for m, xs in sorted(groupes.items())}


def desaccords(pays: str, annee: int) -> tuple[list[Indicateur], int]:
    """Where the published figures do not give the published mark, and how many could be checked."""
    verifiables = [x for x in indicateurs(pays, annee) if x.calcul and x.avis in AVIS]
    return [x for x in verifiables if x.calcul != x.avis], len(verifiables)


@dataclass(frozen=True)
class CibleDeplacee:
    indicateur: Indicateur  # as reported the second year
    annoncee: float  # the target for that year in the report before
    plus_facile: bool | None  # None when the direction is not known


def cibles_deplacees(pays: str, annee: int) -> tuple[list[CibleDeplacee], int]:
    """Targets for a year that are not those the previous report announced, and how many could be compared.

    An indicator is followed by its wording, since its code can change; one that was reworded is lost here.
    """

    def uniques(lus: Iterable[Indicateur]) -> dict[tuple, Indicateur]:
        lus = [x for x in lus if not ILLISIBLE.search(x.indicateur + x.sous_indicateur)]
        nombre = Counter(x.cle for x in lus)
        return {x.cle: x for x in lus if nombre[x.cle] == 1}

    avant, apres = uniques(indicateurs(pays, annee - 1)), uniques(indicateurs(pays, annee))
    sortie, compares = [], 0
    for cle, x in apres.items():
        annoncee = avant[cle].cible_suivante if cle in avant else None
        if annoncee is None or x.cible is None:
            continue
        compares += 1
        if x.cible != annoncee:
            facile = None if x.sens is None else (x.cible < annoncee) == (x.sens == HAUSSE)
            sortie.append(CibleDeplacee(x, annoncee, facile))
    return sortie, compares
