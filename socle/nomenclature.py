"""Shared code lists: sectors, functions, operations, and those a country adds, such as its budget missions.

A list is a TOML file. A country's own list is tied to a shared one by a correspondence, so that both can be compared.
"""

import tomllib
from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from pathlib import Path

DOSSIER = Path(__file__).parent / "nomenclatures"


@dataclass(frozen=True)
class Poste:
    nom: str
    parent: str | None = None


@dataclass(frozen=True)
class Nomenclature:
    nom: str
    source: str
    postes: dict[str, Poste]

    def __contains__(self, code: str) -> bool:
        return code in self.postes

    def lignee(self, code: str) -> list[str]:
        """The code, then everything it is part of, from the closest to the widest."""
        lignee = [code]
        while (parent := self.postes[lignee[-1]].parent) is not None:
            lignee.append(parent)
        return lignee

    def niveau(self, code: str) -> int:
        """1 for the widest entries."""
        return len(self.lignee(code))


@dataclass(frozen=True)
class Correspondance:
    """How a list translates into another: for each code, the share that goes to each code of the other list."""

    nom: str
    source: str
    parts: dict[str, dict[str, float]]

    def convertir(self, montants: dict[str, float]) -> dict[str, float]:
        """Refuses a code without a translation rather than losing its amount."""
        if manquants := set(montants) - set(self.parts):
            raise KeyError(f"{self.nom}: no translation for {', '.join(sorted(manquants))}")
        total: dict[str, float] = defaultdict(float)
        for code, montant in montants.items():
            for vers, part in self.parts[code].items():
                total[vers] += montant * part
        return dict(total)


def lire_nomenclature(chemin: Path) -> Nomenclature:
    x = tomllib.loads(chemin.read_text(encoding="utf-8"))
    postes = {c: Poste(**p) for c, p in x["postes"].items()}
    for code in postes:
        vus, suivant = set(), code
        while suivant is not None:
            if suivant in vus:
                raise ValueError(f"{chemin.name}: {code} is part of itself")
            if suivant not in postes:
                raise ValueError(f"{chemin.name}: unknown parent {suivant}")
            vus.add(suivant)
            suivant = postes[suivant].parent
    return Nomenclature(x["nom"], x["source"], postes)


def lire_correspondance(chemin: Path, origine: Nomenclature, cible: Nomenclature) -> Correspondance:
    """`[parts]` gives, for each code, one code of the other list or a table of shares that add up to 1."""
    x = tomllib.loads(chemin.read_text(encoding="utf-8"))
    parts = {c: {v: 1.0} if isinstance(v, str) else v for c, v in x["parts"].items()}
    for code, p in parts.items():
        if code not in origine or (inconnus := set(p) - set(cible.postes)):
            raise ValueError(f"{chemin.name}: unknown code {code if code not in origine else ', '.join(sorted(inconnus))}")
        if min(p.values()) < 0 or abs(sum(p.values()) - 1) > 1e-9:
            raise ValueError(f"{chemin.name}: the shares of {code} do not add up to 1")
    return Correspondance(x["nom"], x["source"], parts)


@cache
def commune(nom: str) -> Nomenclature:
    """One of the lists every country shares: secteurs, fonctions, operations."""
    return lire_nomenclature(DOSSIER / f"{nom}.toml")
