"""Reads runs of the firms: what a shock adds to failures, how much of it travels along the chains, and how it stands beside published figures."""

import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, fields, replace
from functools import cache
from statistics import fmean

from modules.faillites.modele import (
    HYPOTHESES,
    SANS_CHOC,
    Choc,
    Choix,
    Trimestre,
    lire_choix,
    lire_fiche,
    lire_reactions,
    simuler,
)

GRAINES = tuple(range(1, 9))  # populations drawn; every figure is their average
ANNEES = 3


@dataclass(frozen=True)
class Annee:
    defaillances: float
    emplois: float  # thousands
    credits: float  # billions
    impayes: float  # billions
    activite: float  # sales, in % of normal
    solidite: float  # banks' own funds, in % of weighted assets
    secteurs: dict[str, float]  # failures by sector


@dataclass(frozen=True)
class Effet:
    """One year with the shock against the same year without it, in % for failures and jobs, in points for the rest."""

    defaillances: float
    emplois: float
    chaines: float  # part of the rise in failures that unpaid bills and lost orders explain, in points
    bornes: tuple[float, float]  # lowest and highest rise in failures among the populations drawn
    activite: float
    solidite: float


def _annees(q: list[Trimestre]) -> list[Annee]:
    sortie = []
    for i in range(0, len(q), 4):
        x = q[i : i + 4]
        sommes = (sum(getattr(t, k) for t in x) for k in ("total", "emplois", "credits", "impayes"))
        secteurs: dict[str, float] = {}
        for t in x:
            for (secteur, _), n in t.defaillances.items():
                secteurs[secteur] = secteurs.get(secteur, 0.0) + n
        sortie.append(Annee(*sommes, fmean(t.activite for t in x), x[-1].solidite, secteurs))
    return sortie


@cache
def _jouer(pays: str, c: Choix, demande: tuple, choc: tuple[tuple[str, object], ...], annees: int, graine: int) -> list[Annee]:
    return _annees(simuler(pays, c, Choc(dict(demande), **dict(choc)), 4 * annees, graine))


def jouer(pays: str, c: Choix, choc: Choc, annees: int = ANNEES, graines: Iterable[int] = GRAINES) -> list[list[Annee]]:
    """One list of years for each population drawn."""
    demande = tuple(sorted(choc.demande.items()))
    reste = tuple((f.name, getattr(choc, f.name)) for f in fields(choc) if f.name != "demande")
    return [_jouer(pays, c, demande, reste, annees, g) for g in graines]


def moyenne(jeux: list[list[Annee]]) -> list[Annee]:
    champs = ("defaillances", "emplois", "credits", "impayes", "activite", "solidite")
    return [
        Annee(
            *(fmean(getattr(x, k) for x in tirages) for k in champs),
            {s: fmean(x.secteurs.get(s, 0.0) for x in tirages) for s in tirages[0].secteurs},
        )
        for tirages in zip(*jeux, strict=True)
    ]


def effets(pays: str, c: Choix, choc: Choc, annees: int = ANNEES, graines: Iterable[int] = GRAINES) -> list[Effet]:
    graines = tuple(graines)
    avec, sans = jouer(pays, c, choc, annees, graines), jouer(pays, c, SANS_CHOC, annees, graines)
    seuls = jouer(pays, c, replace(choc, chaines=False), annees, graines)
    calmes = jouer(pays, c, Choc(chaines=False), annees, graines)
    sortie = []
    for i in range(annees):
        a, s, b, d = (moyenne(x)[i] for x in (avec, sans, seuls, calmes))
        total = 100 * (a.defaillances / s.defaillances - 1)
        tirages = [100 * (x[i].defaillances / y[i].defaillances - 1) for x, y in zip(avec, sans, strict=True)]
        sortie.append(
            Effet(
                total,
                100 * (a.emplois / s.emplois - 1),
                total - 100 * (b.defaillances - d.defaillances) / s.defaillances,
                (min(tirages), max(tirages)),
                a.activite - s.activite,
                a.solidite - s.solidite,
            )
        )
    return sortie


def par_secteur(pays: str, c: Choix, choc: Choc, graines: Iterable[int] = GRAINES) -> dict[str, tuple[float, float]]:
    """{sector: (failures without the shock, with it)}, the first year."""
    sans, avec = (moyenne(jouer(pays, c, x, ANNEES, graines))[0].secteurs for x in (SANS_CHOC, choc))
    return {k: (sans[k], avec[k]) for k in lire_fiche(pays)["secteurs"]}


def sensibilites(pays: str, choc: Choc, graines: Iterable[int] = GRAINES[:3]) -> list[tuple[str, float, float]]:
    """(name, rise in failures over the first two years at each end of the range), the widest first."""

    def hausse(c: Choix) -> float:
        a, s = (moyenne(jouer(pays, c, x, 2, graines)) for x in (choc, SANS_CHOC))
        return 100 * (sum(x.defaillances for x in a) / sum(x.defaillances for x in s) - 1)

    sortie = [(r.nom, *(hausse(lire_choix({r.cle: x})) for x in r.plage)) for r in lire_reactions().values()]
    return sorted(sortie, key=lambda x: -abs(x[2] - x[1]))


@dataclass(frozen=True)
class Controle:
    nom: str
    publie: float
    obtenu: float
    tolerance: float  # in the same unit
    unite: str
    source: str
    cale: bool

    @property
    def tenu(self) -> bool:
        return abs(self.obtenu - self.publie) <= self.tolerance


def controles(pays: str = "fr") -> list[Controle]:
    brut = tomllib.loads((HYPOTHESES / "faillites_publiees.toml").read_text(encoding="utf-8"))
    c, fiche = lire_choix(), lire_fiche(pays)
    comptes: dict[tuple[str, int], float] = {}
    for g in GRAINES:
        for t in simuler(pays, c, SANS_CHOC, 4 * ANNEES, g):
            for cle, n in t.defaillances.items():
                comptes[cle] = comptes.get(cle, 0.0) + n / ANNEES / len(GRAINES)
    normale = moyenne(jouer(pays, c, SANS_CHOC))
    recession = moyenne(jouer(pays, c, Choc({"tous": (brut["recession"]["pib"],)})))[0]
    tailles = [sum(n for (_, z), n in comptes.items() if z == y) for y in range(4)]
    obtenus = {
        "micro": tailles[0],
        "pme": tailles[1],
        "grandes": tailles[2] + tailles[3],
        "emplois": fmean(a.emplois for a in normale),
        "credits": 100 * fmean(a.credits for a in normale) / sum(fiche["tailles"]["credits"]),
        "recession": 100 * (recession.defaillances / normale[0].defaillances - 1),
    }
    sortie = [
        Controle(f"Défaillances, {s['nom'].lower()}", s["defaillances"], sum(n for (x, _), n in comptes.items() if x == k),
                 0.1 * s["defaillances"], "par an", fiche["defaillances"]["source"], True)
        for k, s in fiche["secteurs"].items()
    ]  # fmt: skip
    for k, x in brut.items():
        sortie.append(Controle(x["nom"], x["publie"], obtenus[k], x["tolerance"], x["unite"], x["source"], x.get("cale", False)))
    return sortie
