"""The ledger of flows: who pays what to whom, in which year, according to whom.

The same euro appears in several publications: the budget, the social accounts, the national accounts. Each publication is
therefore a set of its own, and amounts are only ever added within one set.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from socle.institutions import Institutions
from socle.nomenclature import commune

NON_PUBLIE = "S1N"  # the source gives the amount but not the other party
ETAPES = {"prevu": "prévu", "vote": "voté", "execute": "exécuté"}


@dataclass(frozen=True)
class Ecriture:
    """One amount from one party to another. A party is an institution's code or a sector's."""

    annee: int
    de: str
    vers: str
    operation: str  # code of the shared list of operations
    montant: float  # millions of the national currency; negative when the source publishes a correction
    fonction: str | None = None  # code of the shared list of functions
    detail: str | None = None  # the source's own words: a tax, a kind of expense
    programme: str | None = None  # code of the payer's own list of programmes

    @property
    def cle(self) -> tuple:
        return self.annee, self.de, self.vers, self.operation, self.fonction, self.detail, self.programme


@dataclass(frozen=True)
class Jeu:
    """One publication's flows, all counted the same way."""

    nom: str
    source: str
    etape: str
    ecritures: list[Ecriture] = field(default_factory=list)

    @property
    def annees(self) -> list[int]:
        return sorted({x.annee for x in self.ecritures})

    def filtrer(self, garder: Callable[[Ecriture], bool]) -> "Jeu":
        return Jeu(self.nom, self.source, self.etape, [x for x in self.ecritures if garder(x)])

    def recettes(self, entites: set[str], annee: int) -> list[Ecriture]:
        """What comes in from outside: flows between the given entities cancel out."""
        return [x for x in self.ecritures if x.annee == annee and x.vers in entites and x.de not in entites]

    def depenses(self, entites: set[str], annee: int) -> list[Ecriture]:
        return [x for x in self.ecritures if x.annee == annee and x.de in entites and x.vers not in entites]

    def solde(self, entites: set[str], annee: int) -> float:
        return somme(self.recettes(entites, annee)) - somme(self.depenses(entites, annee))

    def erreurs(self, institutions: Institutions | None = None) -> list[str]:
        """What cannot be right in the entries themselves."""
        e = [] if self.etape in ETAPES else [f"{self.nom} : étape inconnue, {self.etape}"]
        acteurs = institutions.acteurs if institutions else {}
        secteurs, operations, fonctions = commune("secteurs"), commune("operations"), commune("fonctions")
        vues = set()
        for x in self.ecritures:
            ou = f"{self.nom}, {x.annee}, {x.de} vers {x.vers}, {x.operation}"
            e += [f"{ou} : {p} n'est pas déclaré" for p in (x.de, x.vers) if p not in secteurs and p not in acteurs]
            if x.operation not in operations:
                e.append(f"{ou} : opération inconnue")
            if x.fonction is not None and x.fonction not in fonctions:
                e.append(f"{ou} : fonction inconnue, {x.fonction}")
            if x.de == x.vers:
                e.append(f"{ou} : paiement à soi-même")
            if x.cle in vues:
                e.append(f"{ou} : écrit deux fois")
            vues.add(x.cle)
        return e


def somme(ecritures: Iterable[Ecriture]) -> float:
    return sum(x.montant for x in ecritures)


def par(ecritures: Iterable[Ecriture], critere: str) -> dict[str | None, float]:
    """Totals by a field of the entries, the largest first."""
    total: dict[str | None, float] = defaultdict(float)
    for x in ecritures:
        total[getattr(x, critere)] += x.montant
    return dict(sorted(total.items(), key=lambda kv: -kv[1]))
