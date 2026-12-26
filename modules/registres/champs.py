"""One piece of information in a form or a register: its type, whether it is needed, and what makes a value valid."""

import re
from dataclasses import dataclass
from datetime import date

from modules.reglement import construire

TEXTE, NOMBRE, DATE, OUI_NON, CHOIX, LISTE = "texte", "nombre", "date", "oui_non", "choix", "liste"
TYPES = {TEXTE: str, NOMBRE: int | float, DATE: date, OUI_NON: bool, CHOIX: str, LISTE: list}


def luhn(numero: str) -> bool:
    """The check digit of many official numbers: French Siren and Siret, Swedish and Canadian ones, bank cards."""
    if not (numero.isascii() and numero.isdigit()):
        return False
    doubles = (2 * int(c) if i % 2 else int(c) for i, c in enumerate(reversed(numero)))
    return sum(x - 9 if x > 9 else x for x in doubles) % 10 == 0


CLES = {"luhn": luhn}


@dataclass(frozen=True)
class Champ:
    code: str
    nom: str
    type: str = TEXTE
    obligatoire: bool = True
    choix: tuple[str, ...] = ()
    champs: tuple["Champ", ...] = ()  # what each line of a `liste` holds
    raison: str = ""  # why it is asked
    format: str = ""  # a pattern the whole text must match
    attendu: str = ""  # the same in words, for whoever fills in the form
    minimum: float | None = None  # for a number
    cle: str = ""  # check digits, among CLES
    cle_sauf: tuple[str, ...] = ()  # beginnings of the numbers that do not follow the check

    def __post_init__(self):
        for x in ("choix", "cle_sauf"):
            object.__setattr__(self, x, tuple(getattr(self, x)))
        if self.type not in TYPES:
            raise ValueError(f"unknown type {self.type}, choose among {', '.join(TYPES)}")
        if (self.type == CHOIX) != bool(self.choix):
            raise ValueError(f"field {self.code}: `choix` lists the options of a field of type choix, and of no other")
        if (self.type == LISTE) != bool(self.champs):
            raise ValueError(f"field {self.code}: `champs` describes the lines of a field of type liste, and of no other")
        object.__setattr__(self, "champs", lire_champs(self.champs, f"field {self.code}"))
        if any(c.type == LISTE for c in self.champs):
            raise ValueError(f"field {self.code}: a list cannot hold another list")
        if (self.format or self.cle) and self.type != TEXTE:
            raise ValueError(f"field {self.code}: `format` and `cle` are for text")
        if bool(self.format) != bool(self.attendu):
            raise ValueError(f"field {self.code}: `format` and `attendu` go together")
        if self.minimum is not None and self.type != NOMBRE:
            raise ValueError(f"field {self.code}: `minimum` is for a number")
        if self.cle and self.cle not in CLES:
            raise ValueError(f"field {self.code}: unknown check {self.cle}, choose among {', '.join(CLES)}")
        if self.cle_sauf and not self.cle:
            raise ValueError(f"field {self.code}: `cle_sauf` needs `cle`")
        re.compile(self.format)

    def erreur(self, valeur) -> str | None:
        if valeur is None or valeur == "" or valeur == []:
            return f"« {self.nom} » est à remplir" if self.obligatoire else None
        # In Python a boolean is a number, and a moment is a date.
        if not isinstance(valeur, TYPES[self.type]) or (self.type == NOMBRE and isinstance(valeur, bool)):
            return f"« {self.nom} » n'est pas du type attendu : {self.type}"
        if self.type == DATE and type(valeur) is not date:
            return f"« {self.nom} » est un jour, sans heure"
        if self.type == NOMBRE and not abs(valeur) < float("inf"):
            return f"« {self.nom} » n'est pas un nombre"
        if self.minimum is not None and valeur < self.minimum:
            return f"« {self.nom} » : au moins {self.minimum}"
        if self.choix and valeur not in self.choix:
            return f"« {self.nom} » : choisir parmi {', '.join(self.choix)}"
        if self.format and not re.fullmatch(self.format, valeur):
            return f"« {self.nom} » : {self.attendu}"
        if self.cle and not valeur.startswith(self.cle_sauf) and not CLES[self.cle](valeur):
            return f"« {self.nom} » : ce numéro contient une faute de frappe"
        if self.type == LISTE:
            fautes = []
            for rang, ligne in enumerate(valeur, 1):
                lues = erreurs(self.champs, ligne) if isinstance(ligne, dict) else ["ce n'est pas une ligne de formulaire"]
                fautes += [f"« {self.nom} », ligne {rang} : {e}" for e in lues]
            return ". ".join(fautes) or None
        return None


def lire_champs(valeurs, ou: str) -> tuple[Champ, ...]:
    champs = tuple(x if isinstance(x, Champ) else construire(Champ, x, ou) for x in valeurs)
    if len({c.code for c in champs}) != len(champs):
        raise ValueError(f"{ou}: the same code is used twice")
    return champs


def erreurs(champs: tuple[Champ, ...], reponses: dict) -> list[str]:
    """Everything wrong at once, so that a form is not sent back several times."""
    connus = {c.code for c in champs}
    return [f"Champ inconnu : {c}" for c in sorted(set(reponses) - connus)] + [
        e for c in champs if (e := c.erreur(reponses.get(c.code)))
    ]
