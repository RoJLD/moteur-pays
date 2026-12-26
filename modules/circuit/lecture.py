"""What a measure does to debt, which reaction matters most, and who ends up paying."""

from modules.circuit.calage import lire_comportements, lire_reactions
from modules.circuit.economie import lire_economie
from modules.circuit.modele import Comportements, Etat, simuler
from modules.dette_publique.dynamique import Reglages, projeter
from modules.dette_publique.scenarios import base


def prix_du_pib(e: Etat) -> float:
    return e.pib_valeur - e.pib


def dette(code: str, etats: list[Etat]) -> list[tuple[int, float]]:
    """(year, points of GDP added to public debt), with the measure starting in the first projected year."""
    depart, t = base(code)
    n = min(len(etats), len(t.annees))
    prix = [prix_du_pib(e) / 100 for e in etats[:n]]
    # The debt engine takes the balance before any effect on activity, and adds itself the revenue that activity brings.
    solde = tuple((e.solde_public - depart.recettes * e.pib) / 100 for e in etats[:n])
    avec = projeter(
        depart,
        t,
        Reglages(
            solde_an=solde + solde[-1:] * (len(t.annees) - n),
            activite_an=tuple(e.pib / 100 for e in etats[:n]) + (etats[n - 1].pib / 100,) * (len(t.annees) - n),
            prix_an=tuple((1 + p) / (1 + q) - 1 for p, q in zip(prix, [0.0, *prix], strict=False)) + (0.0,) * (len(t.annees) - n),
        ),
    )
    sans = projeter(depart, t, Reglages())
    return [(a.annee, 100 * (a.ratio - b.ratio)) for a, b in zip(avec[:n], sans[:n], strict=True)]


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
