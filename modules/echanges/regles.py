"""Who may read what about people, why, and by which law, as data that a body can publish."""

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from modules.droits.mandats import DROITS
from modules.registres.regles import ReglesRegistres
from modules.reglement import Delai, construire, lire_delai, lire_fiche

VALEURS, OUI_NON = "valeurs", "oui ou non"


@dataclass(frozen=True)
class Lecture:
    """One kind of reading. Whatever no `Lecture` provides for is refused."""

    nom: str
    finalite: str
    base: str  # the law, or what stands for it
    detenteur: str  # code of the institution that keeps the data
    demandeur: str  # code of the one that reads them, the same for its own registers
    registre: str
    champs: tuple[str, ...]  # fields of the register, or `<link>.<field>` for those of a linked record
    identite: Mapping[str, str]  # field of the register to field of the form: what finds the person, never a common number
    procedures: tuple[str, ...] = ()  # names of the procedures of which one must be open. Empty: no request is needed
    droit: str = "instruire"  # what the reader's role must allow
    reponse: str = VALEURS
    age_minimum: int | None = None  # with "oui ou non": is the person that old? Without it: are the values given the right ones?
    formulaire: Mapping[str, str] | None = None  # field of the form to field read, to fill the form in for the person
    urgence: bool = False  # may be read without a request when someone's life depends on it, and is then always looked into
    differe: Delai | None = None  # how long the person waits to see it, when telling them would defeat an inspection

    def __post_init__(self):
        for x in ("champs", "procedures"):
            object.__setattr__(self, x, tuple(getattr(self, x)))
        if isinstance(self.differe, dict):
            object.__setattr__(self, "differe", lire_delai(self.differe, "differe"))
        if not self.finalite.strip() or not self.base.strip():
            raise ValueError("a reading says what for in `finalite`, and by which law in `base`")
        if not self.champs or not self.identite:
            raise ValueError("a reading names its `champs`, and the `identite` that finds the person")
        if self.droit not in DROITS:
            raise ValueError(f"unknown right: {self.droit}")
        if self.reponse not in (VALEURS, OUI_NON):
            raise ValueError(f"unknown answer: {self.reponse}, choose {VALEURS} or {OUI_NON}")
        if self.age_minimum is not None and (self.reponse != OUI_NON or len(self.champs) != 1):
            raise ValueError("`age_minimum` answers yes or no from one date")
        if self.formulaire and (self.reponse != VALEURS or set(self.formulaire.values()) - set(self.champs)):
            raise ValueError("`formulaire` is filled from the `champs` read, as values")


@dataclass(frozen=True)
class ReglesEchanges:
    nom: str
    source: str
    conservation: Delai  # of each line of the access log
    lectures: Mapping[str, Lecture]
    alerte_par_jour: int | None = None  # readings by one person in a day from which someone looks into it

    def __post_init__(self):
        if isinstance(self.conservation, dict):
            object.__setattr__(self, "conservation", lire_delai(self.conservation, "conservation"))
        lues = {k: v if isinstance(v, Lecture) else construire(Lecture, v, f"lectures.{k}") for k, v in self.lectures.items()}
        object.__setattr__(self, "lectures", lues)
        if self.alerte_par_jour is not None and self.alerte_par_jour < 1:
            raise ValueError("`alerte_par_jour` is 1 or more")

    def verifier(self, detenteur: str, registres: ReglesRegistres) -> None:
        """Refuse a reading of a field that the holder does not keep."""
        for code, x in self.lectures.items():
            if x.detenteur != detenteur:
                continue
            if x.registre not in registres.registres:
                raise ValueError(f"lectures.{code}: {detenteur} has no register {x.registre}")
            permis = {c.code for c in registres.registres[x.registre].champs}
            for lien, t in registres.liens.items():
                if x.registre in t.de:
                    permis |= {f"{lien}.{c.code}" for vers in t.vers for c in registres.registres[vers].champs}
            if inconnus := (set(x.champs) | set(x.identite)) - permis:
                raise ValueError(f"lectures.{code}: unknown field {', '.join(sorted(inconnus))}")

    def publier(self) -> str:
        """The list anyone may read: who gets what from whom, and by which law."""
        lignes = [f"# {self.nom}", "", self.source, ""]
        for x in self.lectures.values():
            quoi = "une réponse par oui ou non" if x.reponse == OUI_NON else ", ".join(x.champs)
            lignes.append(f"- **{x.nom}** : {x.demandeur} reçoit de {x.detenteur} {quoi}. {x.finalite}. Fondement : {x.base}.")
        return "\n".join(lignes) + "\n"


def lire_echanges(chemin: Path) -> ReglesEchanges:
    return construire(ReglesEchanges, lire_fiche(chemin), chemin.name)
