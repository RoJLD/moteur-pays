"""Who sells how much to whom, in one year and one unit. No country is named here.

The rest of the world is a party like the others: it takes what is left of each country's total, so that every sale has
a buyer. What it sells to itself is not known and not needed.
"""

from dataclasses import dataclass

RESTE = "RDM"


@dataclass(frozen=True)
class Matrice:
    annee: int
    ventes: dict[str, dict[str, float]]  # ventes[seller][buyer]

    @classmethod
    def avec_reste(
        cls, annee: int, ventes: dict[str, dict[str, float]], exportations: dict[str, float], importations: dict[str, float]
    ) -> "Matrice":
        """Complete the sales between known countries with what each sells to, and buys from, everyone else."""
        v = {c: dict(ligne) | {RESTE: exportations[c] - sum(ligne.values())} for c, ligne in ventes.items()}
        v[RESTE] = {p: importations[p] - sum(ligne.get(p, 0.0) for ligne in ventes.values()) for p in ventes}
        if negatifs := [f"{c} vers {p}" for c, ligne in v.items() for p, x in ligne.items() if x < 0]:
            raise ValueError(f"commerce {annee}: partners add up to more than the total, {', '.join(negatifs)}")
        return cls(annee, v)

    @property
    def pays(self) -> list[str]:
        return [c for c in self.ventes if c != RESTE]

    def exportations(self, vendeur: str) -> float:
        return sum(self.ventes[vendeur].values())

    def importations(self, acheteur: str) -> float:
        return sum(ligne.get(acheteur, 0.0) for ligne in self.ventes.values())

    def debouches(self, vendeur: str) -> dict[str, float]:
        """The share of a country's exports that each partner buys."""
        total = self.exportations(vendeur)
        return {p: x / total for p, x in self.ventes[vendeur].items()}
