"""Read a world scenario and run it: the countries of a file, their shocks, linked or not."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from modules.dette_publique.dynamique import Reglages
from modules.dette_publique.scenarios import RACINE, base, multiplicateurs
from modules.monde.boucle import Monde, relier
from modules.monde.commerce import Matrice
from modules.monde.pays import PaysReduit
from packs.monde import donnees

DEFAUT = RACINE / "scenarios" / "monde" / "relance-allemande.toml"
CHAMPS = {"nom", "hypothese", "ecrite_le", "pays", "annee_commerce", "choc", "reference", "hypotheses", "ajout"}


@dataclass(frozen=True)
class Reference:
    pays: str
    annees: tuple[int, ...]
    bas: float
    haut: float
    repere: float
    source: str
    url: str


@dataclass(frozen=True)
class Essai:
    nom: str
    hypothese: str
    pays: tuple[str, ...]
    annee_commerce: int
    chocs: dict[str, dict[int, float]]  # chocs[country][year], primary balance in points of GDP
    reference: Reference | None = None
    hypotheses: dict[str, float] = field(default_factory=dict)  # values that replace those of hypotheses/monde.toml
    ajout: str | None = None  # a country outside `pays`, which one check adds to see that nothing else has to change


def hypotheses() -> dict:
    return tomllib.loads((RACINE / "hypotheses" / "monde.toml").read_text(encoding="utf-8"))


def lire_essai(chemin: Path) -> Essai:
    x = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if inconnus := set(x) - CHAMPS:
        raise ValueError(f"{chemin.name}: unknown settings: {', '.join(sorted(inconnus))}")
    if not x.get("hypothese"):
        raise ValueError(f"{chemin.name}: write the hypothesis before running the scenario")
    if inconnus := (set(x["pays"]) | set(x.get("choc", {})) | {x.get("ajout", x["pays"][0])}) - set(donnees.registre()):
        raise ValueError(f"{chemin.name}: countries missing from packs/monde/pays.toml: {', '.join(sorted(inconnus))}")
    if inconnus := set(x.get("hypotheses", {})) - set(hypotheses()):
        raise ValueError(f"{chemin.name}: unknown hypotheses: {', '.join(sorted(inconnus))}")
    chocs = {}
    for code, choc in x.get("choc", {}).items():
        if set(choc) != {"solde_an"} or code not in x["pays"]:
            raise ValueError(f"{chemin.name}: a shock is `[choc.<country>.solde_an]`, for a country of `pays`")
        chocs[code] = {int(a): v for a, v in choc["solde_an"].items()}
    r = x.get("reference")
    reference = Reference(r["pays"], tuple(r["annees"]), r["bas"], r["haut"], r["repere"], r["source"], r["url"]) if r else None
    return Essai(
        x["nom"], x["hypothese"], tuple(x["pays"]), x["annee_commerce"], chocs, reference, x.get("hypotheses", {}), x.get("ajout")
    )


def construire(essai: Essai, multiplicateur: float) -> tuple[dict[str, PaysReduit], tuple[int, ...]]:
    """One reduced country per code, all on the same years."""
    elasticite = essai.hypotheses.get("elasticite_importations", hypotheses()["elasticite_importations"]["valeur"])
    pays, calendriers = {}, {}
    for code in essai.pays:
        depart, t = base(code)
        calendriers[code] = t.annees
        choc = essai.chocs.get(code, {})
        if hors := set(choc) - set(t.annees):
            raise ValueError(f"{code}: no projection for {', '.join(map(str, sorted(hors)))}")
        reglages = Reglages(solde_an=tuple(choc.get(a, 0.0) / 100 for a in t.annees)) if choc else Reglages()
        ouverture = donnees.ouverture(code, essai.annee_commerce)
        pays[code] = PaysReduit(depart, t, reglages, multiplicateur, ouverture, elasticite)
    if len(set(calendriers.values())) > 1:
        detail = ", ".join(f"{c} {a[0]} à {a[-1]}" for c, a in calendriers.items())
        raise ValueError(f"the countries are not projected over the same years: {detail}")
    return pays, next(iter(calendriers.values()))


def lancer(essai: Essai, liens: bool = True, multiplicateur: float | None = None) -> tuple[Monde, tuple[int, ...], Matrice]:
    m = multiplicateurs()["central"]["valeur"] if multiplicateur is None else multiplicateur
    pays, annees = construire(essai, m)
    matrice = donnees.matrice(list(essai.pays), essai.annee_commerce)
    return relier(pays, matrice, len(annees), liens), annees, matrice
