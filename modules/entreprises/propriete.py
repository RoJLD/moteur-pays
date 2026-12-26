"""Trademarks and patents: what they cost, how long they last, and what comes due when."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche
from modules.versements.creance import Creance, ReglesCreance


@dataclass(frozen=True)
class Tarif:
    normal: float
    reduit: float | None = None  # None: the same for everyone

    def pour(self, reduit: bool) -> float:
        return self.reduit if reduit and self.reduit is not None else self.normal


@dataclass(frozen=True)
class TypeTitre:
    nom: str
    duree: Delai  # of the protection, from the day it was filed
    depot: Tarif
    unite: str = ""  # what one may ask several of, such as classes of goods
    unite_en_plus: Tarif | None = None
    examen: Tarif | None = None  # due after filing, for the search and the grant
    annuites: tuple[Tarif, ...] = ()  # what each following year costs, from the second one
    opposition: Delai | None = None  # for others to object, from the publication
    renouvellement: Tarif | None = None  # None when it cannot be renewed
    renouvellement_en_plus: Tarif | None = None

    def __post_init__(self):
        for x in ("duree", "opposition"):
            if isinstance(valeur := getattr(self, x), dict):
                object.__setattr__(self, x, lire_delai(valeur, x))
        for x in ("depot", "unite_en_plus", "examen", "renouvellement", "renouvellement_en_plus"):
            if isinstance(valeur := getattr(self, x), dict):
                object.__setattr__(self, x, construire(Tarif, valeur, x))
        lues = tuple(construire(Tarif, a, "annuites") if isinstance(a, dict) else a for a in self.annuites)
        object.__setattr__(self, "annuites", lues)


@dataclass(frozen=True)
class ReglesPropriete:
    nom: str
    source: str
    types: dict[str, TypeTitre]
    creance: ReglesCreance
    reduction: str = ""  # who pays the lower price, in words

    def __post_init__(self):
        object.__setattr__(
            self, "types", {k: construire(TypeTitre, v, k) if isinstance(v, dict) else v for k, v in self.types.items()}
        )
        if isinstance(self.creance, dict):
            object.__setattr__(self, "creance", construire(ReglesCreance, self.creance, "creance"))


def lire_propriete(chemin: Path) -> ReglesPropriete:
    return construire(ReglesPropriete, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Titre:
    regles: ReglesPropriete
    type: str
    depose_le: date
    unites: int = 1
    reduit: bool = False

    def __post_init__(self):
        if self.type not in self.regles.types:
            raise Irregularite(f"Titre inconnu : {self.type}. Prévus : {', '.join(self.regles.types)}")
        if self.unites < 1 or (self.unites > 1 and not self.regle.unite_en_plus):
            raise Irregularite("Ce titre se dépose seul")

    @property
    def regle(self) -> TypeTitre:
        return self.regles.types[self.type]

    def _avec_unites(self, base: Tarif, en_plus: Tarif | None) -> float:
        return base.pour(self.reduit) + (self.unites - 1) * (en_plus.pour(self.reduit) if en_plus else 0.0)

    def a_payer(self, renouvellements: int = 0) -> list[tuple[date, str, float]]:
        """Everything due from the filing to the end of the protection. The day of the examination fees is not known."""
        r = self.regle
        lignes = [(self.depose_le, "Dépôt", self._avec_unites(r.depot, r.unite_en_plus))]
        if r.examen:
            lignes.append((self.depose_le, "Examen et délivrance", r.examen.pour(self.reduit)))
        for rang, tarif in enumerate(r.annuites, 2):
            jour = Delai(mois=12 * (rang - 1)).fin(self.depose_le)
            lignes.append((jour, f"{rang}e année", tarif.pour(self.reduit)))
        for n in range(1, renouvellements + 1):
            if not r.renouvellement:
                raise Irregularite("Ce titre ne se renouvelle pas")
            montant = self._avec_unites(r.renouvellement, r.renouvellement_en_plus)
            lignes.append((self.protege_jusquau(n - 1), f"Renouvellement {n}", montant))
        return lignes

    def protege_jusquau(self, renouvellements: int = 0) -> date:
        return Delai(mois=self.regle.duree.mois * (renouvellements + 1)).fin(self.depose_le)

    def facturer(self, jour: date, quoi: str) -> Creance:
        """The bill for one line of `a_payer`."""
        montant = next((m for _, nom, m in self.a_payer() if nom == quoi), None)
        if montant is None:
            raise Irregularite(f"Rien à payer sous ce nom : {quoi}")
        return Creance(self.regles.creance, f"{self.regle.nom} : {quoi.lower()}", montant, jour)
