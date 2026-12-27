"""The money side of a contract or a grant, written in the books of `modules/comptabilite`: promised, owed, paid.

Nothing is signed without credits: the promise is entered in the books first, and a refusal there stops the signature.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from modules.comptabilite.livre import Comptes
from modules.reglement import Irregularite


@dataclass
class Depense:
    comptes: Comptes
    compte: str  # budget account it is charged to
    tiers: str
    objet: str
    engagement: str | None = None
    promis: int = 0  # in the smallest unit, like the books
    factures: list[str] = field(default_factory=list)
    soldee: bool = False

    def _lire(self, montant: Decimal) -> int:
        return self.comptes.regles.lire_montant(montant)

    def dit(self, unites: int) -> str:
        return self.comptes.regles.ecrire_montant(unites)

    def montant(self, unites: int) -> Decimal:
        return Decimal(unites).scaleb(-self.comptes.regles.decimales)

    @property
    def du(self) -> int:
        """Billed so far. A bill undone in the books no longer counts."""
        return sum(self.comptes.factures[n].montant for n in self.factures if n not in self.comptes.annulees)

    @property
    def verse(self) -> int:
        lues = [self.comptes.factures[n] for n in self.factures if n not in self.comptes.annulees]
        return sum(f.montant - f.reste for f in lues)

    def engager(self, jour: date, montant: Decimal, auteur: str) -> None:
        self.engagement = self.comptes.engager(jour, "depense", self.compte, montant, self.tiers, self.objet, auteur)
        self.promis = self._lire(montant)

    def changer(self, jour: date, montant: Decimal, motif: str, auteur: str) -> None:
        """Set the promise to a new total. When credits are short, the old promise stays."""
        nouveau, ancien = self._lire(montant), self.promis
        if nouveau < self.du:
            raise Irregularite(f"{self.dit(self.du)} sont déjà facturés")
        if nouveau == ancien:
            return
        self._solder(jour, motif, auteur)
        try:
            self._reprendre(jour, nouveau, auteur)
        except Irregularite:
            self._reprendre(jour, ancien, auteur)
            raise

    def _solder(self, jour: date, motif: str, auteur: str) -> None:
        if self.engagement and self.comptes.engagements[self.engagement].reste:
            self.comptes.degager(jour, self.engagement, motif, auteur)
        self.engagement = None

    def _reprendre(self, jour: date, total: int, auteur: str) -> None:
        if reste := total - self.du:
            self.engagement = self.comptes.engager(
                jour, "depense", self.compte, self.montant(reste), self.tiers, self.objet, auteur
            )
        self.promis = total

    def ordonner(
        self,
        jour: date,
        montant: Decimal,
        libelle: str,
        piece: str,
        auteur: str,
        echeance: date | None,
        inscrit_le: date | None = None,
    ) -> str:
        m = self._lire(montant)
        if self.soldee or m > self.promis - self.du:
            raise Irregularite(
                f"Il reste {self.dit(0 if self.soldee else self.promis - self.du)} à facturer sur ce qui est signé"
            )
        numero = self.comptes.ordonner(
            jour,
            "depense",
            self.compte,
            montant,
            self.tiers,
            libelle,
            piece,
            auteur,
            engagement=self.engagement,
            echeance=echeance,
            inscrit_le=inscrit_le,
        )
        self.factures.append(numero)
        return numero

    def payer(
        self,
        jour: date,
        numero: str,
        tresorerie: str,
        auteur: str,
        montant: Decimal | None = None,
        inscrit_le: date | None = None,
    ) -> None:
        if numero not in self.factures:
            raise Irregularite(f"{numero} ne concerne pas ce dossier")
        self.comptes.regler(jour, numero, tresorerie, auteur, montant, inscrit_le=inscrit_le)

    def terminer(self, jour: date, motif: str, auteur: str) -> None:
        """Give back the credits that will not be used."""
        self._solder(jour, motif, auteur)
        self.soldee = True
