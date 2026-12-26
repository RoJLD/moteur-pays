"""Read a scenario on a common good and run it: who uses how much, who cuts, and when each threshold is crossed."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from modules.biens_communs.reserve import Effort, epuisement, total, trajectoire
from modules.dette_publique.scenarios import RACINE
from modules.monde.commerce import RESTE
from packs.monde import donnees

DOSSIER = RACINE / "scenarios" / "biens_communs"
DEFAUT = DOSSIER / "climat-six-pays.toml"
CHAMPS = {"nom", "hypothese", "ecrite_le", "bien", "pays", "horizon", "effort"}
TOUS = "tous"  # in `[effort.tous]`: every country of the scenario and the rest of the world


@dataclass(frozen=True)
class Essai:
    nom: str
    hypothese: str
    bien: str
    pays: tuple[str, ...]
    horizon: int
    efforts: dict[str, Effort]  # by country, or under the rest of the world's name


@dataclass(frozen=True)
class Lecture:
    annees: tuple[int, ...]
    observee: int  # the last year someone measured
    niveaux: dict[str, float]  # each user's use that year
    sans: dict[str, tuple[float, ...]]  # use held where it is
    avec: dict[str, tuple[float, ...]]  # with the scenario's efforts
    seuils: dict[str, float]  # what is left before each threshold, at the start of the first year

    def dates(self, usages: dict[str, tuple[float, ...]]) -> dict[str, float | None]:
        return {nom: epuisement(reste, self.annees, total(usages)) for nom, reste in self.seuils.items()}


def lire_essai(chemin: Path) -> Essai:
    x = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if inconnus := set(x) - CHAMPS:
        raise ValueError(f"{chemin.name}: unknown settings: {', '.join(sorted(inconnus))}")
    if not x.get("hypothese"):
        raise ValueError(f"{chemin.name}: write the hypothesis before running the scenario")
    if x["bien"] not in donnees.biens_communs():
        raise ValueError(f"{chemin.name}: {x['bien']} is missing from packs/monde/biens_communs.toml")
    if inconnus := set(x["pays"]) - set(donnees.registre()):
        raise ValueError(f"{chemin.name}: countries missing from packs/monde/pays.toml: {', '.join(sorted(inconnus))}")
    efforts = {}
    for qui, e in x.get("effort", {}).items():
        if set(e) != {"des", "baisse_an"} or qui not in {*x["pays"], RESTE, TOUS}:
            raise ValueError(
                f"{chemin.name}: an effort is `[effort.<user>]` with `des` and `baisse_an`, for a user of the scenario"
            )
        if not 0 <= e["baisse_an"] < 100:
            raise ValueError(f"{chemin.name}: {qui} cannot cut {e['baisse_an']} % a year")
        for cible in (*x["pays"], RESTE) if qui == TOUS else (qui,):
            efforts.setdefault(cible, Effort(e["des"], e["baisse_an"] / 100))
    return Essai(x["nom"], x["hypothese"], x["bien"], tuple(x["pays"]), x["horizon"], efforts)


def lancer(essai: Essai) -> Lecture:
    """Everyone's use is held at the last measured year's level, then cut by those who make an effort."""
    fiche = donnees.biens_communs()[essai.bien]
    usages = donnees.usages(essai.bien, list(essai.pays))
    observee = max(usages)
    if manquants := [c for c in (*essai.pays, donnees.MONDE) if c not in usages[observee]]:
        raise ValueError(f"{essai.bien} {observee}: nothing frozen for {', '.join(manquants)}")
    niveaux = {c: usages[observee][c] for c in essai.pays}
    # Whoever is not in the scenario is the rest of the world: what is left of the world's total.
    niveaux[RESTE] = usages[observee][donnees.MONDE] - sum(niveaux.values())
    annees = tuple(range(fiche["depuis"], essai.horizon + 1))
    sans = {c: trajectoire(x, annees) for c, x in niveaux.items()}
    avec = {c: trajectoire(x, annees, essai.efforts.get(c)) for c, x in niveaux.items()}
    return Lecture(annees, observee, niveaux, sans, avec, {nom: s["reste"] for nom, s in fiche["seuils"].items()})
