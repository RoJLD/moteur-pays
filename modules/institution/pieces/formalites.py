"""Votes that wait: each decision becomes a numbered act, and changes nothing until it is published, sent, or whatever is asked.

Without this piece, a decision is carried out as soon as the minutes are recorded. Elections always are.
"""

import copy
import json
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from pathlib import Path
from typing import ClassVar

from modules.deliberation.actes import Acte, Registre, ReglesActes, lire_registre, lire_regles_actes
from modules.deliberation.textes import Texte
from modules.deliberation.votes import ADOPTE
from modules.institution.institution import COMPTES, ELECTION, RESOLUTION, Institution, d_un_bloc
from modules.institution.statuts import REGLES, StatutsInstitution
from modules.reglement import Irregularite


@dataclass(frozen=True)
class ReglesFormalites:
    actes: str  # a file of `regles/actes/`: what is needed before an act counts
    type: str  # which type of act of that file the meeting takes
    signataire: str  # the office that signs


@dataclass(frozen=True, kw_only=True)
class StatutsFormalites(StatutsInstitution):
    GESTES_EN_PLUS: ClassVar[dict[str, str]] = {"publier": "publier et transmettre les décisions"}

    formalites: ReglesFormalites

    def __post_init__(self):
        self._objet("formalites", ReglesFormalites)
        super().__post_init__()

    def _verifier(self) -> None:
        super()._verifier()
        if self.formalites.type not in self.regles_actes.types:
            raise ValueError(f"formalites: `type` is one of {', '.join(self.regles_actes.types)}")
        if self.formalites.signataire not in self.fonctions:
            raise ValueError(f"formalites: `signataire` is one of {', '.join(self.fonctions)}")
        if not any("publier" in f.gestes for f in self.fonctions.values()):
            raise ValueError("formalites: no office may `publier`, so no decision would ever count")

    @cached_property
    def regles_actes(self) -> ReglesActes:
        return lire_regles_actes(REGLES / "actes" / f"{self.formalites.actes}.toml")


@dataclass
class Effet:
    """What an adopted item will change once its act is in force."""

    numero: str
    point: dict
    seance: date
    fait: date | None = None


class Formalites(Institution):
    def __init__(self, statuts: StatutsFormalites, institution: str):
        super().__init__(statuts, institution)
        self.actes = Registre(statuts.regles_actes, institution)
        self.effets: dict[str, Effet] = {}

    # --- From the vote to the act

    def _acte(self, point: dict) -> Texte:
        """The act as anyone can read it. Its last article vouches for the detail that the members had before them."""
        point = json.loads(json.dumps(point, ensure_ascii=False, default=str))
        dits = self._dire(point)
        if not all(x.strip() for x in (point["objet"], *dits)):
            raise Irregularite(f"Point « {point['code']} » : écrire ce qui est décidé")
        return Texte(point["objet"], {"1": tuple(dits), "2": (f"Empreinte du détail : {super()._texte(point)}",)})

    def _texte(self, point: dict) -> str | None:
        return None if super()._texte(point) is None else self._acte(point).empreinte

    def _donner_effet(self, decisions: list[tuple[dict, str]], seance: date, jour: date, auteur: str, code: str) -> list[str]:
        f, numeros = self.statuts.formalites, {}
        adoptes = [p for p, issue in decisions if p["genre"] != ELECTION and issue == ADOPTE]
        signataires = [m.personne for m in self.bureau(seance) if m.role == f.signataire]
        if adoptes and not signataires:
            raise Irregularite(f"Une décision est signée : il faut d'abord pourvoir la fonction « {self._qualite()} »")
        for p in adoptes:
            pv = self.reunions[code].pv
            acte = Acte(
                self.institution, pv["organe"], f.type, p["objet"], seance, signataires[0], self._qualite(), self._acte(p)
            )  # fmt: skip
            numeros[p["code"]] = self.actes.enregistrer(acte, jour, pv, p["code"])
        if numeros:
            self._noter(jour, "actes", auteur, code=code, numeros=numeros)
        faits = [f"{numeros[p['code']]}, {p['objet']} : {self._reste_a_faire(numeros[p['code']])}" for p in adoptes]
        return faits + self._executer([x for x in decisions if x[0]["genre"] == ELECTION], seance, jour, auteur, code)

    def _qualite(self) -> str:
        return self.statuts.fonctions[self.statuts.formalites.signataire].nom

    def _reste_a_faire(self, numero: str) -> str:
        faites = self.actes.formalites(numero)
        return f"{', '.join(x for x in self.actes.regles.formalites if x not in faites)} à faire"

    def _a_actes(self, c: dict, jour: date) -> None:
        r = self.reunions[c["code"]]
        for p in r.points:
            if (numero := c["numeros"].get(p["code"])) and p["genre"] != RESOLUTION:  # its words are all it does
                self.effets[numero] = Effet(numero, p, r.seance)

    # --- From the act to its effect

    @d_un_bloc
    def accomplir(self, jour: date, numero: str, formalite: str, auteur: str) -> date | None:
        """Note that an act was published or sent. Returns the first day it is in force, once nothing is missing."""
        self._exiger(auteur, "publier", jour)
        self.actes.accomplir(numero, formalite, jour)
        self._noter(jour, "formalite", auteur, numero=numero, formalite=formalite)
        return self.actes.en_vigueur_le(numero)

    def _a_formalite(self, c: dict, jour: date) -> None:
        """The register of acts holds it."""

    @d_un_bloc
    def annuler_acte(self, jour: date, numero: str, motif: str, auteur: str) -> None:
        """Note that an act was cancelled. If it was already carried out, people must undo what it did."""
        self._exiger(auteur, "publier", jour)
        self.actes.annuler(numero, jour, motif)
        self._noter(jour, "acte_annule", auteur, numero=numero)

    def _a_acte_annule(self, c: dict, jour: date) -> None:
        if (x := self.effets.get(c["numero"])) and x.fait is None:
            del self.effets[c["numero"]]

    @d_un_bloc
    def executer(self, jour: date, numero: str, auteur: str) -> str:
        """Carry out a decision once it is in force. Returns what was done, in words."""
        self._exiger(auteur, "convoquer", jour)
        if (x := self.effets.get(numero)) is None or x.fait:
            raise Irregularite(f"{numero} : rien à exécuter, ou c'est déjà fait")
        if (depuis := self.actes.en_vigueur_le(numero)) is None:
            raise Irregularite(f"{numero} ne compte pas encore : {self._reste_a_faire(numero)}")
        if depuis > jour:
            raise Irregularite(f"{numero} ne compte qu'à partir du {depuis:%d/%m/%Y}")
        if self._texte(x.point) != self.actes.actes()[numero]["empreinte_texte"]:
            raise Irregularite(f"{numero} : ce qui a été voté a changé depuis, l'annuler et voter de nouveau")
        fait = self._porter(x, depuis, jour, auteur)
        self._noter(jour, "execution", auteur, numero=numero)
        return fait

    def _porter(self, x: Effet, depuis: date, jour: date, auteur: str) -> str:
        point = x.point
        if "depuis" in point:  # it cannot reach back to days when nobody could know it
            point = point | {"depuis": max(date.fromisoformat(point["depuis"]), depuis)}
        return self._decider(point, ADOPTE, x.seance, jour, auteur, x.numero)

    def _a_execution(self, c: dict, jour: date) -> None:
        self.effets[c["numero"]].fait = jour

    # --- What the rest of the institution must know

    def _rattraper(self, jour: date, auteur: str) -> None:
        super()._rattraper(jour, auteur)
        for x in [x for x in self.effets.values() if x.fait is None]:
            essai = copy.deepcopy(self)
            try:
                essai._porter(x, jour, jour, auteur)
            except Irregularite:
                continue
            self.__dict__.update(essai.__dict__)

    def _en_attente(self) -> set[int]:
        return super()._en_attente() | {
            x.point["annee"] for x in self.effets.values() if x.fait is None and x.point["genre"] == COMPTES
        }

    def _taches(self, jour: date) -> list[tuple[date | None, str]]:
        taches, annules = super()._taches(jour), self.actes._annulations()
        for numero, a in self.actes.actes().items():
            if numero in annules:
                continue
            if self.actes.executoire_le(numero) is None:
                taches.append((None, f"{numero}, {a['objet']} : {self._reste_a_faire(numero)}"))
            elif (x := self.effets.get(numero)) and x.fait is None and self.actes.en_vigueur_le(numero) <= jour:
                taches.append((None, f"Exécuter {numero}, {a['objet']}"))
        return taches

    def _partages(self) -> list:
        return [*super()._partages(), self.actes.regles, *self.actes.entrees]

    def _tetes(self) -> dict[str, str]:
        return super()._tetes() | {"actes": self.actes.tete}

    def verifier(self, tete: str | None = None) -> list[str]:
        return super().verifier(tete) + self.actes.verifier(self.vie[-1]["actes"] if self.vie else None)

    def _fichiers(self) -> list[tuple[str, list[dict]]]:
        return [*super()._fichiers(), ("actes.jsonl", self.actes.entrees)]

    def _relire(self, dossier: Path) -> None:
        super()._relire(dossier)
        self.actes = lire_registre(dossier / "actes.jsonl", self.statuts.regles_actes, self.institution)
