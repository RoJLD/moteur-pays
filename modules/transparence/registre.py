"""Who decides, what they own or do elsewhere, whom they met, and who came to influence what.

Two sides tell the same story: the person who decides publishes a diary, the one who came to see them reports it. Neither
is believed over the other; `controles.py` sets them side by side. People and bodies are codes, their names kept in one place.
"""

import tomllib
from dataclasses import dataclass, field, fields
from datetime import date
from pathlib import Path

from modules.reglement import Irregularite, construire
from socle.periode import Periode

GENRES = {
    "emploi": "activité rémunérée",
    "conseil": "activité de conseil",
    "direction": "direction d'un organisme",
    "participation": "parts dans une société",
    "benevolat": "fonction bénévole",
    "mandat": "mandat électif",
    "proche": "activité du conjoint ou d'un proche",
}
SIENNE, AUTRE = "representant", "responsable"  # who asked for a contact


@dataclass(frozen=True)
class Organisme:
    code: str
    nom: str
    secteur: str = ""


@dataclass(frozen=True)
class Responsable:
    code: str
    nom: str
    fonction: str
    debut: date
    fin: date | None = None  # the first day out of office


@dataclass(frozen=True)
class Interet:
    responsable: str
    organisme: str
    genre: str
    debut: date
    fin: date | None = None
    declare_le: date | None = None  # None: known from elsewhere, never declared
    montant: float | None = None
    detail: str = ""
    tiers: str = ""  # name of the relative, for `proche`
    adresse: str = ""

    def __post_init__(self):
        if self.genre not in GENRES:
            raise ValueError(f"unknown kind of interest {self.genre}, choose among {', '.join(GENRES)}")

    @property
    def periode(self) -> Periode:
        return Periode(self.debut, self.fin)


@dataclass(frozen=True)
class Declaration:
    """A return sent on taking or leaving office, even when it holds nothing."""

    responsable: str
    jour: date


@dataclass(frozen=True)
class Cadeau:
    responsable: str
    organisme: str
    jour: date
    valeur: float
    objet: str
    declare_le: date | None = None


@dataclass(frozen=True)
class Rencontre:
    """A line of the diary published by the person who decides."""

    responsable: str
    organisme: str
    jour: date
    objet: str
    texte: str | None = None
    publiee_le: date | None = None


@dataclass(frozen=True)
class Representant:
    organisme: str
    inscrit_le: date | None = None
    radie_le: date | None = None

    def inscrit(self, jour: date) -> bool:
        return self.inscrit_le is not None and Periode(self.inscrit_le, self.radie_le).contient(jour)


@dataclass(frozen=True)
class Action:
    """A contact as reported by the one who came."""

    organisme: str
    responsable: str
    jour: date
    objet: str
    texte: str | None = None
    initiative: str = SIENNE
    declaree_le: date | None = None  # None: known from elsewhere, never reported

    def __post_init__(self):
        if self.initiative not in (SIENNE, AUTRE):
            raise ValueError(f"a contact is asked for by {SIENNE} or {AUTRE}, not {self.initiative}")


@dataclass(frozen=True)
class Decision:
    """A text on its way, whom it bears on, and who took part in deciding it."""

    code: str
    titre: str
    jour: date
    organismes: tuple[str, ...] = ()
    secteurs: tuple[str, ...] = ()
    participants: tuple[str, ...] = ()

    def __post_init__(self):
        for champ in ("organismes", "secteurs", "participants"):
            object.__setattr__(self, champ, tuple(getattr(self, champ)))


@dataclass(frozen=True)
class Reconversion:
    """A job taken after leaving office."""

    responsable: str
    organisme: str
    jour: date
    avis_le: date | None = None  # day it was cleared


CLASSES = {
    "organismes": Organisme, "responsables": Responsable, "interets": Interet, "declarations": Declaration, "cadeaux": Cadeau,
    "rencontres": Rencontre, "representants": Representant, "actions": Action, "decisions": Decision, "reconversions": Reconversion,
}  # fmt: skip


@dataclass(frozen=True)
class Registre:
    nom: str
    source: str
    organismes: dict[str, Organisme] = field(default_factory=dict)
    responsables: dict[str, Responsable] = field(default_factory=dict)
    decisions: dict[str, Decision] = field(default_factory=dict)
    interets: tuple[Interet, ...] = ()
    declarations: tuple[Declaration, ...] = ()
    cadeaux: tuple[Cadeau, ...] = ()
    rencontres: tuple[Rencontre, ...] = ()
    representants: tuple[Representant, ...] = ()
    actions: tuple[Action, ...] = ()
    reconversions: tuple[Reconversion, ...] = ()

    def __post_init__(self):
        connus = {"organisme": self.organismes, "responsable": self.responsables, "texte": self.decisions}
        for f in fields(self):
            valeur = getattr(self, f.name)
            for x in valeur if isinstance(valeur, tuple) else ():
                for champ, liste in connus.items():
                    if (code := getattr(x, champ, None)) is not None and code not in liste:
                        raise Irregularite(f"{f.name} : {champ} inconnu, {code}")
        for d in self.decisions.values():
            if inconnus := (set(d.organismes) - set(self.organismes)) | (set(d.participants) - set(self.responsables)):
                raise Irregularite(f"{d.code} : inconnus, {', '.join(sorted(inconnus))}")

    def representant(self, organisme: str) -> Representant:
        return next((x for x in self.representants if x.organisme == organisme), Representant(organisme))


def lire_registre(chemin: Path) -> Registre:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    for nom, classe in CLASSES.items():
        lus = [construire(classe, x, f"{chemin.name}, {nom}") for x in fiche.get(nom, [])]
        if nom in ("organismes", "responsables", "decisions"):
            fiche[nom] = {x.code: x for x in lus}
            if len(fiche[nom]) != len(lus):
                raise ValueError(f"{chemin.name}, {nom}: the same code is used twice")
        else:
            fiche[nom] = tuple(lus)
    return construire(Registre, fiche, chemin.name)
