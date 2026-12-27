"""Who pays for a public service, and what price would balance it.

A service's accounts are a list of posts, each with a role: what users pay, taxes raised for it, grants, running costs,
investment, loans. How a country's own accounts become posts is said in its pack.
"""

from dataclasses import dataclass

RECETTES = ("usagers", "taxe", "subventions", "autres")
DEPENSES = ("exploitation", "personnel", "interets")
CAPITAL = ("investissement", "aides_investissement", "emprunts", "remboursements")
ROLES = (*RECETTES, *DEPENSES, *CAPITAL)


@dataclass(frozen=True)
class Comptes:
    """One year of one service, in euros. Every post is positive, except when a correction exceeds it."""

    code: str
    nom: str
    annee: int
    postes: dict[str, float]

    def __post_init__(self):
        if inconnus := set(self.postes) - set(ROLES):
            raise ValueError(f"{self.code}: unknown posts: {', '.join(sorted(inconnus))}")

    def _somme(self, roles: tuple[str, ...]) -> float:
        return sum(self.postes.get(r, 0.0) for r in roles)

    @property
    def recettes(self) -> float:
        return self._somme(RECETTES)

    @property
    def depenses(self) -> float:
        return self._somme(DEPENSES)

    @property
    def epargne(self) -> float:
        """What a year of running the service leaves, before loans are paid back."""
        return self.recettes - self.depenses

    @property
    def epargne_nette(self) -> float:
        return self.epargne - self.postes.get("remboursements", 0.0)

    @property
    def variation_caisse(self) -> float:
        """What the year adds to the service's money, or takes from it."""
        plus = self._somme(("aides_investissement", "emprunts"))
        return self.epargne_nette + plus - self.postes.get("investissement", 0.0)

    def part(self, role: str) -> float:
        """The share of the running receipts that comes from one origin."""
        return self.postes.get(role, 0.0) / self.recettes if self.recettes else 0.0

    def hausse(self, montant: float, elasticite: float = 0.0) -> float:
        """How much the price must rise, as a share, for users to bring `montant` more a year.

        `elasticite` is how use reacts to the price: -0.2 means that 10 % dearer is about 2 % less used. Costs are taken as
        unchanged when use falls, since most of them are pipes, vehicles and staff.
        """
        usagers = self.postes.get("usagers", 0.0)
        if usagers <= 0:
            raise ValueError(f"{self.code}: users pay nothing")
        if elasticite <= -1:
            raise ValueError("beyond -1, a higher price brings less money")
        if usagers + montant <= 0:
            raise ValueError("this would make the service free, or worse")
        return (1 + montant / usagers) ** (1 / (1 + elasticite)) - 1
