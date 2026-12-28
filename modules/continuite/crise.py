"""The log of an attack: what was noticed, what was done and by when, which services work and how.

It is a journal like the others, kept on a machine that was not hit, or first on paper. Times are moments with their time zone:
a limit of 72 hours does not stop at the end of a day.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import ClassVar

from modules.agents.journal import Autorise, Journal
from modules.continuite.regles import GesteDeCrise, ReglesContinuite
from modules.reglement import Irregularite

NORMAL, ARRETE, PAPIER = "normal", "arrêté", "sur papier"


@dataclass
class _Suite:
    instant: datetime
    etat: str


@dataclass
class Suivi:
    faits: dict[str, tuple[datetime, str]] = field(
        default_factory=dict
    )  # act to when, and its reference or why it was not needed
    services: dict[str, list[_Suite]] = field(default_factory=dict)
    lignes: list[tuple[datetime, str, str]] = field(default_factory=list)  # when, who, what


class Crise(Journal):
    GESTES: ClassVar[dict[str, str]] = {"crise": "tenir la main courante d'une crise"}

    def __init__(self, regles: ReglesContinuite, autorise: Autorise | None = None):
        super().__init__(autorise)
        self.regles, self.suivi = regles, Suivi()
        self.constatee: datetime | None = None
        self.finie: datetime | None = None

    def _dater(self, instant: datetime, genre: str, code: str, auteur: str, **contenu) -> None:
        if instant.tzinfo is None:
            raise ValueError("a moment needs its time zone")
        if genre != "debut" and self.constatee is None:
            raise Irregularite("Noter d'abord quand l'attaque a été constatée")
        if self.finie:
            raise Irregularite("Cette crise est close")
        if self.suivi.lignes and instant < self.suivi.lignes[-1][0]:
            raise Irregularite(
                "La main courante se tient dans l'ordre : noter l'heure de l'écriture, et l'heure réelle dans le texte"
            )
        self._noter("crise", genre, code, instant.date(), auteur, instant=instant.isoformat(), qui=auteur, **contenu)

    def _appliquer(self, e: dict, contenu: dict) -> None:
        contenu = dict(contenu)
        instant, qui = datetime.fromisoformat(contenu.pop("instant")), contenu.pop("qui")
        self.suivi.lignes.append((instant, qui, getattr(self, f"_a_{e['genre']}")(e["code"], contenu, instant)))

    def constater(self, instant: datetime, constat: str, auteur: str) -> None:
        """The moment one knows: limits run from there."""
        if self.constatee:
            raise Irregularite("Cette crise est déjà ouverte")
        self._dater(instant, "debut", "crise", auteur, constat=constat)

    def _a_debut(self, code: str, c: dict, instant: datetime) -> str:
        self.constatee = instant
        self.suivi.services = {s.code: [_Suite(instant, ARRETE)] for s in self.regles.services}
        return f"Attaque constatée : {c['constat']}"

    def noter(self, instant: datetime, texte: str, auteur: str) -> None:
        if not texte.strip():
            raise Irregularite("Écrire ce qui s'est passé")
        self._dater(instant, "note", "crise", auteur, texte=texte)

    def _a_note(self, code: str, c: dict, instant: datetime) -> str:
        return c["texte"]

    def _geste(self, code: str) -> GesteDeCrise:
        if (g := next((g for g in self.regles.gestes if g.code == code), None)) is None:
            raise Irregularite(f"Geste inconnu : {code}. Prévus : {', '.join(g.code for g in self.regles.gestes)}")
        return g

    def faire(self, instant: datetime, geste: str, reference: str, auteur: str, sans_objet: bool = False) -> None:
        """Something the plan asks for is done, or with `sans_objet` was not needed. `reference` proves it, or says why."""
        self._geste(geste)
        if geste in self.suivi.faits:
            raise Irregularite("C'est déjà noté")
        if not reference.strip():
            raise Irregularite("Donner la référence, ou dire pourquoi ce n'était pas utile")
        self._dater(instant, "geste", geste, auteur, reference=reference, sans_objet=sans_objet)

    def _a_geste(self, code: str, c: dict, instant: datetime) -> str:
        self.suivi.faits[code] = (instant, c["reference"])
        return f"{'Sans objet' if c['sans_objet'] else 'Fait'} : {self._geste(code).nom} ({c['reference']})"

    def basculer(self, instant: datetime, service: str, etat: str, auteur: str) -> None:
        """A service stops, goes on on paper, or is back to normal."""
        if service not in {s.code for s in self.regles.services} or etat not in (NORMAL, ARRETE, PAPIER):
            raise Irregularite(f"Service ou état inconnu : {service}, {etat}")
        if self.constatee and self.etat(service) == etat:
            raise Irregularite("Ce service est déjà dans cet état")
        self._dater(instant, "service", service, auteur, etat=etat)

    def _a_service(self, code: str, c: dict, instant: datetime) -> str:
        self.suivi.services[code].append(_Suite(instant, c["etat"]))
        return f"{next(s.nom for s in self.regles.services if s.code == code)} : {c['etat']}"

    def etat(self, service: str) -> str:
        return self.suivi.services[service][-1].etat

    def arret(self, service: str, instant: datetime) -> timedelta:
        """How long the service did not run at all, all stops together."""
        suites = self.suivi.services[service]
        fins = [x.instant for x in suites[1:]] + [max(instant, suites[-1].instant)]
        return sum((fin - x.instant for x, fin in zip(suites, fins, strict=True) if x.etat == ARRETE), timedelta())

    def clore(self, instant: datetime, auteur: str) -> None:
        if self.constatee is None:
            raise Irregularite("Aucune crise ouverte")
        if restent := [s.nom for s in self.regles.services if self.etat(s.code) != NORMAL]:
            raise Irregularite(f"Pas encore revenus à la normale : {', '.join(restent)}")
        if restent := [g.nom for g in self.regles.gestes if g.code not in self.suivi.faits]:
            raise Irregularite(f"À faire, ou à écarter en disant pourquoi : {'. '.join(restent)}")
        self._dater(instant, "fin", "crise", auteur)

    def _a_fin(self, code: str, c: dict, instant: datetime) -> str:
        self.finie = instant
        return "Fin de la crise"

    def a_faire(self, instant: datetime) -> list[tuple[datetime | None, str]]:
        """What remains, the most urgent first, with its limit when there is one."""
        if self.constatee is None or self.finie:
            return []
        taches = []
        for g in self.regles.gestes:
            if g.code not in self.suivi.faits:
                taches.append((g.heures and self.constatee + timedelta(hours=g.heures), g.nom))
        for s in self.regles.services:
            if self.etat(s.code) == ARRETE:
                reste = timedelta(hours=s.heures) - self.arret(s.code, instant)
                taches.append((instant + reste, f"Faire repartir sur papier : {s.nom}"))
        return sorted(taches, key=lambda t: (t[0] is None, t[0] or self.constatee))

    def recit(self, instant: datetime) -> str:
        """The log to read, for the complaint, the insurer, the council, and for doing better next time."""
        textes = ["# Main courante", ""]
        textes += [f"- {i:%d/%m/%Y %H:%M}, {qui} : {quoi}" for i, qui, quoi in self.suivi.lignes]
        textes += ["", "| Service | État | Arrêt total | Arrêt supportable |", "|---|---|---|---|"]
        for s in self.regles.services if self.constatee else ():
            heures = self.arret(s.code, instant) / timedelta(hours=1)
            textes.append(f"| {s.nom} | {self.etat(s.code)} | {heures:.0f} h | {s.heures} h |")
        hors = [
            f"- {self._geste(g).nom} : fait après la limite de {h} h"
            for g, (i, _) in self.suivi.faits.items()
            if (h := self._geste(g).heures) and i > self.constatee + timedelta(hours=h)
        ]
        return "\n".join(textes + (["", "Hors délai :", "", *hors] if hors else [])) + "\n"


def periode_a_refaire(boitier: date, constatee: datetime) -> str:
    """What the copy cannot know."""
    if boitier >= constatee.date():
        return "Le boîtier date du jour de l'attaque : vérifier ce qui a été saisi ce jour-là."
    return f"À retrouver et à saisir de nouveau : tout ce qui date du {boitier:%d/%m/%Y} au {constatee:%d/%m/%Y}."
