"""Official costings of past changes of rules, which do not enter the weights of the sample: `packs/<code>/foyers/epreuves.toml`."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from modules.regles.cas_types import PACKS


@dataclass(frozen=True)
class Epreuve:
    nom: str
    reformes: tuple[Path, ...]
    quoi: str  # total, gagnants or perdants
    publie: float  # millions of EUR, or thousands of households
    tolerance: float
    source: str
    lien: str
    depuis: tuple[Path, ...] = ()
    note: str = ""


def epreuves(code: str = "fr") -> list[Epreuve]:
    dossier = PACKS / code / "foyers"
    lues = tomllib.loads((dossier / "epreuves.toml").read_text(encoding="utf-8"))["epreuves"]
    chemins = lambda e, cle: tuple(dossier / "epreuves" / f for f in e.get(cle, ()))
    return [Epreuve(**(e | {"reformes": chemins(e, "reformes"), "depuis": chemins(e, "depuis")})) for e in lues]
