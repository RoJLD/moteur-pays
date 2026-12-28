"""Currencies that move: what a change in what one is worth does to trade and to prices. No country is named here.

A currency's value is a fraction away from its path, against the currencies that do not move: 0.10 is 10 % more. The
values are the scenario's: nothing here says why a currency moves. When the buyer's currency gains on the seller's, the
buyer buys more from that seller; every sale still has its buyer, since each flow is moved once, from the buyer's side.
Sales inside one currency do not move.
"""

from dataclasses import dataclass

from modules.monde.commerce import RESTE, Matrice


@dataclass(frozen=True)
class Changes:
    monnaies: dict[str, str]  # each country's currency
    cours: dict[str, tuple[float, ...]]  # each moving currency's value each year
    # Of what a country sells to the rest of the world, and buys from it, the share that is in each currency;
    # what is left is in currencies that do not move.
    ventes_au_reste: dict[str, dict[str, float]]
    achats_au_reste: dict[str, dict[str, float]]
    elasticite: float  # % of the volume traded per % of the buyer's currency against the seller's
    repercussion: float  # % of consumer prices per % of the currency against those of its partners, with the sign turned

    def _cours(self, monnaie: str, i: int) -> float:
        return self.cours[monnaie][i] if monnaie in self.cours else 0.0

    def _ecarts(self, pays: str, parts: dict[str, float], reste: dict[str, float], i: int) -> list[tuple[float, float]]:
        """For each partner, its share and what the country's currency gains on the partner's, the rest by currency."""
        ici = self._cours(self.monnaies[pays], i)
        vers = [(part, ici - self._cours(self.monnaies[p], i)) for p, part in parts.items() if p != RESTE]
        du_reste = parts.get(RESTE, 0.0)
        vers += [(du_reste * part, ici - self._cours(m, i)) for m, part in reste.items()]
        return vers + [(du_reste * (1 - sum(reste.values())), ici)]

    def exportations(self, pays: str, matrice: Matrice, i: int) -> float:
        """What prices take off the country's sales, as a fraction of them: it sells less where its currency gained."""
        vers = self._ecarts(pays, matrice.debouches(pays), self.ventes_au_reste.get(pays, {}), i)
        return -self.elasticite * sum(part * ecart for part, ecart in vers)

    def importations(self, pays: str, matrice: Matrice, i: int) -> float:
        """What prices add to the country's purchases abroad, as a fraction of them."""
        de = self._ecarts(pays, _origines(matrice, pays), self.achats_au_reste.get(pays, {}), i)
        return self.elasticite * sum(part * ecart for part, ecart in de)

    def effectif(self, pays: str, matrice: Matrice, i: int) -> float:
        """The country's currency against those of the partners that have another, weighted by what it buys from each."""
        de = self._ecarts(pays, _origines(matrice, pays), self.achats_au_reste.get(pays, {}), i)
        monnaie = self.monnaies[pays]
        # A partner that shares the currency weighs nothing: the gap with it is zero by construction, and so is left out.
        memes = sum(part for p, part in _origines(matrice, pays).items() if p != RESTE and self.monnaies[p] == monnaie)
        memes += _origines(matrice, pays).get(RESTE, 0.0) * self.achats_au_reste.get(pays, {}).get(monnaie, 0.0)
        return sum(part * ecart for part, ecart in de) / (1 - memes) if memes < 1 else 0.0

    def prix(self, pays: str, matrice: Matrice, i: int) -> float:
        """Consumer prices away from their path: a currency that gains makes what is bought abroad cheaper."""
        return -self.repercussion * self.effectif(pays, matrice, i)

    def du_reste(self, matrice: Matrice, pays: tuple[str, ...], i: int) -> float:
        """The rest of the world's sales to the countries less its purchases from them, for what prices move, in the
        trade table's unit. The rest of the world is a party: its side has to be counted for the world to close.
        """
        total = 0.0
        for p in pays:
            ici = self._cours(self.monnaies[p], i)
            # It sells more to a country whose currency gained, and buys less from it: both widen its balance.
            for flux, parts in (
                (matrice.ventes[RESTE][p], self.achats_au_reste.get(p, {})),
                (matrice.ventes[p][RESTE], self.ventes_au_reste.get(p, {})),
            ):
                gain = sum(part * (ici - self._cours(m, i)) for m, part in parts.items()) + (1 - sum(parts.values())) * ici
                total += self.elasticite * flux * gain
        return total


def _origines(matrice: Matrice, acheteur: str) -> dict[str, float]:
    """The share of a country's imports that each partner sells."""
    total = matrice.importations(acheteur)
    return {v: ligne[acheteur] / total for v, ligne in matrice.ventes.items() if acheteur in ligne}
