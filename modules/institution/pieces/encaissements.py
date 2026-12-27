"""Money received from someone, for a fee or as a gift: what both pieces share."""

from dataclasses import dataclass
from datetime import date

from modules.comptabilite.regles import RECETTE
from modules.institution.institution import Institution, d_un_bloc
from modules.institution.statuts import StatutsInstitution
from modules.reglement import Irregularite


@dataclass(frozen=True)
class Don:
    jour: date
    donateur: str | None  # None for an anonymous gift
    montant: int
    piece: str
    appel: str | None = None  # the fee it pays, when it is one


def le_jour(c: dict, jour: date) -> date:
    """The day it happened, when it was written down later."""
    return date.fromisoformat(c["le"]) if "le" in c else jour


class Encaissements(Institution):
    def __init__(self, statuts: StatutsInstitution, institution: str):
        super().__init__(statuts, institution)
        self.dons: list[Don] = []  # gifts, and fees once paid

    def _recevoir(
        self, jour: date, quoi: str, m: int, libelle: str, piece: str, compte: str, auteur: str, inscrit_le: date, projet=None
    ) -> str:  # fmt: skip
        code = self.statuts.comptes[quoi]
        return self.comptes.comptant(
            jour, RECETTE, code, self._exact(m), libelle, piece, compte, auteur, projet=projet, inscrit_le=inscrit_le
        )

    @d_un_bloc
    def rejeter(self, jour: date, piece: str, motif: str, auteur: str, inscrit_le: date | None = None) -> None:
        """Undo a payment or a gift that failed, such as a cheque returned by the bank. The fee is due again."""
        ecrit, le = self._inscription(jour, inscrit_le)
        self._exiger(auteur, "encaisser", ecrit)
        if not any(d.piece == piece for d in self.dons):
            raise Irregularite(f"Aucun versement ne porte la référence {piece}")
        self.comptes.contrepasser(jour, piece, motif, auteur, inscrit_le=ecrit)
        self._noter(ecrit, "rejet", auteur, piece=piece, **le)

    def _a_rejet(self, c: dict, jour: date) -> None:
        don = next(d for d in self.dons if d.piece == c["piece"])
        self.dons.remove(don)
        self._reprendre(don, le_jour(c, jour))

    def _reprendre(self, don: Don, jour: date) -> None:
        """What a failed payment had settled is due again."""
