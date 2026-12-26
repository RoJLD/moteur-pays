"""Set what was observed beside what was promised, and say what cannot be concluded.

The thresholds are a rule file of `regles/evaluation/`: where "partly kept" starts is a choice, not a fact. The share of the
promise that was reached is always given, so that anyone can judge otherwise.
"""

from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from pathlib import Path

from modules.evaluation.promesse import COUT, EFFET, NIVEAU, Constat, Evaluation, Promesse
from modules.reglement import Delai, construire, lire_delai, lire_fiche, lire_part

TENUE, PARTIE, NON_TENUE, CONTRAIRE = "tenue", "tenue en partie", "non tenue", "partie en sens contraire"
OUVERTE = "les constats ne permettent pas de trancher"
A_VENIR, SANS_CONSTAT = "pas encore à échéance", "échue, sans constat"
VERDICTS = (TENUE, PARTIE, NON_TENUE, CONTRAIRE, OUVERTE, A_VENIR, SANS_CONSTAT)


@dataclass(frozen=True)
class RendezVous:
    code: str
    nom: str
    delai: Delai  # from the day the reform came into force

    def __post_init__(self):
        if isinstance(self.delai, dict):
            object.__setattr__(self, "delai", lire_delai(self.delai, self.code))


@dataclass(frozen=True)
class ReglesEvaluation:
    nom: str
    source: str
    tolerance: Fraction  # share of the way that may be missing from a promise still said to be kept
    partielle: Fraction  # share of the way from which it is kept in part
    rendez_vous: tuple[RendezVous, ...] = field(default=())

    def __post_init__(self):
        for champ in ("tolerance", "partielle"):
            object.__setattr__(self, champ, lire_part(getattr(self, champ)))
        lus = tuple(x if isinstance(x, RendezVous) else construire(RendezVous, x, "rendez_vous") for x in self.rendez_vous)
        object.__setattr__(self, "rendez_vous", lus)
        if self.partielle > 1 - self.tolerance:
            raise ValueError("a promise cannot be kept before it is kept in part")


def lire_regles_evaluation(chemin: Path) -> ReglesEvaluation:
    return construire(ReglesEvaluation, lire_fiche(chemin), chemin.name)


def part_atteinte(p: Promesse, valeur: float) -> float | None:
    """How much of the way was covered: 1 at the target, 0 at the start, below 0 the other way. None for a cost."""
    return None if p.portee == COUT or p.cible == p.depart else (valeur - p.depart) / (p.cible - p.depart)


def juger_valeur(p: Promesse, valeur: float, r: ReglesEvaluation) -> str:
    if p.portee == COUT:
        plafond = p.cible if p.haut is None else p.haut
        return TENUE if valeur <= plafond + abs(plafond) * float(r.tolerance) else NON_TENUE
    if p.bas is not None and p.bas <= valeur <= p.haut:
        return TENUE
    if p.cible == p.depart or (p.bas is not None and p.bas < p.depart < p.haut):
        return NON_TENUE  # the promise was the range itself, on either side of the start
    part = part_atteinte(p, valeur)
    if p.bas is not None:  # the end of the range that asked for the least
        proche = min((p.bas, p.haut), key=lambda x: abs(x - p.depart))
        if proche != p.depart and (valeur - p.depart) / (proche - p.depart) >= 1:
            return TENUE
    if part >= 1 - r.tolerance:
        return TENUE
    if part >= r.partielle:
        return PARTIE
    return NON_TENUE if part >= 0 else CONTRAIRE


@dataclass(frozen=True)
class Lecture:
    constat: Constat
    part: float | None
    verdicts: tuple[str, ...]  # one, or several when the range of the figure allows several

    @property
    def verdict(self) -> str:
        return self.verdicts[0] if len(self.verdicts) == 1 else OUVERTE


@dataclass(frozen=True)
class Jugement:
    promesse: Promesse
    verdict: str
    lectures: tuple[Lecture, ...]  # at the date promised
    etapes: tuple[Lecture, ...]  # before it
    reserves: tuple[str, ...]


def _lire(p: Promesse, c: Constat, r: ReglesEvaluation) -> Lecture:
    valeurs = [c.valeur] if c.bas is None else [c.bas, c.valeur, c.haut]
    verdicts = tuple(dict.fromkeys(juger_valeur(p, v, r) for v in valeurs))
    return Lecture(c, part_atteinte(p, c.valeur), verdicts)


def juger(e: Evaluation, r: ReglesEvaluation, jour: date) -> list[Jugement]:
    """Every promise, as seen on a day."""
    sortie = []
    for p in e.promesses:
        lus = [_lire(p, c, r) for c in e.constats if c.promesse == p.code and c.jour <= jour]
        finales = tuple(x for x in lus if x.constat.jour >= p.echeance)
        etapes = tuple(x for x in lus if x.constat.jour < p.echeance)
        if finales:
            verdicts = {v for x in finales for v in x.verdicts}
            verdict = verdicts.pop() if len(verdicts) == 1 else OUVERTE
        else:
            verdict = A_VENIR if jour < p.echeance else SANS_CONSTAT
        reserves = []
        if p.portee == EFFET and p.bas is not None and p.bas < 0 < p.haut:
            reserves.append("La fourchette promise va d'une baisse à une hausse : elle engage peu.")
        if finales and p.portee == NIVEAU:
            reserves.append("Ce niveau a d'autres causes que la réforme : il ne dit pas ce qu'elle a changé.")
        if finales and all(x.constat.auteur == e.responsable for x in finales):
            reserves.append("Le seul constat vient de l'auteur de la promesse.")
        if finales and len({x.verdict for x in finales}) > 1:
            reserves.append("Les études ne donnent pas la même réponse.")
        sortie.append(Jugement(p, verdict, finales, etapes, tuple(reserves)))
    return sortie


@dataclass(frozen=True)
class Echeance:
    nom: str
    limite: date
    fait_le: date | None

    def en_retard(self, jour: date) -> bool:
        return (self.fait_le or jour) > self.limite


def echeances(e: Evaluation, r: ReglesEvaluation) -> list[Echeance]:
    """The evaluations the rules ask for. None are due before the reform is in force."""
    if e.en_vigueur_le is None:
        return []
    codes = {x.code for x in r.rendez_vous}
    if inconnus := {b.code for b in e.bilans} - codes:
        raise ValueError(f"evaluations the rules do not provide for: {', '.join(sorted(inconnus))}")
    faits = {code: min(b.jour for b in e.bilans if b.code == code) for code in {b.code for b in e.bilans}}
    return [Echeance(x.nom, x.delai.fin(e.en_vigueur_le), faits.get(x.code)) for x in r.rendez_vous]
