"""Whom to check, what checks find, and who checks the administration.

Three pieces. `choisir` lists returns to look at, by written criteria and partly at random. `mesurer` tells what the random part
says about everyone, which the chosen part cannot. `auditer` reads tax accounts from the other side: what the administration itself
did late, alone or beyond its powers. Nothing here decides anything about anyone: a person opens each check, and answers for it.
"""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from math import sqrt
from pathlib import Path

from modules.dette_publique.scenarios import RACINE
from modules.fiscalite.compte import CENTIME, Compte
from modules.reglement import Irregularite, construire, lire_fiche, lire_part
from modules.regles.calcul import Calcul, lire_situation
from modules.regles.legislation import Legislation, lire_legislation

CONTROLES = RACINE / "regles" / "impots" / "controles"


@dataclass(frozen=True)
class Ciblage:
    nom: str
    source: str
    regles: tuple[str, ...]  # rule files that hold the criteria, from the root of the repository
    criteres: dict[str, float]  # rule that is true or false, to its weight
    hasard: str  # share of the places drawn at random, as a fraction

    def __post_init__(self):
        object.__setattr__(self, "regles", tuple(self.regles))
        lire_part(self.hasard)
        if inconnus := set(self.criteres) - set(self.loi.regles):
            raise ValueError(f"unknown criteria: {', '.join(sorted(inconnus))}")
        if len({self.loi.regles[c].entite for c in self.criteres}) != 1 or min(self.criteres.values()) <= 0:
            raise ValueError("criteria are about one kind of taxpayer, and each has a weight above 0")

    @property
    def loi(self) -> Legislation:
        return lire_legislation(*(RACINE / r for r in self.regles))


def lire_ciblage(chemin: Path) -> Ciblage:
    return construire(Ciblage, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Choix:
    code: str
    raisons: tuple[str, ...]  # the criteria met, in words; empty when drawn at random
    score: float

    @property
    def au_hasard(self) -> bool:
        return not self.raisons


def choisir(ciblage: Ciblage, dossiers: Mapping[str, Mapping[str, float]], places: int, graine: str, jour: date) -> list[Choix]:
    """Which returns to look at. The draw comes first, among everyone, so that it stays true to all; then the highest scores.

    `graine` is a seed published beforehand: anyone who holds the list can draw again and find the same names.
    """
    if not 0 < places <= len(dossiers):
        raise Irregularite("Le nombre de contrôles va de 1 au nombre de dossiers")
    loi = ciblage.loi
    entite = next(loi.regles[c].entite for c in ciblage.criteres)
    calcul = Calcul(loi, lire_situation(loi, {entite: {k: dict(v) for k, v in dossiers.items()}}), jour)
    tires = random.Random(graine).sample(sorted(dossiers), -int(-places * lire_part(ciblage.hasard) // 1))
    choix = [Choix(code, (), 0.0) for code in tires]
    notes = []
    for code in set(dossiers) - set(tires):
        vrais = [c for c in ciblage.criteres if calcul.valeur(c, code)]
        if vrais:
            notes.append(Choix(code, tuple(loi.regles[c].nom for c in vrais), sum(ciblage.criteres[c] for c in vrais)))
    return choix + sorted(notes, key=lambda c: (-c.score, c.code))[: places - len(tires)]


@dataclass(frozen=True)
class Mesure:
    """What checks found, in money per return."""

    au_hasard: float
    cible: float | None
    manque: float  # for everyone, from the random part only
    marge: float | None  # 1.96 standard errors; too short when a few returns hide most of the money. Unknown with one check
    trompeur: float  # the same total if every check were taken as typical


def mesurer(choix: Sequence[Choix], trouve: Mapping[str, float], population: int) -> Mesure:
    """How much is missing among everyone. Chosen returns are worse than the others: they say nothing about the whole."""
    hasard = [trouve[c.code] for c in choix if c.au_hasard]
    cible = [trouve[c.code] for c in choix if not c.au_hasard]
    if not hasard:
        raise Irregularite("Sans contrôle au hasard, rien ne dit ce qui manque chez les autres")
    n, moyenne = len(hasard), sum(hasard) / len(hasard)
    marge = None
    if n > 1:
        variance = sum((x - moyenne) ** 2 for x in hasard) / (n - 1)
        marge = 1.96 * population * sqrt(variance / n * (1 - n / population))
    return Mesure(
        moyenne, sum(cible) / len(cible) if cible else None, population * moyenne, marge,
        population * sum(hasard + cible) / (n + len(cible)),
    )  # fmt: skip


@dataclass(frozen=True)
class Constat:
    compte: str
    quoi: str
    gravite: str  # erreur, retard or alerte


def auditer(comptes: Sequence[Compte], jour: date, alerte: int = 90) -> list[Constat]:
    """What the administration should answer for, account by account. `alerte` is how many days ahead a lost claim shows."""
    constats = []
    for c in comptes:

        def noter(gravite: str, quoi: str, c=c):
            constats.append(Constat(c.redevable, quoi, gravite))

        auteurs = {e["code"]: e["auteur"] for e in c.evenements if e["genre"] == "proposition"}
        for e in c.evenements:
            if e["jour"] > jour:
                break
            if e["genre"] == "réponse" and e["auteur"] == auteurs[e["code"]]:
                noter("erreur", f"{e['code']} : la même personne propose la rectification et juge les observations")
            if e["genre"] == "décision":
                r = next(x for x in c.evenements if x["genre"] == "réclamation" and x["code"] == e["code"])
                if e["jour"] > c.silence(e["code"]):
                    noter("retard", f"{e['code']} : réponse après le {c.silence(e['code']):%d/%m/%Y}")
                rectifie = [x for x in c.evenements if x["genre"] == "recouvrement" and x["jour"] == c.creance(r["creance"]).jour]
                if e["auteur"] in {auteurs.get(x["code"]) for x in rectifie}:
                    noter("erreur", f"{e['code']} : la même personne a rectifié l'impôt et répond à la réclamation")
        repondues = {e["code"] for e in c.evenements if e["genre"] == "décision" and e["jour"] <= jour}
        for e in c.evenements:
            if e["genre"] == "réclamation" and e["code"] not in repondues and c.silence(e["code"]) < jour:
                noter("retard", f"{e['code']} : sans réponse depuis le {e['jour']:%d/%m/%Y}")
        for s in c.situations(jour):
            code, fin = s.creance.code, c.prescription(s.creance.code)
            if s.reste < CENTIME:
                continue
            if fin < jour:
                noter("erreur", f"{code} : {s.reste:.2f} € prescrits depuis le {fin:%d/%m/%Y}".replace(".", ",", 1))
            elif fin <= jour + timedelta(days=alerte):
                noter("alerte", f"{code} : {s.reste:.2f} € seront prescrits après le {fin:%d/%m/%Y}".replace(".", ",", 1))
        for cle in dict.fromkeys(e["cle"] for e in c.evenements if "cle" in e):
            if (trop := c.trop_verse(*cle, jour)) >= CENTIME and any(x.cle == cle for x in c.creances()):
                noter("retard", f"{cle[0]} {cle[1]} : {trop:.2f} € à rendre".replace(".", ",", 1))
    return constats


def bilan(comptes: Sequence[Compte], jour: date) -> dict[str, float]:
    """Where every euro asked for went. The parts add up: what was asked for is paid, waived or still owed."""
    s = [x for c in comptes for x in c.situations(jour)]
    return {
        "impôt demandé": round(sum(x.droits for x in s), 2),
        "majorations": round(sum(x.majorations for x in s), 2),
        "intérêts": round(sum(x.interets for x in s), 2),
        "payé": round(sum(x.paye for x in s), 2),
        "remis": round(sum(x.remis for x in s), 2),
        "reste dû": round(sum(x.reste for x in s), 2),
    }
