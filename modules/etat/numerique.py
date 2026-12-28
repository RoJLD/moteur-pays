"""A State's big IT projects, edition after edition of the list it publishes, and what it must ask before starting one."""

import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from statistics import median

ARRONDI = 0.01  # a cost is sometimes given to the nearest tenth of a million: a smaller move than this share is not one


@dataclass(frozen=True)
class Releve:
    """One project as one edition describes it."""

    edition: str
    ministere: str
    projet: str
    cout: float | None  # millions
    duree: float | None  # years


@dataclass(frozen=True)
class Suivi:
    projet: str
    ministere: str
    editions: tuple[str, ...]
    couts: tuple[float, float] | None  # first and last published
    durees: tuple[float, float] | None

    @property
    def hausse(self) -> float | None:
        """Share by which the cost moved: 0.5 for half as much again."""
        return self.couts[1] / self.couts[0] - 1 if self.couts and self.couts[0] else None

    @property
    def allongement(self) -> float | None:
        return self.durees[1] - self.durees[0] if self.durees else None


def meme_nom(nom: str) -> str:
    """Two editions rarely write a name alike: accents, capitals, dashes and spaces are left out."""
    plat = unicodedata.normalize("NFKD", nom).casefold()
    return "".join(c for c in plat if c.isalnum())


def suivre(releves: Iterable[Releve]) -> list[Suivi]:
    """Each project from its first to its last edition. A project that was renamed counts as two."""
    groupes: dict[str, list[Releve]] = defaultdict(list)
    for r in sorted(releves, key=lambda r: r.edition):
        groupes[meme_nom(r.projet)].append(r)

    def bouts(valeurs: list[float | None]) -> tuple[float, float] | None:
        connues = [v for v in valeurs if v is not None]
        return (connues[0], connues[-1]) if len(connues) > 1 else None

    return [
        Suivi(
            g[-1].projet,
            g[-1].ministere,
            tuple(dict.fromkeys(r.edition for r in g)),
            bouts([r.cout for r in g]),
            bouts([r.duree for r in g]),
        )
        for g in groupes.values()
    ]


@dataclass(frozen=True)
class Derive:
    suivis: int
    en_hausse: float  # share of the projects whose cost rose
    en_baisse: float
    hausse_mediane: float
    allongement_median: float
    avant: float  # millions, first costs added up
    apres: float


def derive(suivis: Iterable[Suivi], editions: int) -> Derive:
    """What happened to projects seen in at least that many editions, with a cost and a duration both at the start and the end."""
    gardes = [s for s in suivis if len(s.editions) >= editions and s.hausse is not None and s.allongement is not None]
    if not gardes:
        raise ValueError("Aucun projet suivi assez longtemps")
    n = len(gardes)
    return Derive(
        n,
        sum(s.hausse > ARRONDI for s in gardes) / n,
        sum(s.hausse < -ARRONDI for s in gardes) / n,
        median(s.hausse for s in gardes),
        median(s.allongement for s in gardes),
        sum(s.couts[0] for s in gardes),
        sum(s.couts[1] for s in gardes),
    )


@dataclass(frozen=True)
class Avis:
    """From which amount a purchase must first be shown, and what no answer means."""

    objet: str
    nom: str
    debut: date
    seuil: float  # millions
    jours: int
    silence: str
    lien: str = ""


def avis_requis(regles: Iterable[Avis], objet: str, montant: float, jour: date) -> Avis | None:
    """The rule that makes the purchase wait, or None when it can start at once."""
    siennes = [r for r in regles if r.objet == objet]
    if not siennes:
        raise ValueError(f"Aucune règle pour « {objet} »")
    en_vigueur = [r for r in siennes if r.debut <= jour]
    if not en_vigueur:
        return None
    regle = max(en_vigueur, key=lambda r: r.debut)
    return regle if montant >= regle.seuil else None
