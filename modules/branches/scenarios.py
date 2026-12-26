"""Read a branch scenario: a demand, dearer imports, a carbon tax, or several at once. Its hypothesis is written before the run."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from modules.branches.prix import Reglages, TaxeCarbone
from socle.branches import BRANCHES

SECTIONS = {"demande", "prix_importations", "taxe_carbone"}


@dataclass(frozen=True)
class Scenario:
    nom: str
    hypothese: str
    pack: str
    annee: int | None = None  # None takes the country's last year
    demande: dict[str, float] = field(default_factory=dict)
    prix_importations: dict[str, float] = field(default_factory=dict)  # relative change, 0.1 for 10 % dearer
    taxe_carbone: TaxeCarbone | None = None
    reglages: Reglages = field(default_factory=Reglages)


def _branches(chemin: Path, section: str, valeurs: dict) -> dict[str, float]:
    if inconnues := set(valeurs) - set(BRANCHES):
        raise ValueError(f"{chemin.name}: unknown branches in {section}: {', '.join(sorted(inconnues))}")
    return {b: float(v) for b, v in valeurs.items()}


def _objet(chemin: Path, section: str, classe: type, valeurs: dict):
    try:
        return classe(**{k: tuple(v) if isinstance(v, list) else v for k, v in valeurs.items()})
    except (TypeError, ValueError) as e:
        raise ValueError(f"{chemin.name}: {section}: {e}") from e


def lire_scenario(chemin: Path) -> Scenario:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if manquants := {"nom", "hypothese", "pack"} - set(fiche):
        raise ValueError(f"{chemin.name}: missing {', '.join(sorted(manquants))}")
    entete = {k: fiche.pop(k) for k in ("nom", "hypothese", "pack", "annee") if k in fiche}
    reglages = _objet(chemin, "reglages", Reglages, fiche.pop("reglages", {}))
    if inconnues := set(fiche) - SECTIONS:
        raise ValueError(f"{chemin.name}: unknown sections: {', '.join(sorted(inconnues))}")
    if not fiche:
        raise ValueError(f"{chemin.name}: nothing to try, add one of {', '.join(sorted(SECTIONS))}")
    return Scenario(
        **entete,
        demande=_branches(chemin, "demande", fiche.get("demande", {})),
        prix_importations=_branches(chemin, "prix_importations", fiche.get("prix_importations", {})),
        taxe_carbone=_objet(chemin, "taxe_carbone", TaxeCarbone, fiche["taxe_carbone"]) if "taxe_carbone" in fiche else None,
        reglages=reglages,
    )
