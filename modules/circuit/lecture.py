"""What a measure does to debt, which reaction matters most, and who ends up paying."""

from modules.circuit.boucle import boucler
from modules.circuit.calage import lire_comportements, lire_reactions
from modules.circuit.economie import lire_economie
from modules.circuit.modele import Comportements, Etat, simuler


def dette(code: str, etats: list[Etat]) -> list[tuple[int, float]]:
    """(year, points of GDP added to public debt), with the measure starting in the first projected year and rates answering."""
    return [(r.annee, r.dette) for r in boucler(code, etats)]


def sensibilites(code: str, mesure: str, annee: int) -> list[tuple[str, float, float]]:
    """GDP in that year with each reaction at either end of its range, the others unchanged; the most telling first."""
    eco, sortie = lire_economie(code), []
    for r in lire_reactions().values():
        bouts = [simuler(eco, lire_comportements({r.cle: x}), {mesure: (1.0,)}, annee)[-1].pib for x in r.plage]
        sortie.append((r.nom, *bouts))
    return sorted(sortie, key=lambda x: -abs(x[2] - x[1]))


def courbe(code: str, mesure: str, annees: int, c: Comportements | None = None) -> tuple[float, ...]:
    """GDP lost each year, in %, by a permanent improvement of the balance by 1 point: the format of hypotheses/etudes.toml."""
    return tuple(e.pib for e in simuler(lire_economie(code), c or lire_comportements(), {mesure: (1.0,)}, annees))
