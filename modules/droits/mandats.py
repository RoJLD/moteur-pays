"""Who may do what in a body, and since when.

A role gives rights, and a mandate gives a role to a person for a time. A mandate is never erased, only ended, so that one can
always tell who was entitled on the day of a decision. A person is an opaque identifier: names are kept elsewhere.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

from modules.reglement import Irregularite, construire, lire_fiche
from socle.periode import Periode

ORGANISER = "organiser"
DROITS = {
    "lire": "lire les débats et les votes",
    "proposer": "déposer une proposition",
    "amender": "déposer un amendement",
    "debattre": "publier un argument",
    "voter": "siéger et voter",
    "presider": "convoquer, ouvrir et présider une séance",
    "signer": "signer une décision adoptée",
    "publier": "publier une décision signée",
    ORGANISER: "inviter, donner et retirer des rôles",
}


@dataclass(frozen=True)
class ReglesDroits:
    nom: str
    source: str
    roles: dict[str, dict]  # code to {nom, droits}
    fondateur: tuple[str, ...]  # roles of whoever creates the group

    def __post_init__(self):
        object.__setattr__(self, "fondateur", tuple(self.fondateur))
        for code, r in self.roles.items():
            if set(r) != {"nom", "droits"}:
                raise ValueError(f"role {code}: `nom` and `droits` are needed, and nothing else")
            if inconnus := set(r["droits"]) - set(DROITS):
                raise ValueError(f"role {code}: unknown rights {', '.join(sorted(inconnus))}")
        if inconnus := set(self.fondateur) - set(self.roles):
            raise ValueError(f"unknown roles for the founder: {', '.join(sorted(inconnus))}")
        if not any(self.donne(r, ORGANISER) for r in self.fondateur):
            raise ValueError("the founder must be able to organise, or nobody ever could")

    def donne(self, role: str, droit: str) -> bool:
        return droit in self.roles[role]["droits"]


def lire_droits(chemin: Path) -> ReglesDroits:
    return construire(ReglesDroits, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Mandat:
    code: str
    personne: str
    role: str
    debut: date
    fin: date | None = None  # the first day without it

    def actif(self, jour: date) -> bool:
        # Given and withdrawn on the same day: it never counted.
        return self.fin != self.debut and Periode(self.debut, self.fin).contient(jour)


@dataclass
class Mandats:
    regles: ReglesDroits
    liste: list[Mandat] = field(default_factory=list)

    def peut(self, personne: str, droit: str, jour: date) -> bool:
        if droit not in DROITS:
            raise ValueError(f"unknown right: {droit}")
        return any(m.personne == personne and m.actif(jour) and self.regles.donne(m.role, droit) for m in self.liste)

    def exiger(self, personne: str, droit: str, jour: date) -> None:
        if not self.peut(personne, droit, jour):
            raise Irregularite(f"Votre rôle ne permet pas de {DROITS[droit]}")

    def titulaires(self, droit: str, jour: date) -> list[str]:
        """Who holds a right that day, in the order they first got it."""
        return list(dict.fromkeys(m.personne for m in self.liste if m.actif(jour) and self.regles.donne(m.role, droit)))

    def de(self, personne: str, jour: date | None = None) -> list[Mandat]:
        return [m for m in self.liste if m.personne == personne and (jour is None or m.actif(jour))]

    def donner(self, mandat: Mandat) -> None:
        if mandat.role not in self.regles.roles:
            raise Irregularite(f"Rôle inconnu : {mandat.role}")
        if mandat.fin is not None and mandat.fin <= mandat.debut:
            raise Irregularite("Un mandat finit après avoir commencé")
        if any(m.code == mandat.code for m in self.liste):
            raise ValueError(f"mandate {mandat.code} already exists")
        periode = Periode(mandat.debut, mandat.fin)
        for m in self.de(mandat.personne):
            if m.role == mandat.role and m.fin != m.debut and Periode(m.debut, m.fin).chevauche(periode):
                raise Irregularite("Cette personne a déjà ce rôle sur cette période")
        self.liste.append(mandat)

    def clore(self, codes: Iterable[str], jour: date) -> None:
        """End mandates, all or none. Someone must be left to organise, with no end in sight."""
        codes = set(codes)
        if inconnus := codes - {m.code for m in self.liste}:
            raise Irregularite(f"Mandats introuvables : {', '.join(sorted(inconnus))}")
        suite = [
            replace(m, fin=max(jour, m.debut)) if m.code in codes and (m.fin is None or m.fin > jour) else m for m in self.liste
        ]
        if not any(m.fin is None and m.debut <= jour and self.regles.donne(m.role, ORGANISER) for m in suite):
            raise Irregularite("Le groupe doit garder au moins une personne pour l'organiser, sans date de fin")
        self.liste = suite
