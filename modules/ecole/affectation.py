"""Giving out places from ordered wishes and published points, so that each family can check the answer it got.

Pupils ask for their first wish; each school keeps those with the most points, for now; the others ask for their next wish, until
nobody moves (deferred acceptance, Gale and Shapley 1962). Two things follow: nobody is refused a place that went to someone with
fewer points, and putting one's true first choice first never costs anything.
"""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from modules.reglement import Irregularite, construire, lire_fiche


@dataclass(frozen=True)
class Critere:
    code: str
    nom: str
    points: int


@dataclass(frozen=True)
class ReglesAffectation:
    nom: str
    source: str
    criteres: tuple[Critere, ...]

    def __post_init__(self):
        lus = tuple(construire(Critere, c, "criteres") if isinstance(c, dict) else c for c in self.criteres)
        if len({c.code for c in lus}) != len(lus):
            raise ValueError("criteres: the same code is used twice")
        object.__setattr__(self, "criteres", lus)


def lire_affectation(chemin: Path) -> ReglesAffectation:
    return construire(ReglesAffectation, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Voeu:
    ecole: str
    criteres: tuple[str, ...] = ()  # those met for this school


@dataclass(frozen=True)
class Affectation:
    obtenu: dict[str, str | None]  # pupil to school
    explications: dict[str, tuple[str, ...]]  # one line for each wish refused


def _tirage(graine: str, ecole: str, eleve: str) -> str:
    """Settles ties. Anyone can do it again once `graine`, drawn in public after the wishes closed, is known."""
    return hashlib.sha256(f"{graine}|{ecole}|{eleve}".encode()).hexdigest()


def affecter(
    regles: ReglesAffectation, voeux: Mapping[str, Sequence[Voeu]], places: Mapping[str, int], graine: str
) -> Affectation:
    if not graine.strip():
        raise Irregularite("Le tirage au sort des égalités a besoin d'un nombre tiré en public")
    points = {c.code: c.points for c in regles.criteres}
    rangs: dict[tuple[str, str], tuple[int, str]] = {}  # the lowest goes first
    for eleve, liste in voeux.items():
        if len({v.ecole for v in liste}) != len(liste):
            raise Irregularite("Le même établissement figure deux fois dans une liste de vœux")
        for v in liste:
            if v.ecole not in places:
                raise Irregularite(f"Établissement inconnu : {v.ecole}")
            if inconnus := set(v.criteres) - points.keys():
                raise Irregularite(f"Critère inconnu : {', '.join(sorted(inconnus))}")
            rangs[v.ecole, eleve] = (-sum(points[c] for c in set(v.criteres)), _tirage(graine, v.ecole, eleve))
    gardes: dict[str, list[str]] = {e: [] for e in places}
    suivant, attente = dict.fromkeys(voeux, 0), list(voeux)
    while attente:
        eleve = attente.pop()
        if suivant[eleve] == len(voeux[eleve]):
            continue
        ecole = voeux[eleve][suivant[eleve]].ecole
        suivant[eleve] += 1
        gardes[ecole] = sorted([*gardes[ecole], eleve], key=lambda x: rangs[ecole, x])
        while len(gardes[ecole]) > places[ecole]:
            attente.append(gardes[ecole].pop())
    obtenu = {e: next((s for s, pris in gardes.items() if e in pris), None) for e in voeux}
    explications = {}
    for eleve, liste in voeux.items():
        lignes = []
        for v in liste:
            if v.ecole == obtenu[eleve]:
                break
            siens = -rangs[v.ecole, eleve][0]
            if not places[v.ecole]:
                lignes.append(f"{v.ecole} : aucune place")
                continue
            dernier = -rangs[v.ecole, gardes[v.ecole][-1]][0]
            fin = ", départagé par tirage au sort" if siens == dernier else ""
            lignes.append(f"{v.ecole} : {siens} points, le dernier admis en a {dernier}{fin}")
        explications[eleve] = tuple(lignes)
    return Affectation(obtenu, explications)
