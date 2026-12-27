"""Shares: subscribed by members, paid at once, given back at what they are worth when someone leaves."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from typing import ClassVar

from modules.comptabilite.livre import Ligne
from modules.institution.institution import Institution, d_un_bloc
from modules.institution.statuts import StatutsInstitution
from modules.reglement import Irregularite, lire_part


@dataclass(frozen=True)
class ReglesParts:
    valeur: int | str  # exact: 20 or "15.50"
    minimum: int = 1
    minimum_organisation: int = 1
    plancher: Fraction | None = None  # the capital stays above this share of the highest it reached

    def __post_init__(self):
        for champ in ("minimum", "minimum_organisation"):
            if type(n := getattr(self, champ)) is not int or n < 1:
                raise ValueError(f"`{champ}`: a member holds one share at least")
        if self.plancher is not None:
            object.__setattr__(self, "plancher", lire_part(self.plancher))


@dataclass(frozen=True, kw_only=True)
class StatutsParts(StatutsInstitution):
    COMPTES_EN_PLUS: ClassVar[tuple[str, ...]] = ("capital", "banque")

    parts: ReglesParts

    def __post_init__(self):
        self._objet("parts", ReglesParts)
        super().__post_init__()

    def _verifier(self) -> None:
        super()._verifier()
        if self.valeur <= 0:
            raise ValueError("parts: a share is worth something")
        if not self.regles_comptables.de_tresorerie(self.comptes["banque"]):
            raise ValueError("comptes: `banque` is not an account of cash or bank")

    @property
    def valeur(self) -> int:
        """What a share is worth, in the smallest unit."""
        return self.regles_comptables.lire_montant(self.parts.valeur)


@dataclass(frozen=True)
class Mouvement:
    """Shares subscribed, or given back when negative."""

    jour: date
    membre: str
    parts: int


class Parts(Institution):
    ENTREE_EN_PLUS: ClassVar[dict[str, bool]] = {"parts": True}

    def __init__(self, statuts: StatutsParts, institution: str):
        super().__init__(statuts, institution)
        self.capital: list[Mouvement] = []
        self.a_rembourser: dict[str, int] = {}  # shares of those who left

    def _accueillir(self, jour: date, membre: str, entree: Mapping, auteur: str) -> None:
        super()._accueillir(jour, membre, entree, auteur)
        organisation = self._genre(membre) == self.statuts.fiches["organisations"]
        minimum = self.statuts.parts.minimum_organisation if organisation else self.statuts.parts.minimum
        if type(entree["parts"]) is int and entree["parts"] < minimum:
            raise Irregularite(f"Il faut souscrire {minimum} part(s) au moins")
        self._souscrire(jour, membre, entree["parts"], auteur)

    @d_un_bloc
    def souscrire(self, jour: date, membre: str, parts: int, auteur: str) -> None:
        """A member takes more shares, paid the same day. This gives no more votes."""
        self._exiger(auteur, "encaisser", jour)
        if self._adhesion(membre, jour) is None:
            raise Irregularite("Cette fiche n'est pas celle d'un membre")
        self._souscrire(jour, membre, parts, auteur)

    def _souscrire(self, jour: date, membre: str, parts: int, auteur: str) -> None:
        if type(parts) is not int or parts < 1:
            raise Irregularite("On souscrit un nombre entier de parts")
        somme, c = self._exact(parts * self.statuts.valeur), self.statuts.comptes
        lignes = [Ligne(c["banque"], debit=somme), Ligne(c["capital"], credit=somme)]
        self.comptes.ecrire(jour, "Souscription de parts", lignes, f"Souscription {len(self.capital) + 1}", auteur)
        self._noter(jour, "souscription", auteur, membre=membre, parts=parts)

    def _a_souscription(self, c: dict, jour: date) -> None:
        self.capital.append(Mouvement(jour, c["membre"], c["parts"]))

    def parts(self, membre: str, jour: date = date.max) -> int:
        return sum(m.parts for m in self.capital if m.membre == membre and m.jour <= jour)

    def _a_regler(self, membre: str, jour: date) -> str | None:
        return super()._a_regler(membre, jour) if self.parts(membre, jour) > 0 else "parts à souscrire"

    def montant_capital(self) -> int:
        return -self.comptes.solde(self.statuts.comptes["capital"])

    def plus_haut_capital(self) -> int:
        """The most it ever was at the end of a day."""
        haut = total = 0
        jours: dict[date, int] = {}
        for m in self.capital:
            jours[m.jour] = jours.get(m.jour, 0) + m.parts
        for jour in sorted(jours):
            total += jours[jour]
            haut = max(haut, total)
        return haut * self.statuts.valeur

    def _au_depart(self, jour: date, membre: str, auteur: str) -> None:
        super()._au_depart(jour, membre, auteur)
        self._noter(jour, "retrait", auteur, membre=membre, parts=self.parts(membre))

    def _a_retrait(self, c: dict, jour: date) -> None:
        self.a_rembourser[c["membre"]] = c["parts"]

    def valeur_de_retrait(self, parts: int) -> int:
        """What these shares give back: what was paid for them, less their share of the losses on the balance sheet."""
        c = self.statuts.comptes
        pertes = max(0, self.comptes.solde(c["deficit"]) + self.comptes.solde(self.comptes.regles.resultat["deficit"]))
        pertes = max(0, pertes - max(0, self._absorbe()))
        nominal, capital = parts * self.statuts.valeur, self.montant_capital()
        # Rounded up, so that those who stay do not bear the fraction of a cent.
        return max(0, nominal - -(-pertes * nominal // capital)) if capital else 0

    @d_un_bloc
    def rembourser(self, jour: date, membre: str, piece: str, auteur: str) -> int:
        """Give back the shares of someone who left. Returns what was paid, in the smallest unit."""
        self._exiger(auteur, "encaisser", jour)
        if not (parts := self.a_rembourser.get(membre)):
            raise Irregularite("Aucune part à rembourser à cette personne")
        nominal, plancher = parts * self.statuts.valeur, self.statuts.parts.plancher
        if plancher is not None and self.montant_capital() - nominal < plancher * self.plus_haut_capital():
            raise Irregularite("Ce remboursement ferait passer le capital sous son plancher : attendre d'autres souscriptions")
        du, c = self.valeur_de_retrait(parts), self.statuts.comptes
        lignes = [Ligne(c["capital"], debit=self._exact(nominal))]
        lignes += [Ligne(c["banque"], credit=self._exact(du))] if du else []
        lignes += [Ligne(c["deficit"], credit=self._exact(nominal - du))] if nominal != du else []
        self.comptes.ecrire(jour, "Remboursement de parts", lignes, piece, auteur)
        self._noter(jour, "remboursement", auteur, membre=membre, parts=parts, montant=du)
        return du

    def _a_remboursement(self, c: dict, jour: date) -> None:
        self.capital.append(Mouvement(jour, c["membre"], -c["parts"]))
        del self.a_rembourser[c["membre"]]

    def _avant_oubli(self, membre: str) -> None:
        super()._avant_oubli(membre)
        if self.a_rembourser.get(membre):
            raise Irregularite("Il reste une somme à verser à cette personne : sa fiche ne s'efface pas encore")

    def _taches(self, jour: date) -> list[tuple[date | None, str]]:
        taches = super()._taches(jour)
        if self.a_rembourser:
            taches.append((None, f"Rembourser les parts de {len(self.a_rembourser)} ancien(s) membre(s)"))
        return taches
