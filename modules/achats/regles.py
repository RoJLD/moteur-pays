"""The rules of whoever buys or grants, as data: which procedure from which amount, what it asks for, how late payment costs.

Thresholds change on given days, so each one has its dates. Shares are exact fractions, amounts whole or exact decimals.
"""

import tomllib
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from modules.reglement import Delai, construire, lire_delai, lire_part


def exact(valeur) -> Decimal:
    """An amount without rounding. A binary number is refused, because 0.1 is not one tenth there."""
    if isinstance(valeur, bool) or not isinstance(valeur, int | str | Decimal):
        raise TypeError(f"write the amount {valeur!r} as a whole number, a decimal or a text")
    return Decimal(valeur)


def ecrire(montant: Decimal, monnaie: str = "€") -> str:
    """An amount as people read it: no decimals when there are none."""
    m = montant.quantize(Decimal(1)) if montant == montant.to_integral_value() else montant
    return f"{m:,}".replace(",", " ").replace(".", ",") + f" {monnaie}"


def pourcent(part: Fraction) -> str:
    return f"{float(100 * part):g} %".replace(".", ",")


def _delais(objet, *champs: str) -> None:
    for champ in champs:
        if isinstance(valeur := getattr(objet, champ), dict):
            object.__setattr__(objet, champ, lire_delai(valeur, champ))


@dataclass(frozen=True)
class Procedure:
    nom: str
    concurrence: bool = True  # several offers are asked for, and compared
    publicite: tuple[str, ...] = ()  # where the notice must appear; "a ou b" for a choice; empty when left to the buyer
    reception: Delai | None = None  # least time left to answer, from the notice
    attente: Delai | None = None  # between telling the losers and signing, unless there was a single offer
    offres: int = 1  # fewer than this many, and the choice must be explained

    def __post_init__(self):
        object.__setattr__(self, "publicite", tuple(self.publicite))
        _delais(self, "reception", "attente")


@dataclass(frozen=True)
class Palier:
    depuis: Decimal  # estimated amount, before tax, from which it applies
    procedure: str
    categories: tuple[str, ...]
    acheteurs: tuple[str, ...] = ()  # empty for all
    debut: date | None = None
    fin: date | None = None  # first day it no longer applies

    def __post_init__(self):
        object.__setattr__(self, "depuis", exact(self.depuis))
        for champ in ("categories", "acheteurs"):
            object.__setattr__(self, champ, tuple(getattr(self, champ)))

    def vaut(self, acheteur: str, categorie: str, jour: date) -> bool:
        a_temps = (self.debut is None or self.debut <= jour) and (self.fin is None or jour < self.fin)
        return a_temps and categorie in self.categories and (not self.acheteurs or acheteur in self.acheteurs)


@dataclass(frozen=True)
class PetitsLots:
    """Lots judged on their own amount rather than on the whole operation."""

    part: Fraction  # what they may add up to, as a share of the operation
    plafonds: dict[str, Decimal]  # each one must be under it, by category

    def __post_init__(self):
        object.__setattr__(self, "part", lire_part(self.part))
        object.__setattr__(self, "plafonds", {c: exact(x) for c, x in self.plafonds.items()})


@dataclass(frozen=True)
class Modification:
    """A ground on which a signed contract may change without a new competition."""

    nom: str
    parts: dict[str, Fraction]  # most it may add or take away, as a share of the first amount, by category
    cumul: bool = True  # past changes on the same ground count
    strict: bool = False  # the share itself is already too much
    sous: str | None = None  # the change must also stay under the threshold of this procedure

    def __post_init__(self):
        object.__setattr__(self, "parts", {c: lire_part(x) for c, x in self.parts.items()})


@dataclass(frozen=True)
class Reference:
    depuis: date
    taux: Fraction

    def __post_init__(self):
        object.__setattr__(self, "taux", lire_part(self.taux))


@dataclass(frozen=True)
class Paiement:
    delai: Delai
    forfait: Decimal = Decimal(0)  # owed for any late payment
    marge: Fraction = Fraction(0)  # added to the rate of reference
    references: tuple[Reference, ...] = ()  # rate in force from a day until the next one
    fin: date | None = None  # first day after the last known rate

    def __post_init__(self):
        _delais(self, "delai")
        object.__setattr__(self, "forfait", exact(self.forfait))
        object.__setattr__(self, "marge", lire_part(self.marge))
        lues = tuple(x if isinstance(x, Reference) else construire(Reference, x, "references") for x in self.references)
        object.__setattr__(self, "references", tuple(sorted(lues, key=lambda x: x.depuis)))

    def taux(self, jour: date) -> Fraction | None:
        """The yearly rate for a delay that starts that day. None when the file does not know it."""
        if self.fin and jour >= self.fin:
            return None
        connues = [x.taux for x in self.references if x.depuis <= jour]
        return connues[-1] + self.marge if connues else None

    def penalite(self, montant: Decimal, echeance: date, paye_le: date) -> Decimal | None:
        """What is owed on top for paying after the last day. The day of payment counts, over a year of 365 days."""
        if paye_le <= echeance:
            return Decimal(0)
        if (taux := self.taux(echeance + timedelta(days=1))) is None:
            return None
        interets = Fraction(montant) * taux * (paye_le - echeance).days / 365
        return (Decimal(interets.numerator) / Decimal(interets.denominator)).quantize(Decimal("0.01")) + self.forfait


@dataclass(frozen=True)
class ReglesAchats:
    nom: str
    source: str
    depuis: date  # first day the file describes
    categories: dict[str, str]
    procedures: dict[str, Procedure]
    paliers: tuple[Palier, ...]
    paiement: Paiement
    acheteurs: dict[str, str] = field(default_factory=dict)
    petits_lots: PetitsLots | None = None
    dispenses: dict[str, str] = field(default_factory=dict)  # reasons to do without competition whatever the amount
    modifications: dict[str, Modification] = field(default_factory=dict)
    publication: Decimal | None = None  # amount from which the contract itself is made public
    avance: Decimal | None = None  # amount above which an advance is owed
    avance_mois: int = 0  # when the work lasts longer than this
    monnaie: str = "€"

    def __post_init__(self):
        for champ, classe in (("procedures", Procedure), ("modifications", Modification)):
            lus = {c: x if isinstance(x, classe) else construire(classe, x, c) for c, x in getattr(self, champ).items()}
            object.__setattr__(self, champ, lus)
        lus = tuple(x if isinstance(x, Palier) else construire(Palier, x, "paliers") for x in self.paliers)
        object.__setattr__(self, "paliers", lus)
        for champ, classe in (("petits_lots", PetitsLots), ("paiement", Paiement)):
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, construire(classe, valeur, champ))
        for champ in ("publication", "avance"):
            if (valeur := getattr(self, champ)) is not None:
                object.__setattr__(self, champ, exact(valeur))
        for p in self.paliers:
            if inconnus := (set(p.categories) - set(self.categories)) | (set(p.acheteurs) - set(self.acheteurs)):
                raise ValueError(f"paliers: unknown {', '.join(sorted(inconnus))}")
            if p.procedure not in self.procedures:
                raise ValueError(f"paliers: unknown procedure {p.procedure}")
        for m in self.modifications.values():
            if m.sous is not None and m.sous not in self.procedures:
                raise ValueError(f"modifications: unknown procedure {m.sous}")

    def seuil(self, code: str, acheteur: str, categorie: str, jour: date) -> Decimal | None:
        """The amount from which a procedure applies."""
        return min((p.depuis for p in self._paliers(acheteur, categorie, jour) if p.procedure == code), default=None)

    def _paliers(self, acheteur: str, categorie: str, jour: date) -> list[Palier]:
        if categorie not in self.categories:
            raise ValueError(f"Catégorie inconnue : {categorie}. Au choix : {', '.join(self.categories)}")
        if self.acheteurs and acheteur not in self.acheteurs:
            raise ValueError(f"Acheteur inconnu : {acheteur}. Au choix : {', '.join(self.acheteurs)}")
        if jour < self.depuis:
            raise ValueError(f"Ces règles sont décrites à partir du {self.depuis:%d/%m/%Y}")
        return [p for p in self.paliers if p.vaut(acheteur, categorie, jour)]

    def procedure(self, acheteur: str, categorie: str, estimation, jour: date) -> str:
        """The procedure an estimated amount calls for on a given day: the highest step it reaches."""
        atteints = [p for p in self._paliers(acheteur, categorie, jour) if p.depuis <= exact(estimation)]
        if not atteints:
            raise ValueError(f"Aucune procédure prévue pour {estimation} en {categorie}")
        return max(atteints, key=lambda p: p.depuis).procedure


def _lire(classe: type, chemin: Path):
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"), parse_float=Decimal)
    for champ in ("nom", "source"):
        if not str(fiche.get(champ, "")).strip():
            raise ValueError(f"{chemin.name}: `{champ}` is needed")
    return construire(classe, fiche, chemin.name)


def lire_regles_achats(chemin: Path) -> ReglesAchats:
    return _lire(ReglesAchats, chemin)


@dataclass(frozen=True)
class ReglesSubventions:
    nom: str
    source: str
    monnaie: str = "€"
    versement: Delai | None = None  # to pay, from the notice of the decision, unless the agreement sets other dates
    convention: Decimal | None = None  # amount above which an agreement must be signed first
    compte_rendu: Delai | None = None  # to say how the money was used, from the end of the year it was for
    comptes_certifies: Decimal | None = None  # yearly total above which the body has its accounts audited
    part_max: Fraction | None = None  # of the project's cost

    def __post_init__(self):
        _delais(self, "versement", "compte_rendu")
        for champ in ("convention", "comptes_certifies"):
            if (valeur := getattr(self, champ)) is not None:
                object.__setattr__(self, champ, exact(valeur))
        if self.part_max is not None:
            object.__setattr__(self, "part_max", lire_part(self.part_max))


def lire_regles_subventions(chemin: Path) -> ReglesSubventions:
    return _lire(ReglesSubventions, chemin)
