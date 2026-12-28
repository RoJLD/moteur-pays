"""Look up a commune of France and what the State pays it. Public figures, frozen in `packs/`: nothing is fetched or kept."""

import unicodedata
from dataclasses import dataclass
from functools import cache
from threading import Lock, Thread

from modules.dotations.formule import DEFAUT, essayer, lire_essai, lire_regles
from packs.fr.dgf import NOMS, PARTS, Calcul, Commune, communes, verses
from packs.fr.dgf_dire import expliquer

REGLES = "fr-dgf-2025"
MONTREES = 40
_verrou = Lock()


@dataclass(frozen=True)
class Fiche:
    commune: Commune
    annee: int
    parts: list[tuple[str, float, float, str]]  # name, paid, computed, why
    total: float
    par_habitant: float
    par_habitant_taille: float  # mean of the communes of its size
    essai: str
    solde: float
    source: str


def simplifier(texte: str) -> str:
    """Letters and digits alone, so that accents, hyphens and capitals do not matter. St and Ste are written out."""
    lettres = unicodedata.normalize("NFD", texte.casefold().replace("œ", "oe"))
    mots = "".join(c if c.isalnum() else " " for c in lettres if not unicodedata.combining(c)).split()
    return " ".join({"st": "saint", "ste": "sainte"}.get(m, m) for m in mots)


@cache
def _index() -> list[tuple[str, Commune]]:
    return sorted(((simplifier(x.nom), x) for x in communes().values()), key=lambda y: (y[0], y[1].code))


def chercher(mot: str) -> tuple[list[Commune], int]:
    """The communes a word points to, the exact name first, then the largest, and how many there are in all."""
    cle = simplifier(mot)
    if not cle:
        return [], 0
    if (x := communes().get(mot.strip().upper())) is not None:
        return [x], 1
    trouves = [(nom != cle, not nom.startswith(cle), -x["habitants"], x) for nom, x in _index() if cle in nom]
    trouves.sort(key=lambda y: (*y[:3], y[3].code))
    return [y[3] for y in trouves[:MONTREES]], len(trouves)


@cache
def _calculs() -> tuple[Calcul, dict[str, float], str, dict[int, float]]:
    essai = lire_essai(DEFAUT)
    _, soldes, avant, _ = essayer(essai)
    return avant, soldes, essai["nom"], _moyennes()


def calculs() -> tuple[Calcul, dict[str, float], str, dict[int, float]]:
    """The whole country, twice: a few seconds the first time, for one caller only."""
    with _verrou:
        return _calculs()


def preparer() -> None:
    """Start computing while the reader types a name."""
    Thread(target=calculs, daemon=True).start()


def _taille(x: Commune) -> int:
    return sum(x["habitants"] >= b for b in lire_regles(REGLES)["strates"]["bornes"])


def _total(code: str) -> float:
    return sum(verses()[p].get(code, 0.0) for p in PARTS)


def _moyennes() -> dict[int, float]:
    bornes = lire_regles(REGLES)["strates"]["bornes"]
    sommes: dict[int, list[float]] = {}
    for x in communes().values():
        s = sommes.setdefault(sum(x["habitants"] >= b for b in bornes), [0.0, 0.0])
        s[0] += _total(x.code)
        s[1] += x["habitants"]
    return {t: a / b for t, (a, b) in sommes.items() if b}


def fiche(code: str) -> Fiche | None:
    if (x := communes().get(code)) is None:
        return None
    regles = lire_regles(REGLES)
    c, soldes, essai, moyennes = calculs()
    pourquoi = expliquer(regles, x, c)
    parts = [(NOMS[p], verses()[p].get(code, 0.0), c.montants[p].get(code, 0.0), pourquoi[p]) for p in PARTS]
    total = _total(code)
    return Fiche(
        x,
        regles["annee"],
        parts,
        total,
        total / x["habitants"] if x["habitants"] else 0.0,
        moyennes[_taille(x)],
        essai,
        soldes.get(code, 0.0),
        "Montants et critères : ministère de l'Intérieur (DGCL), lus à l'observatoire des finances et de la gestion publique locales. Règles : notes techniques de 2025 du même ministère.",
    )
