"""Letters that arrive and leave: who deals with them, and by when. The scan itself goes to `modules/documents`."""

from dataclasses import dataclass, replace
from datetime import date
from typing import ClassVar

from modules.agents.journal import Autorise, Journal
from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Delai, Irregularite


@dataclass(frozen=True)
class Lettre:
    numero: str
    arrivee: date
    correspondant: str  # a code of the register, or a public body
    objet: str
    service: str
    echeance: date | None
    reponse: date | None = None  # day it was answered or closed


class Courrier(Journal):
    GESTES: ClassVar[dict[str, str]] = {"courrier": "tenir le registre du courrier"}

    def __init__(
        self, delai: Delai, conservation: Delai, autorise: Autorise | None = None, calendrier: Calendrier = CALENDRIER_ORDINAIRE
    ):
        super().__init__(autorise)
        self.delai, self.conservation, self.calendrier = delai, conservation, calendrier
        self.lettres: dict[str, Lettre] = {}

    def recevoir(
        self, jour: date, correspondant: str, objet: str, service: str, auteur: str, delai: Delai | None = None,
        sans_reponse: bool = False,
    ) -> str:  # fmt: skip
        """Register a letter the day it arrives: time to answer starts from there."""
        if not all(x.strip() for x in (correspondant, objet, service)):
            raise Irregularite("Un courrier a un expéditeur, un objet et un service chargé d'y répondre")
        rang = 1 + sum(e["genre"] == "arrivee" and e["code"].startswith(f"A-{jour.year}-") for e in self.journal)
        numero = f"A-{jour.year}-{rang:04}"
        echeance = None if sans_reponse else (delai or self.delai).fin(jour, self.calendrier).isoformat()
        self._noter(
            "courrier",
            "arrivee",
            numero,
            jour,
            auteur,
            correspondant=correspondant,
            objet=objet,
            service=service,
            echeance=echeance,
        )
        return numero

    def _a_arrivee(self, code: str, c: dict, jour: date) -> None:
        echeance = c["echeance"] and date.fromisoformat(c["echeance"])
        self.lettres[code] = Lettre(code, jour, c["correspondant"], c["objet"], c["service"], echeance)

    def _ouverte(self, numero: str) -> Lettre:
        if (x := self.lettres.get(numero)) is None or x.reponse:
            raise Irregularite(f"Courrier introuvable, ou déjà traité : {numero}")
        return x

    def confier(self, jour: date, numero: str, service: str, auteur: str) -> None:
        self._ouverte(numero)
        if not service.strip():
            raise Irregularite("Indiquer le service")
        self._noter("courrier", "transfert", numero, jour, auteur, service=service)

    def _a_transfert(self, code: str, c: dict, jour: date) -> None:
        self.lettres[code] = replace(self.lettres[code], service=c["service"])

    def repondre(self, jour: date, numero: str, reference: str, auteur: str) -> None:
        """`reference` names the answer sent, or says why none was needed."""
        self._ouverte(numero)
        if not reference.strip():
            raise Irregularite("Indiquer la réponse envoyée, ou pourquoi il n'y en a pas")
        self._noter("courrier", "reponse", numero, jour, auteur, reference=reference)

    def _a_reponse(self, code: str, c: dict, jour: date) -> None:
        self.lettres[code] = replace(self.lettres[code], reponse=jour)

    def a_faire(self, jour: date, service: str | None = None) -> list[tuple[date, str]]:
        ouvertes = (x for x in self.lettres.values() if x.reponse is None and x.echeance and service in (None, x.service))
        return sorted((x.echeance, f"Répondre au courrier {x.numero} ({x.service})") for x in ouvertes)

    def a_effacer(self, jour: date) -> list[str]:
        return [x.numero for x in self.lettres.values() if x.reponse and self.conservation.fin(x.reponse) < jour]

    def effacer(self, jour: date, numero: str, auteur: str) -> None:
        if numero not in self.a_effacer(jour):
            raise Irregularite("Ce courrier est introuvable, en cours, ou encore à conserver")
        self._oublier("courrier", numero, jour, auteur)

    def _a_effacement(self, code: str, c: dict, jour: date) -> None:
        self.lettres.pop(code, None)
