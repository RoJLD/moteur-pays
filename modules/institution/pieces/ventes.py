"""Sales, to members and to other customers."""

from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from typing import ClassVar

from modules.comptabilite.regles import RECETTE
from modules.institution.institution import Institution, d_un_bloc
from modules.institution.statuts import StatutsInstitution
from modules.reglement import Irregularite, lire_part


@dataclass(frozen=True)
class Clients:
    part_max: Fraction | None = None  # of the sales, to people who are not members; None for no limit

    def __post_init__(self):
        if self.part_max is not None:
            object.__setattr__(self, "part_max", lire_part(self.part_max))


@dataclass(frozen=True, kw_only=True)
class StatutsVentes(StatutsInstitution):
    GESTES_EN_PLUS: ClassVar[dict[str, str]] = {"vendre": "enregistrer les ventes"}
    COMPTES_EN_PLUS: ClassVar[tuple[str, ...]] = ("ventes",)

    clients: Clients = Clients()

    def __post_init__(self):
        self._objet("clients", Clients)
        super().__post_init__()


@dataclass(frozen=True)
class Vente:
    jour: date
    membre: str | None  # None for a customer who is not a member
    montant: int
    piece: str


class Ventes(Institution):
    def __init__(self, statuts: StatutsVentes, institution: str):
        super().__init__(statuts, institution)
        self.ventes: list[Vente] = []

    @d_un_bloc
    def vendre(self, jour: date, montant, compte: str, piece: str, auteur: str, membre: str | None = None) -> str:
        """A sale, or the total of several: to a member, whose purchases count for the share-out, or to other customers."""
        self._exiger(auteur, "vendre", jour)
        if membre is not None and self._adhesion(membre, jour) is None:
            raise Irregularite("Cette fiche n'est pas celle d'un membre : enregistrer une vente à un client")
        m = self.comptes.regles.lire_montant(montant)
        entree = self.comptes.comptant(jour, RECETTE, self.statuts.comptes["ventes"], montant, "Ventes", piece, compte, auteur)
        self._noter(jour, "vente", auteur, membre=membre, montant=m, piece=entree)
        return entree

    def _a_vente(self, c: dict, jour: date) -> None:
        self.ventes.append(Vente(jour, c["membre"], c["montant"], c["piece"]))

    @d_un_bloc
    def annuler_vente(self, jour: date, piece: str, motif: str, auteur: str) -> None:
        self._exiger(auteur, "vendre", jour)
        if not any(v.piece == piece for v in self.ventes):
            raise Irregularite(f"Aucune vente ne porte la référence {piece}")
        self.comptes.contrepasser(jour, piece, motif, auteur)
        self._noter(jour, "annulation", auteur, piece=piece)

    def _a_annulation(self, c: dict, jour: date) -> None:
        self.ventes = [v for v in self.ventes if v.piece != c["piece"]]

    def achats(self, annee: int) -> dict[str | None, int]:
        """What each member bought in a year of accounts, and under None what other customers did."""
        x, achats = self.comptes.exercice(annee), {}
        for v in self.ventes:
            if x.debut <= v.jour <= x.fin:
                achats[v.membre] = achats.get(v.membre, 0) + v.montant
        return achats

    def part_des_clients(self, annee: int) -> Fraction:
        achats = self.achats(annee)
        return Fraction(achats.get(None, 0), total) if (total := sum(achats.values())) else Fraction(0)

    def _taches(self, jour: date) -> list[tuple[date | None, str]]:
        taches, permis = super()._taches(jour), self.statuts.clients.part_max
        for annee, x in self.comptes.exercices.items():
            if not x.clos and permis is not None and (part := self.part_des_clients(annee)) > permis:
                texte = f"Ventes {x.nom} aux non-membres : {pour_cent(part)} du total, pour {pour_cent(permis)} permis"
                taches.append((None, texte))
        return taches


def pour_cent(part: Fraction) -> str:
    return f"{float(part * 100):.1f}".replace(".0", "").replace(".", ",") + " %"
