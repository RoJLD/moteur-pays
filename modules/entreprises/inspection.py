"""An inspection that ends in a warning or a fine: the other side is heard, the amount has a ceiling, a third person decides."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from pathlib import Path

from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche
from modules.versements.creance import Creance, ReglesCreance

AVERTISSEMENT, AMENDE = "avertissement", "amende"


@dataclass(frozen=True)
class ReglesInspection:
    nom: str
    source: str
    manquements: tuple[str, ...]
    plafond: float  # for each worker concerned
    observations: Delai  # to answer before any decision
    prescription: Delai  # from the breach to the last day to sanction it
    creance: ReglesCreance
    apres_amende: Delai | None = None  # a like breach within this time of a fine raises the ceiling
    facteur_amende: Fraction = Fraction(1)
    apres_avertissement: Delai | None = None
    facteur_avertissement: Fraction = Fraction(1)

    def __post_init__(self):
        object.__setattr__(self, "manquements", tuple(self.manquements))
        for x in ("observations", "prescription", "apres_amende", "apres_avertissement"):
            if isinstance(valeur := getattr(self, x), dict):
                object.__setattr__(self, x, lire_delai(valeur, x))
        for x in ("facteur_amende", "facteur_avertissement"):
            object.__setattr__(self, x, Fraction(getattr(self, x)))
            if getattr(self, x) < 1:
                raise ValueError(f"{x} raises a ceiling: 1 or more")
        if isinstance(self.creance, dict):
            object.__setattr__(self, "creance", construire(ReglesCreance, self.creance, "creance"))


def lire_inspection(chemin: Path) -> ReglesInspection:
    return construire(ReglesInspection, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Sanction:
    genre: str
    manquement: str
    notifiee: date
    creance: Creance | None = None


class Controle:
    """One breach found in one business. `anterieures` are the sanctions it already received."""

    def __init__(
        self,
        regles: ReglesInspection,
        entreprise: str,
        manquement: str,
        salaries: int,
        commis_le: date,
        constate_le: date,
        agent: str,
        anterieures: Sequence[Sanction] = (),
    ):
        if manquement not in regles.manquements:
            raise Irregularite(f"Manquement que la règle ne prévoit pas : {manquement}")
        if salaries < 1 or constate_le < commis_le or not agent.strip():
            raise Irregularite("Un constat dit combien de salariés sont concernés, quand, et par qui il est fait")
        self.regles, self.entreprise, self.manquement, self.salaries = regles, entreprise, manquement, salaries
        self.commis_le, self.constate_le, self.agent, self.anterieures = commis_le, constate_le, agent, tuple(anterieures)
        self.envisagee: tuple[date, float] | None = None
        self.observations: list[tuple[date, str]] = []
        self.sanction: Sanction | None = None

    @property
    def plafond(self) -> float:
        """The most a fine can be, raised when the same breach was sanctioned not long before."""
        r, facteur = self.regles, Fraction(1)
        for s in self.anterieures:
            delai, f = (
                (r.apres_amende, r.facteur_amende) if s.genre == AMENDE else (r.apres_avertissement, r.facteur_avertissement)
            )
            if delai and s.manquement == self.manquement and s.notifiee <= self.commis_le <= delai.fin(s.notifiee):
                facteur = max(facteur, f)
        return float(facteur * Fraction(str(r.plafond)) * self.salaries)

    def envisager(self, jour: date, montant: float) -> date:
        """Tell the business what is considered, 0 for a warning. Returns the last day it has to answer."""
        if jour < self.constate_le or self.envisagee:
            raise Irregularite("Une sanction s'envisage une fois, après le constat")
        if not 0 <= montant <= self.plafond:
            raise Irregularite(f"Une amende ne dépasse pas {self.plafond:.2f} dans ce cas")
        self.envisagee = (jour, montant)
        return self.regles.observations.fin(jour)

    def observer(self, jour: date, texte: str) -> None:
        if not self.envisagee or self.sanction or jour < self.envisagee[0]:
            raise Irregularite("Les observations répondent à une sanction envisagée")
        self.observations.append((jour, texte))

    def decider(self, jour: date, montant: float, motif: str, auteur: str) -> Sanction:
        """0 for a warning. The one who found the breach does not decide."""
        if self.sanction or not self.envisagee:
            raise Irregularite("Dire d'abord à l'entreprise ce qui est envisagé")
        if auteur == self.agent or not auteur.strip() or not motif.strip():
            raise Irregularite("Une sanction dit pourquoi, et une autre personne que l'agent du contrôle la décide")
        limite = self.regles.observations.fin(self.envisagee[0])
        if jour <= limite:
            raise Irregularite(f"L'entreprise peut répondre jusqu'au {limite:%d/%m/%Y}")
        if jour > (fin := self.regles.prescription.fin(self.commis_le)):
            raise Irregularite(f"Ce manquement ne peut plus être sanctionné depuis le {fin:%d/%m/%Y}")
        if not 0 <= montant <= self.envisagee[1]:
            raise Irregularite("La sanction ne dépasse pas celle qui a été annoncée")
        creance = Creance(self.regles.creance, self.regles.nom, montant, jour) if montant else None
        self.sanction = Sanction(AMENDE if montant else AVERTISSEMENT, self.manquement, jour, creance)
        return self.sanction
