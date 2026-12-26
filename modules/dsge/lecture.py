"""The model against published ones, and beside the circuit."""

import tomllib
from dataclasses import dataclass
from functools import cache

from modules.circuit.calage import HYPOTHESES, TOLERANCE
from modules.dette_publique.controles import Controle, Ligne
from modules.dsge.modele import Annee, Choix, a_long_terme, avec, lire_choix, lire_reactions, simuler


@dataclass(frozen=True)
class Variante:
    cle: str
    titre: str
    url: str
    mesure: str
    annees: tuple[int, ...]  # 0 is the long run
    pib: tuple[float, ...]
    consommation: tuple[float, ...] = ()
    financement: str = "forfait"
    duree: int | None = None


@cache
def lire_variantes() -> tuple[Variante, ...]:
    brut = tomllib.loads((HYPOTHESES / "dsge_variantes.toml").read_text(encoding="utf-8"))
    return tuple(Variante(k, **{x: tuple(y) if isinstance(y, list) else y for x, y in v.items()}) for k, v in brut.items())


def rejouer(code: str, v: Variante, c: Choix | None = None) -> list[Annee]:
    c = avec(c or lire_choix(), financement=v.financement)
    serie = (1.0,) * v.duree + (0.0,) if v.duree else (1.0,)
    etats = simuler(code, c, {v.mesure: serie}, max(v.annees))
    return [etats[a - 1] if a else a_long_terme(code, c, {v.mesure: serie[-1]}) for a in v.annees]


def comparaison(code: str) -> Controle:
    lignes = []
    for v in lire_variantes():
        for a, e, publie in zip(v.annees, rejouer(code, v), v.pib, strict=True):
            quand = f"année {a}" if a else "long terme"
            etat = "ok" if abs(e.pib - publie) <= TOLERANCE else "echec"
            attendu = f"{publie:.2f} à {TOLERANCE:.1f} près".replace(".", ",")
            lignes.append(Ligne(f"{v.titre}, PIB, {quand}", attendu, f"{e.pib:.2f}".replace(".", ","), etat))
    return Controle("Résultats publiés par des modèles de la même famille", lignes, origine="calcul")


def reponse(code: str, marches: list[tuple[str, int, float]], annees: int, c: Choix | None = None) -> list[tuple[float, float]]:
    """(GDP, hours) in % each year. `marches`: (measure, years before it starts, points of GDP), each one a surprise that day."""
    c = c or lire_choix()
    effets = {m: simuler(code, c, {m: (1.0,)}, annees) for m in {m for m, _, _ in marches}}
    somme = lambda t, champ: sum(x * getattr(effets[m][t - an], champ) for m, an, x in marches if t >= an)
    return [(somme(t, "pib"), somme(t, "emploi")) for t in range(annees)]


def sensibilites(code: str, mesure: str, annee: int) -> list[tuple[str, float, float]]:
    """GDP in that year with each choice at either end of its range, the others unchanged; the most telling first."""
    sortie = []
    for r in lire_reactions().values():
        bouts = [simuler(code, lire_choix({r.cle: x}), {mesure: (1.0,)}, annee)[-1].pib for x in r.plage]
        sortie.append((r.nom, *bouts))
    return sorted(sortie, key=lambda x: -abs(x[2] - x[1]))
