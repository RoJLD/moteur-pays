"""A public service paid by those who use it: meter readings, bills, leaks, payments and reminders.

The service is a file of `regles/services/`: which dated rules price it, who receives each part of the bill, and what happens
when nobody pays. The price itself is computed by `modules/regles`, so that every line leads back to the vote that set it.
Units may be cubic metres, bins emptied or anything a reading can count.
"""

from calendar import isleap
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cache
from itertools import pairwise
from pathlib import Path

from modules.dette_publique.scenarios import RACINE
from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche
from modules.regles.calcul import Calcul, lire_situation
from modules.regles.legislation import Legislation, lire_legislation
from socle.grand_livre import Ecriture

ENTITE, QUI = "abonne", "abonné"


@dataclass(frozen=True)
class Part:
    """One line of the bill: the rule that gives it, and who receives it."""

    regle: str
    vers: str
    operation: str


@dataclass(frozen=True)
class Relance:
    nom: str
    delai: Delai  # from the previous step, or from the last day to pay
    apres_aide: bool = False  # waits for the answer to a request for help

    def __post_init__(self):
        if isinstance(self.delai, dict):
            object.__setattr__(self, "delai", lire_delai(self.delai, "delai"))


@dataclass(frozen=True)
class Fuite:
    """Beyond `facteur` times the usual use, what a leak wasted is not due once a repair is proved in time."""

    facteur: float
    annees: int  # over which the usual use is measured
    attestation: Delai

    def __post_init__(self):
        if isinstance(self.attestation, dict):
            object.__setattr__(self, "attestation", lire_delai(self.attestation, "attestation"))


@dataclass(frozen=True)
class Service:
    nom: str
    source: str
    regles: tuple[str, ...]
    quantite: str  # the data that holds what was used
    duree: str  # the data that holds the share of a year billed
    unite: str
    parts: tuple[Part, ...]
    paiement: Delai  # to pay a bill
    relances: tuple[Relance, ...] = ()
    fuite: Fuite | None = None
    aide: Delai | None = None  # how long a request for help holds the reminders back
    coupure_interdite: bool = False  # in a main home
    a_verifier: tuple[str, ...] = ()

    def __post_init__(self):
        for champ in ("regles", "a_verifier"):
            object.__setattr__(self, champ, tuple(getattr(self, champ)))
        for champ, classe in (("parts", Part), ("relances", Relance)):
            object.__setattr__(self, champ, tuple(construire(classe, x, champ) for x in getattr(self, champ)))
        for champ in ("paiement", "aide"):
            if isinstance(v := getattr(self, champ), dict):
                object.__setattr__(self, champ, lire_delai(v, champ))
        if isinstance(self.fuite, dict):
            object.__setattr__(self, "fuite", construire(Fuite, self.fuite, "fuite"))
        if inconnus := {p.regle for p in self.parts} - set(self.loi.regles) | {self.quantite, self.duree} - set(self.loi.donnees):
            raise ValueError(f"unknown to the rules: {', '.join(sorted(inconnus))}")

    @property
    def loi(self) -> Legislation:
        return _loi(self.regles)

    def periodes(self, debut: date, fin: date) -> list[tuple[date, date]]:
        """The time from one day to another, cut wherever a price changes."""
        genres = (self.loi.parametres, self.loi.baremes, self.loi.regles)
        versions = [v.periode for g in genres for t in g.values() for v in t.versions]
        jours = {j for p in versions for j in (p.debut, p.fin) if j and debut < j < fin}
        bornes = [debut, *sorted(jours), fin]
        return list(pairwise(bornes))

    def prix(self, jour: date, quantite: float, annee: float, donnees: dict) -> dict[str, float]:
        """Each part at the prices of one day. `annee` is the share of a year."""
        if doubles := {self.quantite, self.duree} & set(donnees):
            raise Irregularite(f"Lu sur le compteur, à ne pas donner : {', '.join(sorted(doubles))}")
        absents = [p.regle for p in self.parts if self.loi.regles[p.regle].au(jour) is None]
        if absents or any(t.au(jour) is None for t in self.loi.parametres.values()):
            raise Irregularite(f"Aucun tarif connu au {jour:%d/%m/%Y}")
        fiche = {ENTITE: {QUI: donnees | {self.quantite: quantite, self.duree: annee}}}
        calcul = Calcul(self.loi, lire_situation(self.loi, fiche), jour)
        return {p.regle: float(calcul.valeur(p.regle, QUI)) for p in self.parts}

    def montants(self, debut: date, fin: date, quantite: float, donnees: dict) -> dict[str, float]:
        """Each part over a time, to the cent. Use is taken as even over the time, since nobody read the meter in between."""
        totaux: dict[str, float] = {}
        for a, b in self.periodes(debut, fin):
            partie = self.prix(a, quantite * (b - a).days / (fin - debut).days, _annees(a, b), donnees)
            totaux = {r: totaux.get(r, 0.0) + x for r, x in partie.items()}
        return {r: round(x + 1e-9, 2) for r, x in totaux.items()}


@cache
def _loi(regles: tuple[str, ...]) -> Legislation:
    return lire_legislation(*(RACINE / r for r in regles))


def lire_service(chemin: Path) -> Service:
    return construire(Service, lire_fiche(chemin), chemin.name)


def _annees(debut: date, fin: date) -> float:
    """The time between two days, in years of their own length: a full year is 1, leap or not."""
    total = 0.0
    while debut < fin:
        suite = min(fin, date(debut.year + 1, 1, 1))
        total += (suite - debut).days / (366 if isleap(debut.year) else 365)
        debut = suite
    return total


@dataclass(frozen=True)
class Facture:
    numero: int
    jour: date
    debut: date
    fin: date
    quantite: float
    parts: dict[str, float]
    habituelle: float | None = None  # usual use over as long a time; None when nobody knows
    corrige: int | None = None  # number of the bill that this one corrects

    @property
    def total(self) -> float:
        return round(sum(self.parts.values()), 2)


@dataclass
class Abonnement:
    service: Service
    abonne: str  # a code, never a name
    debut: date
    index: float = 0.0
    residence_principale: bool = True
    donnees: dict[str, float] = field(default_factory=dict)  # what the price depends on besides use
    releves: list[tuple[date, float]] = field(default_factory=list)
    factures: list[Facture] = field(default_factory=list)
    paiements: list[tuple[date, float]] = field(default_factory=list)
    aides: list[date] = field(default_factory=list)

    def __post_init__(self):
        self.releves.insert(0, (self.debut, self.index))

    # --- The meter

    def relever(self, jour: date, index: float) -> None:
        dernier, ancien = self.releves[-1]
        if jour <= dernier:
            raise Irregularite(f"Un relevé suit le précédent, du {dernier:%d/%m/%Y}")
        if index < ancien:
            raise Irregularite("Un compteur ne revient pas en arrière : le remplacer, ou corriger le relevé")
        self.releves.append((jour, index))

    def _index(self, jour: date) -> float:
        """The meter on a day, on a straight line between two readings."""
        for (a, ia), (b, ib) in pairwise(self.releves):
            if a <= jour <= b:
                return ia + (ib - ia) * (jour - a).days / (b - a).days
        raise ValueError("outside the readings")

    def habituelle(self, debut: date, fin: date) -> float | None:
        """Usual use over as many days, from the years before. None when the subscription is too young to tell."""
        if self.service.fuite is None:
            return None
        annee = debut.year - self.service.fuite.annees
        avant = date(annee, 2, 28) if (debut.month, debut.day) == (2, 29) else debut.replace(year=annee)
        if avant < self.debut:
            return None
        return (self._index(debut) - self._index(avant)) / (debut - avant).days * (fin - debut).days

    # --- Bills

    def facturer(self, jour: date, habituelle: float | None = None) -> Facture:
        """Bill what was used since the last bill. `habituelle` is a reference for a subscription too young to have one."""
        debut = max((f.fin for f in self.factures), default=self.debut)
        fin, index = self.releves[-1]
        if fin <= debut:
            raise Irregularite("Rien à facturer sans nouveau relevé")
        if jour < fin:
            raise Irregularite("Une facture ne précède pas son relevé")
        quantite = index - self._index(debut)
        propre = self.habituelle(debut, fin)
        parts = self.service.montants(debut, fin, quantite, self.donnees)
        reference = habituelle if propre is None else propre
        f = Facture(len(self.factures) + 1, jour, debut, fin, quantite, parts, reference)
        self.factures.append(f)
        return f

    def _facture(self, numero: int) -> Facture:
        if not 1 <= numero <= len(self.factures):
            raise Irregularite(f"Facture inconnue : {numero}")
        return self.factures[numero - 1]

    def anormale(self, f: Facture) -> bool:
        """True when the bill must warn of a likely leak."""
        r = self.service.fuite
        return bool(r and f.corrige is None and f.habituelle is not None and f.quantite > r.facteur * f.habituelle)

    def attester_reparation(self, jour: date, numero: int) -> Facture:
        """A leak was repaired: the bill's excess is given back. The bill is the notice from which the time runs."""
        f, regle = self._facture(numero), self.service.fuite
        if not self.anormale(f):
            raise Irregularite("Cette facture ne montre pas de consommation anormale")
        if any(x.corrige == numero for x in self.factures):
            raise Irregularite("Cette facture est déjà corrigée")
        if jour > (limite := regle.attestation.fin(f.jour)):
            raise Irregularite(f"L'attestation devait arriver au plus tard le {limite:%d/%m/%Y}")
        due = regle.facteur * f.habituelle
        juste = self.service.montants(f.debut, f.fin, due, self.donnees)
        parts = {r: round(juste[r] - x, 2) for r, x in f.parts.items()}
        avoir = Facture(len(self.factures) + 1, jour, f.debut, f.fin, due - f.quantite, parts, corrige=numero)
        self.factures.append(avoir)
        return avoir

    # --- Payments

    def payer(self, jour: date, montant: float) -> None:
        if montant <= 0:
            raise Irregularite("Un paiement est un montant positif")
        self.paiements.append((jour, montant))

    def restes(self, jour: date) -> dict[int, float]:
        """What is left to pay on each bill, payments going to the oldest one first."""
        dus = {f.numero: f.total for f in self.factures if f.jour <= jour and f.corrige is None}
        for f in self.factures:
            if f.corrige and f.jour <= jour:
                dus[f.corrige] += f.total
        # Money left over from a credit note pays the other bills.
        verse = sum(m for j, m in self.paiements if j <= jour) - sum(min(0.0, x) for x in dus.values())
        for numero, x in dus.items():
            pris = min(max(0.0, x), verse)
            dus[numero], verse = round(max(0.0, x) - pris, 2), verse - pris
        return {n: x for n, x in dus.items() if x > 0}

    def solde(self, jour: date) -> float:
        """What the user owes; negative when the service owes them."""
        factures = sum(f.total for f in self.factures if f.jour <= jour)
        return round(factures - sum(m for j, m in self.paiements if j <= jour), 2)

    def demander_aide(self, jour: date) -> None:
        if self.service.aide is None:
            raise Irregularite("Ce service ne prévoit pas de demande d'aide")
        self.aides.append(jour)

    def relances(self, numero: int, jour: date) -> list[tuple[str, date]]:
        """The steps that an unpaid bill has reached, each with its day. Empty once it is paid."""
        f = self._facture(numero)
        if numero not in self.restes(jour):
            return []
        limite, atteintes = self.service.paiement.fin(f.jour), []
        for r in self.service.relances:
            limite = r.delai.fin(limite)
            if r.apres_aide:
                limite = max([limite, *(self.service.aide.fin(a) for a in self.aides if f.jour <= a <= min(limite, jour))])
            if jour <= limite:
                break
            atteintes.append((r.nom, limite + timedelta(days=1)))
        return atteintes

    def couper(self) -> None:
        if self.service.coupure_interdite and self.residence_principale:
            raise Irregularite("Il est interdit de couper ce service dans une résidence principale, même en cas d'impayé")


def flux(abonnements: list[Abonnement], payeur: str = "S1M") -> list[Ecriture]:
    """What was billed, corrections included, as entries of the ledger, in millions. Nobody can be found in them."""
    totaux: dict[tuple, float] = {}
    for a in abonnements:
        for f in a.factures:
            for p in a.service.parts:
                cle = (f.jour.year, p.vers, p.operation, a.service.loi.regles[p.regle].nom)
                totaux[cle] = totaux.get(cle, 0.0) + f.parts[p.regle]
    return [
        Ecriture(annee, payeur, vers, operation, round(x, 2) / 1e6, detail=nom)
        for (annee, vers, operation, nom), x in sorted(totaux.items())
        if round(x, 2)
    ]
