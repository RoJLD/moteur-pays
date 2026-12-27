"""A grant, from the request that was accepted to the account of how it was used, and what must be given back.

The request, its documents, its steps and the decision are a `Dossier` of `modules/demarches`. This starts at the decision.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from fractions import Fraction

from modules.achats.depense import Depense
from modules.achats.regles import ReglesSubventions, ecrire, exact, pourcent
from modules.comptabilite.livre import Comptes
from modules.demarches.dossier import ACCORDE, Dossier
from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Irregularite


@dataclass(frozen=True)
class Convention:
    """What both sides agreed. `versements` holds the dates and amounts, `proportionnelle` cuts the grant if the project costs less."""

    jour: date
    objet: str
    versements: Mapping[date, Decimal]
    proportionnelle: bool = False


@dataclass
class Subvention:
    regles: ReglesSubventions
    dossier: Dossier
    objet: str
    fin_exercice: date  # last day of the year the money is for
    cout: Decimal | None = None  # planned cost of the project; None when it supports the body as a whole
    calendrier: Calendrier = CALENDRIER_ORDINAIRE
    convention: Convention | None = None
    depense: Depense | None = None
    evenements: list[dict] = field(default_factory=list)

    def __post_init__(self):
        decision = next((e for e in self.dossier.evenements if e["genre"] == "décision"), None)
        if decision is None or self.dossier.etat(decision["jour"]).statut != ACCORDE:
            raise Irregularite("Cette demande n'a pas été accordée")
        if not decision.get("montant"):
            raise Irregularite("Une subvention accordée porte un montant")
        self.notifie_le = decision["jour"]
        self.montant = exact(decision["montant"])
        self.cout = None if self.cout is None else exact(self.cout)
        if self.cout is not None and self.cout <= 0:
            raise Irregularite("Le coût d'un projet est positif")
        part = self.regles.part_max
        if self.cout is not None and part is not None and Fraction(self.montant) > part * Fraction(self.cout):
            raise Irregularite(f"La subvention ne peut pas dépasser {pourcent(part)} du coût du projet")

    @property
    def beneficiaire(self) -> str:
        return self.dossier.demandeur

    def _dit(self, montant: Decimal) -> str:
        return ecrire(montant, self.regles.monnaie)

    def _noter(self, jour: date, genre: str, inscrit_le: date | None = None, **contenu) -> None:
        tard = {"inscrit_le": inscrit_le} if inscrit_le else {}
        self.evenements.append({"jour": jour, "genre": genre} | tard | contenu)

    def _apres(self, jour: date, inscrit_le: date | None = None) -> None:
        """Called before anything changes, so that a refused step leaves no trace. What counts is the day it is written down."""
        dernier = self.evenements[-1] if self.evenements else {"jour": self.notifie_le}
        if (inscrit_le or jour) < (dernier.get("inscrit_le") or dernier["jour"]):
            raise Irregularite("Un événement ne peut pas être daté avant le précédent")

    def _dernier(self, genre: str) -> dict | None:
        return next((e for e in reversed(self.evenements) if e["genre"] == genre), None)

    # --- Paying

    @property
    def convention_requise(self) -> bool:
        return self.regles.convention is not None and self.montant > self.regles.convention

    def convenir(self, jour: date, objet: str, versements: Mapping[date, object], proportionnelle: bool = False) -> None:
        self._apres(jour)
        if self.convention or self.depense:
            raise Irregularite("Une convention se signe une fois, avant le premier versement")
        lus = {j: exact(m) for j, m in sorted(versements.items())}
        if sum(lus.values()) != self.montant or min(lus.values(), default=Decimal(0)) <= 0:
            raise Irregularite(f"Les versements prévus doivent faire {self._dit(self.montant)}")
        if min(lus) < jour:
            raise Irregularite("Un versement ne peut pas précéder la convention")
        if proportionnelle and self.cout is None:
            raise Irregularite("Sans projet chiffré, la subvention ne peut pas suivre son coût")
        self.convention = Convention(jour, objet, lus, proportionnelle)
        self._noter(jour, "convention")

    def echeancier(self) -> dict[date, Decimal]:
        """When each part is due: as agreed, or in one go within the time of the rules."""
        if self.convention:
            return dict(self.convention.versements)
        return {self.regles.versement.fin(self.notifie_le, self.calendrier): self.montant} if self.regles.versement else {}

    def engager(self, jour: date, auteur: str, comptes: Comptes, compte: str) -> None:
        self._apres(jour)
        if self.depense:
            raise Irregularite("La subvention est déjà engagée")
        if self.convention_requise and self.convention is None:
            raise Irregularite(
                f"Au-delà de {self._dit(self.regles.convention)}, une convention doit être signée avant tout versement"
            )
        depense = Depense(comptes, compte, self.beneficiaire, self.objet)
        depense.engager(jour, self.montant, auteur)
        self.depense = depense
        self._noter(jour, "engagement")

    def ordonner(self, jour: date, montant, auteur: str, inscrit_le: date | None = None) -> str:
        """Order a payment. No more than what is due by then. Returns the number to pay."""
        self._apres(jour, inscrit_le)
        if self.depense is None:
            raise Irregularite("Engager d'abord la subvention")
        m, prevus = exact(montant), self.echeancier()
        ordonne = self.depense.montant(self.depense.du)
        if (rendu := self._dernier("compte rendu")) and ordonne + m > rendu["du"]:
            raise Irregularite(
                f"D'après le compte rendu, la subvention est de {self._dit(rendu['du'])}, dont {self._dit(ordonne)} déjà ordonnés"
            )
        if self.convention and ordonne + m > (permis := sum((x for j, x in prevus.items() if j <= jour), Decimal(0))):
            raise Irregularite(f"La convention prévoit {self._dit(permis)} à cette date, dont {self._dit(ordonne)} déjà ordonnés")
        limite = next((j for j, _ in sorted(prevus.items()) if j >= jour), None)
        numero = self.depense.ordonner(jour, m, self.objet, f"Décision du {self.notifie_le:%d/%m/%Y}", auteur, limite, inscrit_le)
        self._noter(jour, "ordre", inscrit_le, numero=numero, montant=m)
        return numero

    def payer(self, jour: date, numero: str, tresorerie: str, auteur: str, inscrit_le: date | None = None) -> None:
        self._apres(jour, inscrit_le)
        if self.depense is None:
            raise Irregularite("Engager d'abord la subvention")
        self.depense.payer(jour, numero, tresorerie, auteur, inscrit_le=inscrit_le)
        self._noter(jour, "versement", inscrit_le, numero=numero)

    @property
    def verse(self) -> Decimal:
        return self.depense.montant(self.depense.verse) if self.depense else Decimal(0)

    # --- Accounting for it

    def compte_rendu_avant(self) -> date | None:
        """Last day to say how the money was used. Nothing is asked for a grant to the body as a whole."""
        if self.cout is None or self.regles.compte_rendu is None:
            return None
        return self.regles.compte_rendu.fin(self.fin_exercice, self.calendrier)

    def rendre_compte(self, jour: date, depenses, autres_recettes=0) -> Decimal:
        """What the project really cost, and what others paid for it. Returns what the grant comes down to."""
        self._apres(jour)
        if self._dernier("compte rendu"):
            raise Irregularite("Le compte rendu est déjà reçu")
        if self.cout is None:
            raise Irregularite("Cette subvention n'est pas liée à un projet")
        reel, autres = exact(depenses), exact(autres_recettes)
        if reel < 0 or autres < 0:
            raise Irregularite("Des dépenses et des recettes sont positives")
        du = min(self.montant, max(Decimal(0), reel - autres))
        if self.convention and self.convention.proportionnelle:
            part = Fraction(self.montant) * min(Fraction(1), Fraction(reel) / Fraction(self.cout))
            du = min(du, (Decimal(part.numerator) / Decimal(part.denominator)).quantize(Decimal("0.01")))
        self._noter(jour, "compte rendu", depenses=reel, autres=autres, du=du)
        return du

    @property
    def a_rendre(self) -> Decimal:
        """Paid beyond what the project needed, less what was already claimed back."""
        if (c := self._dernier("compte rendu")) is None:
            return Decimal(0)
        reclame = sum((e["montant"] for e in self.evenements if e["genre"] == "reversement"), Decimal(0))
        return max(Decimal(0), self.verse - c["du"] - reclame)

    def reclamer(self, jour: date, compte: str, motif: str, auteur: str) -> str:
        """Ask for the unused part back. `compte` is the income account that receives it. Returns the number to collect."""
        self._apres(jour)
        if not (m := self.a_rendre):
            raise Irregularite("Rien n'est à rendre")
        if not motif.strip():
            raise Irregularite("Une demande de reversement dit pourquoi")
        piece = f"Compte rendu du {self._dernier('compte rendu')['jour']:%d/%m/%Y}"
        libelle = f"Reversement, {self.objet}"
        numero = self.depense.comptes.ordonner(jour, "recette", compte, m, self.beneficiaire, libelle, piece, auteur)
        self._noter(jour, "reversement", numero=numero, montant=m, motif=motif)
        return numero

    def terminer(self, jour: date, auteur: str) -> None:
        self._apres(jour)
        if self.depense is None:
            raise Irregularite("Engager d'abord la subvention")
        self.depense.terminer(jour, "subvention soldée", auteur)
        self._noter(jour, "fin")
