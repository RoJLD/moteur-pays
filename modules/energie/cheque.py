"""An energy voucher: once granted, it is money only when it settles a bill, and it runs out."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.demarches.dossier import ACCORDE, Dossier
from modules.reglement import Irregularite, construire, lire_fiche
from modules.versements.flux import MENAGES, Mouvement


@dataclass(frozen=True)
class ReglesCheque:
    nom: str
    source: str
    bascule: tuple[int, int]  # month and day from which a voucher lasts one more year
    fin: tuple[int, int]  # month and day when vouchers run out
    payeur: str
    operation: str
    programme: str | None = None

    def __post_init__(self):
        for x in ("bascule", "fin"):
            object.__setattr__(self, x, tuple(getattr(self, x)))
            date(2024, *getattr(self, x))


def lire_cheque(chemin: Path) -> ReglesCheque:
    return construire(ReglesCheque, lire_fiche(chemin), chemin.name)


class Cheque:
    def __init__(self, regles: ReglesCheque, dossier: Dossier):
        decision = next((e for e in dossier.evenements if e["genre"] == "décision"), None)
        if decision is None or dossier.etat(decision["jour"]).statut != ACCORDE:
            raise Irregularite("Rien ne se verse sans une décision d'accord")
        self.regles, self.emis_le, self.montant = regles, decision["jour"], decision["montant"]
        self.usages: list[tuple[date, float]] = []

    @property
    def valable_jusquau(self) -> date:
        tard = (self.emis_le.month, self.emis_le.day) >= self.regles.bascule
        return date(self.emis_le.year + 1 + tard, *self.regles.fin)

    @property
    def reste(self) -> float:
        return round(self.montant - sum(m for _, m in self.usages), 2)

    def regler(self, jour: date, facture: float) -> float:
        """Pay all or part of a bill. Returns what is left for the customer to pay."""
        if not self.emis_le <= jour <= self.valable_jusquau:
            raise Irregularite(f"Ce chèque valait jusqu'au {self.valable_jusquau:%d/%m/%Y}")
        if self.reste <= 0:
            raise Irregularite("Ce chèque est déjà utilisé")
        pris = min(self.reste, facture)
        self.usages.append((jour, pris))
        return round(facture - pris, 2)

    def mouvements(self) -> list[Mouvement]:
        r = self.regles
        return [Mouvement(j, r.payeur, MENAGES, r.operation, m, r.nom, r.programme) for j, m in self.usages]
