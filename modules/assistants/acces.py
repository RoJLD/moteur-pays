"""What an assistant may read. It depends on who runs the model: a service outside, or a machine the institution controls.

Every text has a nature, given by whoever hands it over. Nothing reaches a model without passing `Lecture`.
"""

import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from modules.reglement import Irregularite, construire, lire_fiche

PUBLIC, GROUPE, ETAT, PERSONNEL = "public", "groupe", "etat", "personnel"
NATURES = {
    PUBLIC: "données publiques",
    GROUPE: "débats et documents réservés aux membres du groupe",
    ETAT: "données privées de l'État",
    PERSONNEL: "données personnelles",
}
EXTERIEUR, LOCAL = "exterieur", "local"
LIEUX = {EXTERIEUR: "un service extérieur", LOCAL: "une machine de l'institution"}


@dataclass(frozen=True)
class ReglesAssistants:
    nom: str
    source: str
    exterieur: tuple[str, ...]  # natures a service outside may read
    local: tuple[str, ...]  # natures a model on the institution's own machines may read
    adresses: tuple[str, ...]  # those machines
    tours: int = 8  # searches and calculations before the assistant must answer

    def __post_init__(self):
        for champ in (EXTERIEUR, LOCAL, "adresses"):
            object.__setattr__(self, champ, tuple(getattr(self, champ)))
        if inconnues := {*self.exterieur, *self.local} - set(NATURES):
            raise ValueError(f"unknown nature {', '.join(sorted(inconnues))}, choose among {', '.join(NATURES)}")
        if set(self.exterieur) - {PUBLIC}:
            raise ValueError("a service outside only reads public data: private data is for local models")
        if type(self.tours) is not int or self.tours < 1:
            raise ValueError("`tours` is a whole number, 1 at least")


def lire_regles_assistants(chemin: Path) -> ReglesAssistants:
    return construire(ReglesAssistants, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Source:
    """A text an assistant may be given. `nature` has no default: whoever hands it over must say what it is."""

    code: str
    nature: str
    contenu: str | Path  # a path is only read when needed

    def __post_init__(self):
        if self.nature not in NATURES:
            raise ValueError(f"{self.code}: unknown nature {self.nature}")

    @cached_property
    def texte(self) -> str:
        return self.contenu.read_text(encoding="utf-8") if isinstance(self.contenu, Path) else self.contenu


# What identifies someone at a glance. It catches a slip, not every way to name a person.
IDENTIFIANTS = {
    "une adresse e-mail": r"[\w.+-]+@[\w-]+\.\w+",
    "un numéro de téléphone": r"(?<!\d)(?:\+33 ?|0)[1-9](?:[ .-]?\d{2}){4}(?!\d)",
    "un numéro de sécurité sociale": r"(?<!\d)[12] ?\d{2} ?\d{2} ?\d[\dAB] ?\d{3} ?\d{3}(?: ?\d{2})?(?!\d)",
    "un numéro de compte": r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b",
}


@dataclass
class Lecture:
    """What one assistant read for one task: the only way for a text to reach the model, and what its quotes are checked against."""

    regles: ReglesAssistants
    lieu: str
    lus: dict[str, str] = field(default_factory=dict)

    def exiger(self, nature: str) -> None:
        if nature not in getattr(self.regles, self.lieu):
            raise Irregularite(f"Cette IA tourne sur {LIEUX[self.lieu]} : elle ne lit pas les {NATURES[nature]}")

    def ouvrir(self, source: Source, extrait: str | None = None) -> str:
        """The text, or the part of it that is shown."""
        self.exiger(source.nature)
        return self.noter(source.code, source.texte if extrait is None else extrait)

    def noter(self, code: str, texte: str) -> str:
        self.lus[code] = f"{self.lus[code]}\n{texte}" if code in self.lus else texte
        return texte

    def message(self, texte: str) -> str:
        """What a person typed. Nobody can tell its nature for sure: what obviously names someone stays inside."""
        if PERSONNEL not in getattr(self.regles, self.lieu):
            for quoi, motif in IDENTIFIANTS.items():
                if re.search(motif, texte):
                    raise Irregularite(
                        f"Votre message contient {quoi}, et cette IA tourne sur {LIEUX[self.lieu]}. Retirez-le, ou prenez une IA locale"
                    )
        return self.noter("message", texte)
