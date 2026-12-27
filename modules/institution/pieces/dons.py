"""Gifts, and the receipts that give donors a tax relief."""

from dataclasses import dataclass
from datetime import date
from typing import ClassVar

from modules.institution.institution import d_un_bloc
from modules.institution.pieces.encaissements import Don, Encaissements, le_jour
from modules.institution.statuts import StatutsInstitution
from modules.reglement import Irregularite


@dataclass(frozen=True)
class Recus:
    """Receipts that give donors a tax relief."""

    habilitee: bool = False  # whether the association may issue any
    cotisations: bool = False  # whether fees count, when members get nothing in return


@dataclass(frozen=True, kw_only=True)
class StatutsDons(StatutsInstitution):
    COMPTES_EN_PLUS: ClassVar[tuple[str, ...]] = ("dons",)

    recus: Recus = Recus()

    def __post_init__(self):
        self._objet("recus", Recus)
        super().__post_init__()


class Dons(Encaissements):
    def __init__(self, statuts: StatutsDons, institution: str):
        super().__init__(statuts, institution)
        self.recus: list[dict] = []

    @d_un_bloc
    def donner(
        self, jour: date, montant, compte: str, piece: str, auteur: str, donateur: str | None = None, projet: str | None = None,
        inscrit_le: date | None = None,
    ) -> None:  # fmt: skip
        """A gift of money. `donateur` is the code of a record, a member or not; without it, no receipt is possible."""
        ecrit, le = self._inscription(jour, inscrit_le)
        self._exiger(auteur, "encaisser", ecrit)
        if donateur is not None:
            self.registres.etat(donateur, jour)
        if (m := self.comptes.regles.lire_montant(montant)) <= 0:
            raise Irregularite("Un montant est positif")
        entree = self._recevoir(jour, "dons", m, "Don", piece, compte, auteur, ecrit, projet)
        self._noter(ecrit, "don", auteur, donateur=donateur, montant=m, piece=entree, **le)

    def _a_don(self, c: dict, jour: date) -> None:
        self.dons.append(Don(le_jour(c, jour), c["donateur"], c["montant"], c["piece"]))

    @d_un_bloc
    def etablir_recu(self, jour: date, donateur: str, annee: int, auteur: str) -> dict:
        """What the tax receipt of a donor must say for a calendar year. It is to be copied on the official form and signed.

        The association answers for its right to issue one. Keep a copy: once the record is erased, the name is gone from here.
        """
        self._exiger(auteur, "encaisser", jour)
        if not self.statuts.recus.habilitee:
            raise Irregularite("Les statuts ne disent pas que l'association peut établir des reçus fiscaux")
        if jour <= date(annee, 12, 31):
            raise Irregularite("Le reçu d'une année s'établit une fois l'année finie")
        if any((x["donateur"], x["annee"]) == (donateur, annee) for x in self.recus):
            raise Irregularite("Le reçu de cette année est déjà établi")
        siens = [
            d for d in self.dons
            if d.donateur == donateur and d.jour.year == annee and (self.statuts.recus.cotisations or d.appel is None)
        ]  # fmt: skip
        if not siens:
            raise Irregularite("Aucun don cette année-là")
        numero = f"{annee}-{1 + sum(x['annee'] == annee for x in self.recus):04}"
        self._noter(
            jour, "recu", auteur, numero=numero, donateur=donateur, annee=annee, montant=sum(d.montant for d in siens),
            versements=[[d.jour, d.montant] for d in siens],
        )  # fmt: skip
        return self.recus[-1]

    def _a_recu(self, c: dict, jour: date) -> None:
        self.recus.append(c)

    def dons_a_declarer(self, annee: int) -> tuple[int, int]:
        """How many receipts, and for how much in all: what the yearly declaration asks."""
        siens = [x for x in self.recus if x["annee"] == annee]
        return len(siens), sum(x["montant"] for x in siens)
