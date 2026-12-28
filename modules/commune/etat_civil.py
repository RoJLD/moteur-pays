"""Births, unions and deaths: acts drawn up in order, never rewritten, completed by notes in the margin.

What each register holds, how long one has to declare, and who may get a copy is data, in `regles/etat_civil/`. An act here is a
working copy: whether a screen can replace the signed register is for the law of the country to say.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import ClassVar

from modules.agents.journal import Autorise, Journal
from modules.registres.champs import DATE, Champ, erreurs, lire_champs
from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Delai, Irregularite, construire, lire_delai, lire_fiche

REGLES = Path(__file__).parent.parent.parent / "regles" / "etat_civil"


@dataclass(frozen=True)
class RegistreCivil:
    nom: str
    lettre: str  # starts the number of its acts
    champs: tuple[Champ, ...]
    evenement: str  # the field that holds the day it happened
    extrait: tuple[str, ...]  # fields that anyone may be told
    delai: Delai | None = None  # to declare it; after, a judgment is needed
    ouvert: bool = False  # anyone may get a full copy
    communicable: int = 75  # years after which anyone may

    def __post_init__(self):
        object.__setattr__(self, "champs", lire_champs(self.champs, self.nom))
        object.__setattr__(self, "extrait", tuple(self.extrait))
        if isinstance(self.delai, dict):
            object.__setattr__(self, "delai", lire_delai(self.delai, "delai"))
        codes = {c.code: c for c in self.champs}
        if self.evenement not in codes or codes[self.evenement].type != DATE:
            raise ValueError("`evenement` names a field that holds a day")
        if inconnus := set(self.extrait) - set(codes):
            raise ValueError(f"extrait: unknown fields {', '.join(sorted(inconnus))}")


@dataclass(frozen=True)
class ReglesEtatCivil:
    nom: str
    source: str
    registres: dict[str, RegistreCivil]
    proches: dict[str, str]  # who may get a full copy at any time: code to words

    def __post_init__(self):
        lus = {k: construire(RegistreCivil, v, f"registres.{k}") for k, v in self.registres.items()}
        object.__setattr__(self, "registres", lus)
        if not lus or len({r.lettre for r in lus.values()}) != len(lus):
            raise ValueError("each register needs its own letter")


def lire_regles_etat_civil(chemin: Path | str) -> ReglesEtatCivil:
    chemin = Path(chemin) if str(chemin).endswith(".toml") else REGLES / f"{chemin}.toml"
    return construire(ReglesEtatCivil, lire_fiche(chemin), chemin.name)


@dataclass
class ActeCivil:
    numero: str
    registre: str
    dresse_le: date
    valeurs: dict
    jugement: str | None
    mentions: list[tuple[date, str, str]] = field(default_factory=list)  # day, words, what it rests on


class EtatCivil(Journal):
    GESTES: ClassVar[dict[str, str]] = {"etat_civil": "tenir l'état civil", "delivrer": "délivrer des copies d'actes"}

    def __init__(self, regles: ReglesEtatCivil, autorise: Autorise | None = None, calendrier: Calendrier = CALENDRIER_ORDINAIRE):
        super().__init__(autorise)
        self.regles, self.calendrier = regles, calendrier
        self.actes: dict[str, ActeCivil] = {}
        self.clos: set[int] = set()
        self.delivrances: dict[str, int] = {}  # number of the act to how many copies left

    def _acte(self, numero: str) -> ActeCivil:
        if numero not in self.actes:
            raise Irregularite(f"Acte introuvable : {numero}")
        return self.actes[numero]

    def prochain(self, registre: str, annee: int) -> str:
        """The number that the next act of this register takes."""
        rang = 1 + sum(a.registre == registre and a.dresse_le.year == annee for a in self.actes.values())
        return f"{self.regles.registres[registre].lettre}-{annee}-{rang:04}"

    def dresser(
        self, jour: date, registre: str, valeurs: Mapping[str, object], officier: str, jugement: str | None = None
    ) -> str:
        """Draw up an act and return its number. Too late, it takes a judgment, whose reference is given."""
        if (r := self.regles.registres.get(registre)) is None:
            raise Irregularite(f"Registre inconnu : {registre}. Choix : {', '.join(self.regles.registres)}")
        if jour.year in self.clos:
            raise Irregularite(f"Les registres de {jour.year} sont clos")
        if fautes := erreurs(r.champs, dict(valeurs)):
            raise Irregularite(". ".join(fautes))
        evenement = valeurs[r.evenement]
        if evenement > jour:
            raise Irregularite("Un acte ne se dresse pas avant l'événement")
        if r.delai and jugement is None and jour > (limite := r.delai.fin(evenement, self.calendrier)):
            raise Irregularite(f"Déclaration trop tardive : elle était possible jusqu'au {limite:%d/%m/%Y}. Il faut un jugement")
        numero = self.prochain(registre, jour.year)
        codees = {k: v.isoformat() if isinstance(v, date) else v for k, v in valeurs.items() if v not in (None, "")}
        self._noter("etat_civil", "acte", numero, jour, officier, registre=registre, valeurs=codees, jugement=jugement)
        return numero

    def _a_acte(self, code: str, c: dict, jour: date) -> None:
        dates = {x.code for x in self.regles.registres[c["registre"]].champs if x.type == DATE}
        valeurs = {k: date.fromisoformat(v) if k in dates else v for k, v in c["valeurs"].items()}
        self.actes[code] = ActeCivil(code, c["registre"], jour, valeurs, c["jugement"])

    def mentionner(self, jour: date, numero: str, texte: str, reference: str, officier: str) -> None:
        """Write in the margin: a union, a death, a correction. The act itself stays as it was drawn up."""
        self._acte(numero)
        if not texte.strip() or not reference.strip():
            raise Irregularite("Une mention dit ce qui change et sur quelle pièce elle repose")
        self._noter("etat_civil", "mention", numero, jour, officier, texte=texte, reference=reference)

    def _a_mention(self, code: str, c: dict, jour: date) -> None:
        self.actes[code].mentions.append((jour, c["texte"], c["reference"]))

    def delivrer(self, jour: date, numero: str, qualite: str | None, agent: str, extrait: bool = False) -> str:
        """A copy, or an extract, as text. `qualite` is who asks, among those close to the person; None for anyone else.

        The register keeps that a copy left, not to whom.
        """
        a = self._acte(numero)
        r = self.regles.registres[a.registre]
        if qualite is not None and qualite not in self.regles.proches:
            raise Irregularite(f"Qualité inconnue : {qualite}. Prévues : {', '.join(self.regles.proches)}")
        libre = r.ouvert or jour.year - a.dresse_le.year > r.communicable
        if not (extrait or qualite or libre):
            raise Irregularite(
                f"Copie réservée aux proches jusqu'en {a.dresse_le.year + r.communicable} : proposer un extrait sans filiation"
            )
        self._noter("delivrer", "delivrance", numero, jour, agent, extrait=extrait)
        noms = {c.code: c.nom for c in r.champs}
        lus = {k: v for k, v in a.valeurs.items() if not extrait or k in r.extrait}
        texte = [f"# {r.nom}, acte {numero}", "", f"{'Extrait' if extrait else 'Copie intégrale'}, le {jour:%d/%m/%Y}", ""]
        texte += [f"- {noms[k]} : {v.strftime('%d/%m/%Y') if isinstance(v, date) else v}" for k, v in lus.items()]
        texte += [f"- Dressé le {a.dresse_le:%d/%m/%Y}"] + ([f"- Jugement : {a.jugement}"] if a.jugement and not extrait else [])
        # A note may tell of a parent or an adoption: an extract leaves them all to a person's judgment.
        if extrait and a.mentions:
            texte.append("- Des mentions existent : l'officier décide de celles à reproduire")
        elif not extrait:
            texte += [f"- Mention du {j:%d/%m/%Y} : {t}" for j, t, _ in a.mentions]
        return "\n".join(texte) + "\n"

    def _a_delivrance(self, code: str, c: dict, jour: date) -> None:
        self.delivrances[code] = self.delivrances.get(code, 0) + 1

    def clore(self, jour: date, annee: int, officier: str) -> dict[str, int]:
        """End the registers of a year: no act can slip in afterwards. Returns how many each one holds."""
        if annee in self.clos or jour <= date(annee, 12, 30):
            raise Irregularite("Les registres se closent une fois, à la fin de l'année")
        comptes = {
            k: sum(a.registre == k and a.dresse_le.year == annee for a in self.actes.values()) for k in self.regles.registres
        }
        self._noter("etat_civil", "cloture", f"annee-{annee}", jour, officier, comptes=comptes)
        return comptes

    def _a_cloture(self, code: str, c: dict, jour: date) -> None:
        self.clos.add(int(code.removeprefix("annee-")))

    def a_faire(self, jour: date) -> list[tuple[date, str]]:
        ouvertes = {a.dresse_le.year for a in self.actes.values()} - self.clos
        return [(date(a, 12, 31), f"Clore les registres de {a}") for a in sorted(ouvertes) if a < jour.year]
