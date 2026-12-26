"""What someone owes to an institution: a fee, a fine, a bill. It is asked for, paid, contested, cut or waived.

The other way round from `suivi.py`, which pays people. Both end as entries of the ledger, beside the budget.
"""

from dataclasses import dataclass
from datetime import date

from modules.reglement import Delai, Irregularite, lire_delai
from socle.grand_livre import Ecriture

CENTIME = 0.005


@dataclass(frozen=True)
class ReglesCreance:
    crediteur: str  # code of the institution that receives the money
    debiteur: str  # code of the sector that pays it: S1M for households, S11 for firms
    operation: str  # code of the shared list of operations
    paiement: Delai  # to pay, from the notice
    contestation: Delai | None = None  # to contest; None when the law sets no limit
    suspensif: bool = True  # contesting stops the time to pay
    programme: str | None = None

    def __post_init__(self):
        for x in ("paiement", "contestation"):
            if isinstance(valeur := getattr(self, x), dict):
                object.__setattr__(self, x, lire_delai(valeur, x))


class Creance:
    def __init__(self, regles: ReglesCreance, objet: str, montant: float, notifiee: date):
        if montant <= 0 or not objet.strip():
            raise Irregularite("Une créance porte un objet et un montant")
        self.regles, self.objet, self.montant, self.notifiee = regles, objet, round(montant, 2), notifiee
        self.evenements: list[dict] = []

    def _noter(self, jour: date, genre: str, **contenu) -> None:
        if jour < (self.evenements[-1]["jour"] if self.evenements else self.notifiee):
            raise Irregularite("Un événement ne peut pas être daté avant le précédent")
        self.evenements.append({"jour": jour, "genre": genre} | contenu)

    def _total(self, *genres: str) -> float:
        return sum(e["montant"] for e in self.evenements if e["genre"] in genres)

    @property
    def reste(self) -> float:
        """What is still owed. Below zero: too much was paid, and it is to be given back."""
        return round(self.montant - self._total("annulation", "remise", "paiement") + self._total("restitution"), 2)

    @property
    def contestee(self) -> bool:
        etats = [e["genre"] for e in self.evenements if e["genre"] in ("contestation", "réponse")]
        return bool(etats) and etats[-1] == "contestation"

    def en_retard(self, jour: date) -> bool:
        if self.reste < CENTIME or (self.contestee and self.regles.suspensif):
            return False
        depart = self.notifiee
        if self.regles.suspensif:
            depart = max([depart, *(e["jour"] for e in self.evenements if e["genre"] == "réponse")])
        return jour > self.regles.paiement.fin(depart)

    def payer(self, jour: date, montant: float) -> None:
        if not 0 < montant <= self.reste + CENTIME:
            raise Irregularite(f"Il reste {max(self.reste, 0):.2f} à payer")
        self._noter(jour, "paiement", montant=montant)

    def contester(self, jour: date, motif: str) -> None:
        limite = self.regles.contestation and self.regles.contestation.fin(self.notifiee)
        if limite and jour > limite:
            raise Irregularite(f"Le délai pour contester a pris fin le {limite:%d/%m/%Y}")
        if any(e["genre"] == "contestation" for e in self.evenements):
            raise Irregularite("Cette créance a déjà été contestée")
        self._noter(jour, "contestation", motif=motif)

    def repondre(self, jour: date, annule: float, motif: str, auteur: str) -> None:
        """`annule` is the part that was never owed: 0 when the claim fails, the whole amount when it succeeds."""
        if not self.contestee:
            raise Irregularite("Cette créance n'est pas contestée")
        self._reduire(jour, "annulation", annule, motif, auteur)
        self._noter(jour, "réponse", motif=motif, auteur=auteur)

    def remettre(self, jour: date, montant: float, motif: str, auteur: str) -> None:
        """Waive what is owed but cannot be paid."""
        if not 0 < montant <= self.reste + CENTIME:
            raise Irregularite("Une remise porte sur ce qui reste à payer")
        self._reduire(jour, "remise", montant, motif, auteur)

    def _reduire(self, jour: date, genre: str, montant: float, motif: str, auteur: str) -> None:
        if not motif.strip() or not auteur.strip():
            raise Irregularite("Une réponse ou une remise dit pourquoi, et porte le nom de son auteur")
        if not 0 <= montant <= self.montant - self._total("annulation", "remise") + CENTIME:
            raise Irregularite("On n'annule pas plus que ce qui a été demandé")
        self._noter(jour, genre, montant=montant)

    def restituer(self, jour: date) -> float:
        """Give back what was paid and turned out not to be owed."""
        if self.reste > -CENTIME:
            raise Irregularite("Rien n'est à restituer")
        montant = -self.reste
        self._noter(jour, "restitution", montant=montant)
        return montant

    def mouvements(self) -> list[tuple[date, float]]:
        signes = {"paiement": 1, "restitution": -1}
        return [(e["jour"], signes[e["genre"]] * e["montant"]) for e in self.evenements if e["genre"] in signes]


def recettes(creances: list[Creance]) -> list[Ecriture]:
    """What was really paid, by year and object, in millions. Nobody can be found in it, only totals."""
    totaux: dict[tuple, float] = {}
    for c in creances:
        r = c.regles
        for jour, montant in c.mouvements():
            cle = (jour.year, r.debiteur, r.crediteur, r.operation, c.objet, r.programme)
            totaux[cle] = totaux.get(cle, 0.0) + montant
    return [
        Ecriture(annee, de, vers, operation, round(total, 2) / 1e6, detail=objet, programme=programme)
        for (annee, de, vers, operation, objet, programme), total in sorted(totaux.items(), key=lambda x: str(x[0]))
    ]
