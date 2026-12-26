"""Who depends on whom between branches: Leontief's model, with fixed recipes.

Each branch needs the same inputs per unit made whatever it makes, nothing runs short, and the income earned is not spent
again. It tells what a demand sets in motion, not what the economy ends up doing.
"""

from dataclasses import dataclass
from functools import cached_property

from socle.branches import BRANCHES, USAGES, TableauBranches

Matrice = dict[str, dict[str, float]]


def inverser(m: Matrice) -> Matrice:
    """Gauss-Jordan with partial pivoting; 38 rows take a few milliseconds, so no numerical package is needed."""
    noms = list(m)
    n = len(noms)
    lignes = [[m[i][j] for j in noms] + [float(i == j) for j in noms] for i in noms]
    for k in range(n):
        pivot = max(range(k, n), key=lambda r: abs(lignes[r][k]))
        if abs(lignes[pivot][k]) < 1e-12:
            raise ValueError("the matrix cannot be inverted")
        lignes[k], lignes[pivot] = lignes[pivot], lignes[k]
        p = lignes[k][k]
        lignes[k] = [x / p for x in lignes[k]]
        for r in range(n):
            if r != k and (f := lignes[r][k]):
                lignes[r] = [x - f * y for x, y in zip(lignes[r], lignes[k], strict=True)]
    return {i: dict(zip(noms, lignes[r][n:], strict=True)) for r, i in enumerate(noms)}


@dataclass(frozen=True)
class Contenu:
    """Where the money spent ends up: earned in the country, abroad, or taken by taxes on products."""

    valeur_ajoutee: float
    importations: float
    taxes: float

    @property
    def total(self) -> float:
        return self.valeur_ajoutee + self.importations + self.taxes

    @property
    def part_importee(self) -> float:
        """Taxes left out, as in the figures the OECD publishes."""
        return self.importations / (self.importations + self.valeur_ajoutee)


@dataclass(frozen=True)
class Effet:
    """What a change in demand sets in motion, in millions."""

    production: dict[str, float]
    valeur_ajoutee: dict[str, float]
    salaires: dict[str, float]
    importations: float
    taxes: float


class Modele:
    def __init__(self, tableau: TableauBranches):
        self.t = tableau

    def par_unite(self, montants: dict[str, float]) -> dict[str, float]:
        """Amounts by branch, per unit it makes; zero for a branch that makes nothing."""
        return {b: montants[b] / c.production if c.production else 0.0 for b, c in self.t.comptes.items()}

    @cached_property
    def coefficients(self) -> Matrice:
        """coefficients[supplier][buyer]: what a buyer needs from a supplier in the country per unit it makes."""
        return {i: self.par_unite(ligne) for i, ligne in self.t.ventes.items()}

    @cached_property
    def besoins(self) -> Matrice:
        """besoins[supplier][buyer]: the same through the whole chain of suppliers, the buyer's own unit included."""
        return inverser({i: {j: (i == j) - a for j, a in ligne.items()} for i, ligne in self.coefficients.items()})

    @cached_property
    def importe_par_unite(self) -> dict[str, float]:
        return self.par_unite({b: sum(m[b] for m in self.t.achats_importes.values()) for b in BRANCHES})

    def effet(self, demande: dict[str, float]) -> Effet:
        """`demande` is addressed to branches in the country, at basic prices."""
        if inconnues := set(demande) - set(BRANCHES):
            raise ValueError(f"unknown branches: {', '.join(sorted(inconnues))}")
        if vides := [b for b, v in demande.items() if v and not self.t.comptes[b].production]:
            raise ValueError(f"branches that make nothing here: {', '.join(vides)}")
        production = {i: sum(self.besoins[i][j] * v for j, v in demande.items()) for i in BRANCHES}
        c = self.t.comptes
        va = self.par_unite({b: x.valeur_ajoutee for b, x in c.items()})
        salaires = self.par_unite({b: x.salaires for b, x in c.items()})
        taxes = self.par_unite({b: self.t.taxes_sur_achats(b) for b in BRANCHES})
        return Effet(
            production,
            {b: va[b] * x for b, x in production.items()},
            {b: salaires[b] * x for b, x in production.items()},
            sum(self.importe_par_unite[b] * x for b, x in production.items()),
            sum(taxes[b] * x for b, x in production.items()),
        )

    def contenu(self, usage: str) -> Contenu:
        """What a whole use of the country is made of, imports bought as such included."""
        e = self.effet({b: v for b, v in self.t.demande[usage].items() if self.t.comptes[b].production})
        direct = sum(self.t.demande_importee[usage].values())
        return Contenu(sum(e.valeur_ajoutee.values()), e.importations + direct, e.taxes + self.t.taxes_sur_demande(usage))

    def fournisseurs(self, branche: str) -> dict[str, float]:
        """What the rest of the country makes, all along the chain, for one unit made by this branch."""
        propre = self.besoins[branche][branche]
        return {i: self.besoins[i][branche] / propre for i in BRANCHES if i != branche}

    def clients(self, branche: str) -> dict[str, float]:
        """Share of this branch's output that ends up, through any chain, in what each branch sells to final users."""
        total = {j: sum(self.t.demande[u][j] for u in USAGES) for j in BRANCHES}
        vendu = {j: self.besoins[branche][j] * total[j] for j in BRANCHES}
        return self._parts(vendu)

    def debouches(self, branche: str) -> dict[str, float]:
        """Share of this branch's output that depends on each final use, directly or through its customers."""
        return self._parts({u: sum(self.besoins[branche][j] * d[j] for j in BRANCHES) for u, d in self.t.demande.items()})

    @staticmethod
    def _parts(montants: dict[str, float]) -> dict[str, float]:
        total = sum(montants.values())
        return {k: v / total if total else 0.0 for k, v in montants.items()}
