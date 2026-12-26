"""What a reform promised, frozen on the day it was decided, and what was observed since.

A promise is about a level (unemployment at 7 %), an effect (300,000 more jobs than without the reform) or a cost. The three are
never mixed: a level that was reached does not show that the reform did it, and an effect cannot be read in the statistics, only
in a study that says what would have happened without the reform.

The promises have a fingerprint. Publish it with the act, and nobody can lower the target afterwards without it showing.
"""

import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from modules.deliberation.actes import Registre
from modules.deliberation.textes import Texte, empreinte
from modules.reglement import construire

NIVEAU, EFFET, COUT = "niveau", "effet", "cout"
PORTEES = {NIVEAU: "niveau à atteindre", EFFET: "effet de la réforme", COUT: "coût"}
ANNEXE = "annexe, promesses"


@dataclass(frozen=True)
class Promesse:
    code: str
    nom: str
    unite: str
    portee: str
    echeance: date
    cible: float
    source: str
    depart: float | None = None  # needed for a level; an effect starts from 0
    bas: float | None = None  # the range announced, if any
    haut: float | None = None
    serie: str | None = None  # where to read the level by itself, see `modules/evaluation/lecture.py`
    lien: str = ""

    def __post_init__(self):
        if self.portee not in PORTEES:
            raise ValueError(f"unknown kind of promise {self.portee}, choose among {', '.join(PORTEES)}")
        if self.portee == EFFET:
            if self.depart not in (None, 0):
                raise ValueError(f"{self.code}: an effect is counted from what would have happened, so it has no `depart`")
            object.__setattr__(self, "depart", 0.0)
        if self.portee == NIVEAU and self.depart is None:
            raise ValueError(f"{self.code}: a level needs its `depart`, or nothing tells how far it had to go")
        if self.portee == NIVEAU and self.depart == self.cible:
            raise ValueError(f"{self.code}: the target is where it started")
        if self.serie and self.portee != NIVEAU:
            raise ValueError(f"{self.code}: statistics show a level, not {PORTEES[self.portee]}")
        if (self.bas is None) != (self.haut is None):
            raise ValueError(f"{self.code}: give both ends of the range, or neither")
        if self.bas is not None and not self.bas <= self.cible <= self.haut:
            raise ValueError(f"{self.code}: the target is outside its own range")


@dataclass(frozen=True)
class Constat:
    promesse: str
    jour: date  # what the figure is about, not when it was published
    valeur: float
    methode: str
    source: str
    auteur: str
    portee: str
    bas: float | None = None
    haut: float | None = None
    lien: str = ""

    def __post_init__(self):
        if (self.bas is None) != (self.haut is None):
            raise ValueError(f"{self.promesse}: give both ends of the range, or neither")
        if self.bas is not None and not self.bas <= self.valeur <= self.haut:
            raise ValueError(f"{self.promesse}: the figure is outside its own range")


@dataclass(frozen=True)
class Bilan:
    """An evaluation that was due and was made."""

    code: str
    jour: date
    source: str


@dataclass(frozen=True)
class Evaluation:
    nom: str
    source: str
    pays: str
    decidee_le: date
    responsable: str  # who made the promises: a verdict of theirs is not independent
    promesses: tuple[Promesse, ...]
    en_vigueur_le: date | None = None
    constats: tuple[Constat, ...] = ()
    bilans: tuple[Bilan, ...] = ()
    empreinte: str = ""  # of the promises, as published
    limites: tuple[str, ...] = field(default=())

    def __post_init__(self):
        for champ, classe in (("promesses", Promesse), ("constats", Constat), ("bilans", Bilan)):
            lus = tuple(x if isinstance(x, classe) else construire(classe, x, champ) for x in getattr(self, champ))
            object.__setattr__(self, champ, lus)
        object.__setattr__(self, "limites", tuple(self.limites))
        portees = {p.code: p.portee for p in self.promesses}
        if not self.promesses or len(portees) != len(self.promesses):
            raise ValueError("an evaluation needs promises, each with its own code")
        for c in self.constats:
            if c.promesse not in portees:
                raise ValueError(f"unknown promise: {c.promesse}")
            if c.portee != portees[c.promesse]:
                raise ValueError(
                    f"{c.promesse}: a figure about « {c.portee} » says nothing of a promise about « {portees[c.promesse]} »"
                )
        if self.empreinte and self.empreinte != empreinte_promesses(self.promesses):
            raise ValueError("the promises are not those that were frozen: their fingerprint differs")


def _annexe(promesses: tuple[Promesse, ...]) -> tuple[str, ...]:
    """The promises as an act can publish them, one paragraph each."""

    def ligne(p: Promesse) -> str:
        fourchette = f", entre {p.bas:g} et {p.haut:g}" if p.bas is not None else ""
        depart = f", depuis {p.depart:g}" if p.portee == NIVEAU else ""
        return f"{p.nom} ({PORTEES[p.portee]}) : {p.cible:g} {p.unite}{fourchette}{depart}, au {p.echeance:%d/%m/%Y} [{p.code}]"

    return tuple(ligne(p) for p in promesses)


def empreinte_promesses(promesses: tuple[Promesse, ...]) -> str:
    """Of what was promised only: a link that moved or a source better quoted changes nothing."""
    return empreinte(list(_annexe(promesses)))


def annexer(texte: Texte, promesses: tuple[Promesse, ...]) -> Texte:
    """The act with its promises as a last article, so that the register of acts dates and protects them."""
    if ANNEXE in texte.articles:
        raise ValueError("this text already carries promises")
    return Texte(texte.titre, {**texte.articles, ANNEXE: _annexe(promesses)})


def verifier_publication(e: Evaluation, registre: Registre, numero: str) -> list[str]:
    """What stops these promises from being those of the published act."""
    if numero not in registre.actes():
        return [f"Acte introuvable : {numero}"]
    erreurs = registre.verifier()
    articles = dict(registre.actes()[numero]["texte"]["articles"])
    if ANNEXE not in articles:
        erreurs.append(f"{numero} a été publié sans ses promesses")
    elif tuple(articles[ANNEXE]) != _annexe(e.promesses):
        erreurs.append(f"Les promesses évaluées ne sont pas celles publiées avec {numero}")
    return erreurs


def lire_evaluation(chemin: Path) -> Evaluation:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    return construire(Evaluation, fiche, chemin.name)


# (country, series, year) to (value, source), or None when it is not published yet
Lecteur = Callable[[str, str, int], tuple[float, str] | None]


def completer(e: Evaluation, lire: Lecteur) -> Evaluation:
    """Add what the country's own data say at the date promised."""
    ajouts = []
    for p in e.promesses:
        if p.serie and (lu := lire(e.pays, p.serie, p.echeance.year)):
            ajouts.append(Constat(p.code, p.echeance, lu[0], "Statistique publiée", lu[1], "Statistique publique", p.portee))
    return Evaluation(**{**vars(e), "constats": (*e.constats, *ajouts)})
