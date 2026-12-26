"""How a dearer import or a tax travels from branch to branch, and who pays in the end.

Leontief's price model: recipes and quantities do not change, so nobody buys less or switches. It is the first-round bill,
an upper bound for a lasting shock. Wages do not follow prices.
"""

from dataclasses import dataclass, field

from modules.branches.modele import Modele
from packs.ocde_branches import MENAGES
from socle.branches import BRANCHES, HORS_BRANCHE, USAGES

PRECISION = 1e-12


@dataclass(frozen=True)
class Reglages:
    repercussion: float = 1.0  # share of a cost increase that branches pass on to their customers
    tva: float = 0.0  # average VAT rate added to what households pay more
    alignees: tuple[str, ...] = ()  # branches whose home producers charge the world price: they gain when imports get dearer

    def __post_init__(self):
        if not 0 <= self.repercussion <= 1:
            raise ValueError("`repercussion` is a share, between 0 and 1")
        if not 0 <= self.tva < 1:
            raise ValueError("`tva` is a rate, such as 0.2")
        if inconnues := set(self.alignees) - set(BRANCHES):
            raise ValueError(f"unknown branches in `alignees`: {', '.join(sorted(inconnues))}")


@dataclass(frozen=True)
class TaxeCarbone:
    prix: float  # national currency per tonne of CO2 equivalent, on top of what is already paid
    gaz: str = "GHG"
    menages: bool = True  # also tax what households burn themselves
    exonerees: tuple[str, ...] = ()
    frontieres: bool = False  # also tax imports, as if they were made as they are here

    def __post_init__(self):
        if inconnues := set(self.exonerees) - set(BRANCHES):
            raise ValueError(f"unknown branches in `exonerees`: {', '.join(sorted(inconnues))}")


@dataclass(frozen=True)
class Repercussions:
    """Amounts in millions. Uses and other sales, minus margins, add up to the import bill plus the charges on branches."""

    prix: dict[str, float]  # relative change of each branch's price
    usages: dict[str, float]  # what each final use pays more, before VAT
    marges: dict[str, float]  # gained (+) or lost (-) by each branch
    autres_ventes: float
    facture: float  # extra cost of the same imports
    charges: float  # taxes paid by branches
    menages_direct: float = 0.0  # tax on what households burn themselves
    tva: float = 0.0

    @property
    def menages(self) -> float:
        return self.usages["menages"] + self.menages_direct + self.tva


def repercuter(
    m: Modele,
    importes: dict[str, float] | None = None,
    charges: dict[str, float] | None = None,
    reglages: Reglages | None = None,
    menages_direct: float = 0.0,
) -> Repercussions:
    """`importes`: relative change of import prices by product. `charges`: a new cost by branch, in millions."""
    t, importes, charges, reglages = m.t, importes or {}, charges or {}, reglages or Reglages()
    if inconnus := set(importes) - set(BRANCHES) - {HORS_BRANCHE}:
        raise ValueError(f"unknown products: {', '.join(sorted(inconnus))}")
    dm = dict.fromkeys(t.achats_importes, 0.0) | importes
    propre = m.par_unite(
        {b: charges.get(b, 0.0) + sum(dm[p] * achats[b] for p, achats in t.achats_importes.items()) for b in BRANCHES}
    )
    prix = dict.fromkeys(BRANCHES, 0.0)
    while True:
        couts = {j: propre[j] + sum(m.coefficients[i][j] * prix[i] for i in BRANCHES) for j in BRANCHES}
        suivant = {j: dm[j] if j in reglages.alignees else reglages.repercussion * couts[j] for j in BRANCHES}
        ecart = max(abs(suivant[j] - prix[j]) for j in BRANCHES)
        prix = suivant
        if ecart < PRECISION:
            break
    usages = {
        u: sum(prix[b] * v for b, v in t.demande[u].items()) + sum(dm[p] * v for p, v in t.demande_importee[u].items())
        for u in USAGES
    }
    achats = {p: sum(t.achats_importes[p].values()) + sum(d[p] for d in t.demande_importee.values()) for p in dm}
    return Repercussions(
        prix=prix,
        usages=usages,
        marges={b: t.comptes[b].production * (prix[b] - couts[b]) for b in BRANCHES},
        autres_ventes=sum(prix[b] * v for b, v in t.autres_ventes.items()),
        facture=sum(dm[p] * v for p, v in achats.items()),
        charges=sum(charges.values()),
        menages_direct=menages_direct,
        tva=reglages.tva * (usages["menages"] + menages_direct),
    )


@dataclass
class Carbone:
    """Emissions of a country's branches, and what a tax on them does."""

    m: Modele
    emissions: dict[str, dict[str, float]] = field(repr=False)

    def de(self, gaz: str) -> dict[str, float]:
        if gaz not in self.emissions:
            raise ValueError(f"{gaz}: not published here, only {', '.join(self.emissions)}")
        return self.emissions[gaz]

    def par_unite(self, gaz: str) -> dict[str, float]:
        """Tonnes per million made, by the branch itself."""
        return self.m.par_unite(self.de(gaz))

    def chaine(self, gaz: str) -> dict[str, float]:
        """Tonnes per million sold to final users, all suppliers in the country included."""
        propre = self.par_unite(gaz)
        return {j: sum(self.m.besoins[i][j] * propre[i] for i in BRANCHES) for j in BRANCHES}

    def par_usage(self, gaz: str) -> dict[str, float]:
        """Tonnes emitted in the country to make what each final use buys."""
        chaine = self.chaine(gaz)
        return {u: sum(chaine[b] * v for b, v in d.items()) for u, d in self.m.t.demande.items()}

    def taxer(self, taxe: TaxeCarbone, reglages: Reglages | None = None) -> Repercussions:
        emis = self.de(taxe.gaz)
        charges = {b: 0.0 if b in taxe.exonerees else taxe.prix * emis[b] / 1e6 for b in BRANCHES}
        importes = {b: taxe.prix * v / 1e6 for b, v in self.chaine(taxe.gaz).items()} if taxe.frontieres else {}
        return repercuter(self.m, importes, charges, reglages, taxe.prix * emis[MENAGES] / 1e6 if taxe.menages else 0.0)
