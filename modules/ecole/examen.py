"""The result of an exam: marks of the year, marks of the papers, pass and honours. Sums are exact, not rounded on the way."""

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from modules.reglement import Irregularite, construire, lire_fiche, lire_part

SUR = 20


@dataclass(frozen=True)
class Mention:
    note: float
    nom: str


@dataclass(frozen=True)
class ReglesExamen:
    nom: str
    source: str
    controle: Fraction  # weight of the marks of the year
    admis: float
    epreuves: Mapping[str, Fraction]  # paper to its weight
    mentions: tuple[Mention, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "controle", lire_part(self.controle))
        object.__setattr__(self, "epreuves", {k: Fraction(v) for k, v in self.epreuves.items()})
        lues = [construire(Mention, m, "mentions") if isinstance(m, dict) else m for m in self.mentions]
        object.__setattr__(self, "mentions", tuple(sorted(lues, key=lambda m: -m.note)))
        if not self.epreuves or min(self.epreuves.values()) <= 0:
            raise ValueError("each paper has a weight above 0")


def lire_examen(chemin: Path) -> ReglesExamen:
    return construire(ReglesExamen, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Resultat:
    moyenne: Fraction
    admis: bool
    mention: str = ""


def _note(quoi: str, x: float) -> Fraction:
    if isinstance(x, bool) or not isinstance(x, int | float) or not 0 <= x <= SUR:
        raise Irregularite(f"{quoi} : une note va de 0 à {SUR}")
    return Fraction(str(x))


def noter(regles: ReglesExamen, epreuves: Mapping[str, float], annee: Mapping[str, float] | None = None) -> Resultat:
    """`annee`: the average of each subject; None for someone who sits the papers alone.

    A missing paper stops here: whether it counts as 0 or is sat again is a decision, not a sum.
    """
    if set(epreuves) != set(regles.epreuves):
        ecart = sorted(set(epreuves) ^ set(regles.epreuves))
        raise Irregularite(f"Épreuves manquantes ou inconnues : {', '.join(ecart)}")
    total = sum(c * _note(k, epreuves[k]) for k, c in regles.epreuves.items()) / sum(regles.epreuves.values())
    if annee is not None:
        if not annee:
            raise Irregularite("Il manque les moyennes de l'année")
        controle = sum(_note(k, x) for k, x in annee.items()) / len(annee)
        total = regles.controle * controle + (1 - regles.controle) * total
    admis = total >= Fraction(str(regles.admis))
    mention = next((m.nom for m in regles.mentions if admis and total >= Fraction(str(m.note))), "")
    return Resultat(total, admis, mention)
