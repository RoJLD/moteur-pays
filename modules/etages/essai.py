"""Read a scenario on a level and run it: what the upper level cuts, and how each member stands after."""

import tomllib
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path

from modules.dette_publique.scenarios import RACINE
from modules.etages.etage import Membre, couper, relever, rendre

DOSSIER = RACINE / "scenarios" / "etages"
DEFAUT = DOSSIER / "dotations-moins-10.toml"
CHAMPS = {"nom", "hypothese", "ecrite_le", "etage", "baisse", "hausse", "rendu"}


@dataclass(frozen=True)
class Essai:
    nom: str
    hypothese: str
    etage: str  # a folder of `packs/`, with its `etage.toml`
    baisses: dict[str, float]  # share cut of each kind of transfer handed down
    hausses: dict[str, float] = field(default_factory=dict)  # share added to each kind of payment sent up
    rendu: str | None = None  # the payment through which what the cuts save goes back to the members


def fiche(etage: str) -> dict:
    chemin = RACINE / "packs" / etage / "etage.toml"
    if not chemin.exists():
        raise ValueError(f"no level described in packs/{etage}/etage.toml")
    return tomllib.loads(chemin.read_text(encoding="utf-8"))


def membres(etage: str) -> list[Membre]:
    """The level's own reader gives its members: the layer does not know where accounts come from."""
    lecteur = import_module(fiche(etage)["lecteur"])
    return lecteur.membres(cle_lecteur(lecteur, etage))


def cle_lecteur(lecteur, etage: str) -> str:
    """What a reader is given to find a level: its last folder, or its whole path when the reader serves any pack."""
    return etage if getattr(lecteur, "CHEMIN_ENTIER", False) else Path(etage).name


def lire_essai(chemin: Path, ignores: frozenset[str] | set[str] = frozenset()) -> Essai:
    """`ignores` names settings another reader handles: a chain's own, when the scenario is the top of a chain."""
    x = {k: v for k, v in tomllib.loads(chemin.read_text(encoding="utf-8")).items() if k not in ignores}
    if inconnus := set(x) - CHAMPS:
        raise ValueError(f"{chemin.name}: unknown settings: {', '.join(sorted(inconnus))}")
    if not x.get("hypothese"):
        raise ValueError(f"{chemin.name}: write the hypothesis before running the scenario")
    if inconnus := set(x.get("baisse", {})) - set(fiche(x["etage"])["transferts"]):
        raise ValueError(f"{chemin.name}: the level has no transfer called {', '.join(sorted(inconnus))}")
    if hors := [k for k, v in x.get("baisse", {}).items() if not 0 <= v <= 100]:
        raise ValueError(f"{chemin.name}: a cut is between 0 and 100 %: {', '.join(hors)}")
    if inconnus := set(x.get("hausse", {})) - set(fiche(x["etage"]).get("versements", {})):
        raise ValueError(f"{chemin.name}: the level has no payment called {', '.join(sorted(inconnus))}")
    baisses, hausses = ({k: v / 100 for k, v in x.get(nom, {}).items()} for nom in ("baisse", "hausse"))
    if "rendu" in x and (x["rendu"] not in fiche(x["etage"]).get("versements", {}) or x["rendu"] in hausses):
        raise ValueError(f"{chemin.name}: `rendu` names a payment of the level that the scenario does not raise itself")
    return Essai(x["nom"], x["hypothese"], x["etage"], baisses, hausses, x.get("rendu"))


def hausses(essai: Essai, avant: list[Membre]) -> dict[str, float]:
    """The scenario's own rises, and the fall that hands back what its cuts save."""
    return essai.hausses | (rendre(avant, essai.baisses, essai.rendu) if essai.rendu else {})


def lancer(essai: Essai) -> tuple[list[Membre], list[Membre]]:
    """Each member before and after what the upper level changes."""
    avant = membres(essai.etage)
    plus = hausses(essai, avant)
    return avant, [relever(couper(m, essai.baisses), plus) for m in avant]
