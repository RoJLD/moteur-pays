"""What hiring and leaving do to a State's posts and to its payroll, this year and the next.

A post is counted for the share of the year it is filled: someone hired in September weighs four twelfths this year and one the
next. That is why a hiring plan always costs more the year after the one that votes it.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from socle.grand_livre import Ecriture

SALAIRES = "D1"  # pay and employers' contributions, in the shared list of operations


@dataclass(frozen=True)
class Mouvement:
    """People who come and go on the first day of a month."""

    mois: int
    entrees: float = 0.0
    sorties: float = 0.0

    def __post_init__(self):
        if not 1 <= self.mois <= 12:
            raise ValueError(f"Le mois va de 1 à 12 : {self.mois}")
        if self.entrees < 0 or self.sorties < 0:
            raise ValueError("Les entrées et les sorties se comptent en nombres positifs")

    @property
    def part(self) -> float:
        return (13 - self.mois) / 12


@dataclass(frozen=True)
class Effet:
    postes: float  # people more or fewer at the end of the year
    emplois: float  # the same, weighed by the time worked this year
    report: float  # what is left for the next year
    cout: float  # millions, this year
    cout_reporte: float  # millions more the next year


def effet(mouvements: Iterable[Mouvement], cout_entrant: float, cout_sortant: float | None = None) -> Effet:
    """Costs are for a full year and one person, in money units. Who leaves often costs more than who comes: give both."""
    sortant = cout_entrant if cout_sortant is None else cout_sortant
    postes = emplois = cout = annuel = 0.0
    for m in mouvements:
        solde, prix = m.entrees - m.sorties, m.entrees * cout_entrant - m.sorties * sortant
        postes, emplois = postes + solde, emplois + solde * m.part
        annuel, cout = annuel + prix, cout + prix * m.part
    return Effet(postes, emplois, postes - emplois, cout / 1e6, (annuel - cout) / 1e6)


def mois_moyen(postes: float, emplois: float) -> float:
    """The month when a plan's hires come on average, from the two figures a budget publishes."""
    if not postes:
        raise ValueError("Aucun poste créé ni supprimé")
    return 13 - 12 * emplois / postes


def reste_sous_le_plafond(plafond: float, occupes: float, e: Effet) -> float:
    """What is left under the ceiling this year; negative when the plan goes over it."""
    return plafond - occupes - e.emplois


def ecritures(annee: int, employeur: str, agents: str, e: Effet, detail: str = "") -> list[Ecriture]:
    """The plan in the shared ledger, this year and the next, as changes to what is paid."""
    montants = {annee: e.cout, annee + 1: e.cout + e.cout_reporte}
    return [Ecriture(a, employeur, agents, SALAIRES, m, detail=detail or None) for a, m in montants.items()]
