"""Set each budget beside the national accounts of the same level and year, and show the gap instead of hiding it.

A country lists its comparisons in `rapprochement.toml`: the sets to read, the institutions whose spending counts, and the
known reasons for the gap. `doubles` takes off what one body pays another when only the source's own total reveals it. The gap itself is always computed. Loans and shares are left out, as they are in the accounts.
"""

import tomllib
from dataclasses import dataclass

from packs.format import Pack
from socle.grand_livre import Jeu, somme

COMPTES = "comptes_nationaux"
FINANCEMENT = {"F4", "F5"}


@dataclass(frozen=True)
class Ligne:
    nom: str
    secteur: str
    annee: int
    budgets: float
    comptes: float
    raisons: list[str]

    @property
    def ecart(self) -> float:
        return self.budgets - self.comptes


def _depenses(jeu: Jeu, dedans: set[str], annee: int, hors: set[str], pack: Pack) -> float:
    return somme(
        x
        for x in jeu.depenses(dedans, annee)
        if x.operation not in FINANCEMENT and (x.programme is None or pack.programmes.lignee(x.programme)[-1] not in hors)
    )


def rapprocher(pack: Pack, contenu: str) -> list[Ligne]:
    """`contenu` is the text of the country's `rapprochement.toml`."""
    lignes = []
    for x in tomllib.loads(contenu)["lignes"]:
        dedans, hors = set(x["dedans"]), set(x.get("hors_budgets", []))
        budgets = sum(_depenses(pack.jeux[j], dedans, x["annee"], hors, pack) for j in x["jeux"]) - x.get("doubles", 0.0)
        comptes = somme(pack.jeux[COMPTES].depenses({x["secteur"]}, x["annee"]))
        lignes.append(Ligne(x["nom"], x["secteur"], x["annee"], budgets, comptes, x["raisons"]))
    return lignes
