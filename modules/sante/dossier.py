"""A shared health record that belongs to the patient, who decides who reads it and sees every reading.

A document is shown when the profession may read its kind, the professional treats the patient or was allowed to read it that
day, and the patient did not hide it. A reading in an emergency needs a reason and is always looked into. The access log is the
one of `modules/echanges`, and holds the kinds of documents read, never what they say. Knowing who is asking is left to whoever
calls this. The documents themselves live elsewhere: only their place is kept here.
"""

import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from modules.echanges.echanges import LECTURE, REFUS, JournalAcces
from modules.echanges.regles import ReglesEchanges
from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche


@dataclass(frozen=True)
class ReglesDossier:
    nom: str
    source: str
    conservation: Delai  # of each line of the access log
    types: Mapping[str, str]
    professions: Mapping[str, tuple[str, ...]]  # profession to the kinds of documents it may read
    alerte_par_jour: int | None = None

    def __post_init__(self):
        if isinstance(self.conservation, dict):
            object.__setattr__(self, "conservation", lire_delai(self.conservation, "conservation"))
        object.__setattr__(self, "professions", {k: tuple(v) for k, v in self.professions.items()})
        if inconnus := {t for v in self.professions.values() for t in v} - set(self.types):
            raise ValueError(f"professions: unknown kind {', '.join(sorted(inconnus))}")


def lire_dossier(chemin: Path) -> ReglesDossier:
    return construire(ReglesDossier, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Professionnel:
    code: str
    profession: str


@dataclass(frozen=True)
class Document:
    code: str
    type: str
    jour: date
    auteur: str
    adresse: str  # where the document itself is kept


@dataclass
class DossierSante:
    regles: ReglesDossier
    patient: str  # an opaque code
    documents: dict[str, Document] = field(default_factory=dict)
    equipe: dict[str, date] = field(default_factory=dict)  # who treats the patient, until when
    masques: set[str] = field(default_factory=set)
    caches_aux_parents: set[str] = field(default_factory=set)  # a minor asked for it
    bloques: set[str] = field(default_factory=set)
    urgence_permise: bool = True
    journal: JournalAcces | None = None

    def __post_init__(self):
        if self.journal is None:
            r = self.regles
            self.journal = JournalAcces(ReglesEchanges(r.nom, r.source, r.conservation, {}, r.alerte_par_jour))

    @property
    def _secret(self) -> str:
        return f"{self.patient}/secret"

    # --- What the patient decides

    def entourer(self, professionnel: str, jusquau: date) -> None:
        """This professional treats me until that day: no need to ask each time."""
        if professionnel in self.bloques:
            raise Irregularite("Ce professionnel est bloqué : le débloquer d'abord")
        self.equipe[professionnel] = jusquau

    def bloquer(self, professionnel: str) -> None:
        self.bloques.add(professionnel)
        self.equipe.pop(professionnel, None)

    def masquer(self, code: str) -> None:
        self._connu(code)
        self.masques.add(code)

    def demasquer(self, code: str) -> None:
        self.masques.discard(code)

    # --- What professionals do

    def deposer(self, type_: str, jour: date, auteur: Professionnel, adresse: str, cache_aux_parents: bool = False) -> Document:
        """`cache_aux_parents`: a minor does not want their parents to know of this care."""
        if type_ not in self.regles.types:
            raise Irregularite(f"Type de document inconnu : {type_}. Prévus : {', '.join(self.regles.types)}")
        d = Document(f"document-{secrets.token_hex(6)}", type_, jour, auteur.code, adresse)
        self.documents[d.code] = d
        if cache_aux_parents:
            self.caches_aux_parents.add(d.code)
        return d

    def consulter(self, jour: date, qui: Professionnel, accord: bool = False, urgence: str = "") -> list[Document]:
        """`accord`: the patient, who is there, agrees to this reading. `urgence`: why nobody could ask them.

        The professional is not told that documents are hidden. They always see those they wrote.
        """
        code, urgence = f"lecture-{secrets.token_hex(6)}", urgence.strip()
        try:
            pourquoi = self._raison(jour, qui, accord, urgence)
        except Irregularite as e:
            self._tracer(jour, REFUS, code, qui, self.patient, champs=[], pourquoi=str(e))
            raise
        permis = self.regles.professions[qui.profession]
        vus = [
            d
            for d in self.documents.values()
            if d.auteur == qui.code or (d.type in permis and d.code not in self.masques and qui.code not in self.bloques)
        ]
        # What a minor hides from their parents is logged apart: parents see the reading without it.
        for sujet, lot in (
            (self.patient, [d for d in vus if d.code not in self.caches_aux_parents]),
            (self._secret, [d for d in vus if d.code in self.caches_aux_parents]),
        ):
            if lot or sujet == self.patient:
                champs = sorted({self.regles.types[d.type] for d in lot})
                suffixe = "" if sujet == self.patient else "-secret"
                self._tracer(jour, LECTURE, code + suffixe, qui, sujet, champs=champs, pourquoi=pourquoi, urgence=bool(urgence))
        return vus

    def _raison(self, jour: date, qui: Professionnel, accord: bool, urgence: str) -> str:
        if qui.profession not in self.regles.professions:
            raise Irregularite("Cette profession ne lit pas les dossiers de santé")
        if qui.code in self.bloques:
            if any(d.auteur == qui.code for d in self.documents.values()):
                return "Bloqué par vous : n'a vu que ses propres documents"
            raise Irregularite("Le patient a bloqué l'accès de ce professionnel")
        if self.equipe.get(qui.code, date.min) >= jour:
            return "Vous soigne"
        if accord:
            return "Avec votre accord ce jour-là"
        if urgence:
            if not self.urgence_permise:
                raise Irregularite("Le patient a refusé les lectures en urgence")
            return f"En urgence : {urgence}"
        raise Irregularite("Il faut l'accord du patient")

    def _tracer(self, jour: date, genre: str, code: str, qui: Professionnel, sujet: str, **suite) -> None:
        self.journal._noter(jour, genre, code, qui.code, personne=sujet, type="", par=qui.code, chez="dossier", **suite)

    def _connu(self, code: str) -> None:
        if code not in self.documents:
            raise Irregularite(f"Document inconnu : {code}")

    # --- What the patient sees

    def documents_visibles(self, parent: bool = False) -> list[Document]:
        return [d for d in self.documents.values() if not (parent and d.code in self.caches_aux_parents)]

    def lectures(self, jour: date, parent: bool = False) -> list[dict]:
        """Who read what and why. For a parent, nothing shows that something was left out."""
        vues = self.journal.lectures_de(self.patient, jour)
        return vues if parent else sorted(vues + self.journal.lectures_de(self._secret, jour), key=lambda x: x["jour"])
