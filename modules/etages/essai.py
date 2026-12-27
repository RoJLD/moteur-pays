"""Read a scenario on a level and run it: what the upper level cuts, and how each member stands after."""

import tomllib
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path

from modules.dette_publique.scenarios import RACINE
from modules.etages.etage import Membre, couper

DOSSIER = RACINE / "scenarios" / "etages"
DEFAUT = DOSSIER / "dotations-moins-10.toml"
CHAMPS = {"nom", "hypothese", "ecrite_le", "etage", "baisse"}


@dataclass(frozen=True)
class Essai:
    nom: str
    hypothese: str
    etage: str  # a folder of `packs/`, with its `etage.toml`
    baisses: dict[str, float]  # share cut of each kind of transfer


def fiche(etage: str) -> dict:
    chemin = RACINE / "packs" / etage / "etage.toml"
    if not chemin.exists():
        raise ValueError(f"no level described in packs/{etage}/etage.toml")
    return tomllib.loads(chemin.read_text(encoding="utf-8"))


def membres(etage: str) -> list[Membre]:
    """The level's own reader gives its members: the layer does not know where accounts come from."""
    return import_module(fiche(etage)["lecteur"]).membres(Path(etage).name)


def lire_essai(chemin: Path) -> Essai:
    x = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if inconnus := set(x) - CHAMPS:
        raise ValueError(f"{chemin.name}: unknown settings: {', '.join(sorted(inconnus))}")
    if not x.get("hypothese"):
        raise ValueError(f"{chemin.name}: write the hypothesis before running the scenario")
    if inconnus := set(x.get("baisse", {})) - set(fiche(x["etage"])["transferts"]):
        raise ValueError(f"{chemin.name}: the level has no transfer called {', '.join(sorted(inconnus))}")
    if hors := [k for k, v in x.get("baisse", {}).items() if not 0 <= v <= 100]:
        raise ValueError(f"{chemin.name}: a cut is between 0 and 100 %: {', '.join(hors)}")
    return Essai(x["nom"], x["hypothese"], x["etage"], {k: v / 100 for k, v in x.get("baisse", {}).items()})


def lancer(essai: Essai) -> tuple[list[Membre], list[Membre]]:
    """Each member before and after the cuts."""
    avant = membres(essai.etage)
    return avant, [couper(m, essai.baisses) for m in avant]
