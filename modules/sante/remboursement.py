"""What the public insurance gives back for care, and what stays with the patient: rate, sums kept back, their limits."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from pathlib import Path

from modules.reglement import Irregularite, construire, lire_fiche, lire_part
from modules.versements.flux import MENAGES, Mouvement


@dataclass(frozen=True)
class Retenue:
    """A small sum kept back on each act or box, up to a limit by day and by calendar year."""

    nom: str
    montant: float
    par_an: tuple[Mapping, ...]  # `debut`, `montant`: the limit in force from a day
    par_jour: float | None = None  # with the same professional
    groupe: str = ""  # those of one group share the yearly limit

    def __post_init__(self):
        object.__setattr__(self, "par_an", tuple(sorted(self.par_an, key=lambda x: x["debut"])))
        if self.montant <= 0 or not self.par_an:
            raise ValueError(f"{self.nom}: `montant` is above 0 and `par_an` gives a limit")

    def plafond(self, jour: date) -> float:
        connus = [x["montant"] for x in self.par_an if x["debut"] <= jour]
        if not connus:
            raise Irregularite(f"{self.nom} : aucun plafond connu au {jour:%d/%m/%Y}")
        return connus[-1]


@dataclass(frozen=True)
class Acte:
    nom: str
    taux: Fraction
    hors_parcours: Fraction | None = None  # rate without going through one's own doctor
    retenue: str | None = None
    toujours: bool = False  # this rate holds even for those covered in full

    def __post_init__(self):
        object.__setattr__(self, "taux", lire_part(self.taux))
        if self.hors_parcours is not None:
            object.__setattr__(self, "hors_parcours", lire_part(self.hors_parcours))


@dataclass(frozen=True)
class ReglesRemboursement:
    nom: str
    source: str
    majorite: int
    payeur: str
    operation: str
    retenues: Mapping[str, Retenue]
    actes: Mapping[str, Acte]
    non_couvert: tuple[str, ...] = ()

    def __post_init__(self):
        for x, classe in (("retenues", Retenue), ("actes", Acte)):
            lus = {k: construire(classe, v, f"{x}.{k}") if isinstance(v, dict) else v for k, v in getattr(self, x).items()}
            object.__setattr__(self, x, lus)
        object.__setattr__(self, "non_couvert", tuple(self.non_couvert))
        if inconnues := {a.retenue for a in self.actes.values() if a.retenue} - set(self.retenues):
            raise ValueError(f"unknown `retenue`: {', '.join(sorted(inconnues))}")


def lire_remboursement(chemin: Path) -> ReglesRemboursement:
    return construire(ReglesRemboursement, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Assure:
    """No name and no illness: only what changes the sum."""

    naissance: date
    integral: bool = False  # covered in full for this care, such as a long illness
    dispense: bool = False  # nothing kept back: low income, end of a pregnancy


@dataclass(frozen=True)
class Soin:
    jour: date
    acte: str
    base: float  # the official price, for all the boxes together
    paye: float
    professionnel: str
    parcours: bool = True
    nombre: int = 1  # boxes, or acts


@dataclass(frozen=True)
class Remboursement:
    soin: Soin
    taux: Fraction
    verse: float
    retenue: float
    reste: float  # for the patient, or whoever insures the rest


@dataclass
class Compte:
    """One person's care. Limits by year and by day are counted here, so care is entered in the order of the days."""

    regles: ReglesRemboursement
    assure: Assure
    lignes: list[Remboursement] = field(default_factory=list)

    def _retenu(self, code: str, soin: Soin) -> float:
        r = self.regles.retenues[code]
        groupe, annee, jour = r.groupe or code, 0.0, 0.0
        for x in self.lignes:
            autre = self.regles.actes[x.soin.acte].retenue
            if autre and x.soin.jour.year == soin.jour.year and (self.regles.retenues[autre].groupe or autre) == groupe:
                annee += x.retenue
                if autre == code and (x.soin.jour, x.soin.professionnel) == (soin.jour, soin.professionnel):
                    jour += x.retenue
        voulu = min(r.montant * soin.nombre, r.plafond(soin.jour) - annee)
        return max(0.0, voulu if r.par_jour is None else min(voulu, r.par_jour - jour))

    def rembourser(self, soin: Soin) -> Remboursement:
        if soin.acte not in self.regles.actes:
            raise Irregularite(f"Soin inconnu : {soin.acte}. Prévus : {', '.join(self.regles.actes)}")
        if min(soin.base, soin.paye) < 0 or soin.nombre < 1 or soin.jour < self.assure.naissance:
            raise Irregularite("Un soin a un prix, un nombre et un jour possibles")
        if self.lignes and soin.jour < self.lignes[-1].soin.jour:
            raise Irregularite("Les soins se saisissent dans l'ordre des jours")
        acte, a, j = self.regles.actes[soin.acte], self.assure, soin.jour
        age = j.year - a.naissance.year - ((j.month, j.day) < (a.naissance.month, a.naissance.day))
        taux = Fraction(1) if a.integral and not acte.toujours else acte.taux
        if not soin.parcours and acte.hors_parcours is not None and age >= self.regles.majorite:
            taux -= acte.taux - acte.hors_parcours  # what the detour costs is the same for everyone
        brut = round(min(soin.base, soin.paye) * float(taux), 2)
        exempt = acte.retenue is None or a.dispense or age < self.regles.majorite
        retenue = 0.0 if exempt else round(min(brut, self._retenu(acte.retenue, soin)), 2)
        verse = round(brut - retenue, 2)
        self.lignes.append(Remboursement(soin, taux, verse, retenue, round(soin.paye - verse, 2)))
        return self.lignes[-1]

    def mouvements(self) -> list[Mouvement]:
        """Paid the day of the care here. Totals name the kind of care, never the person."""
        r = self.regles
        return [
            Mouvement(x.soin.jour, r.payeur, MENAGES, r.operation, x.verse, r.actes[x.soin.acte].nom)
            for x in self.lignes
            if x.verse
        ]
