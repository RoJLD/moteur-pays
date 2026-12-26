"""Reads the projection: what each generation still receives and pays, who bears each way out, and how it stands beside published work."""

import tomllib
from dataclasses import dataclass
from functools import cache

from modules.generations.modele import (
    AGES,
    DEPART,
    DEPENSES,
    FIN,
    HYPOTHESES,
    LEVIERS,
    RECETTES,
    Choix,
    Projection,
    lire_choix,
    lire_population,
    lire_reactions,
    projeter,
)

NAISSANCES = (1950, 1960, 1970, 1980, 1990, 2000, 2010, 2020, 2030, 2040)
MAXIMUM = {"age": 15.0, "pensions": 90.0, "nouvelles_pensions": 90.0}  # beyond, the lever makes no sense
POINTS_MAXIMUM = 8.0


def compte(p: Projection, naissance: int, depuis: int = DEPART + 1) -> dict[str, float]:
    """{item: euros} for one person alive in `depuis` (or born later), until death: received above zero, paid below.

    Each year is brought back to 2025 by the rise in productivity: an amount counts for what it weighs beside the wages of its time.
    After 2070, every age keeps what it receives, pays and risks in 2070.
    """
    age, annee = max(0, depuis - naissance), max(depuis, naissance)
    vivant, sortie = 1.0, dict.fromkeys(DEPENSES + RECETTES, 0.0)
    for a in AGES[age:]:
        i = min(annee, FIN) - DEPART
        for k in DEPENSES:
            sortie[k] += vivant * p.recu[k][i][a] / p.prod[i]
        for k in RECETTES:
            sortie[k] -= vivant * p.paye[k][i][a] / p.prod[i]
        vivant *= p.survie[i][a]
        annee += 1
    return sortie


def net(p: Projection, naissance: int) -> float:
    return sum(compte(p, naissance).values())


def salaires(p: Projection, naissance: int, depuis: int = DEPART + 1) -> float:
    """What work earns over the same years, counted the same way. It is not in `compte`: nobody gives it."""
    age, annee = max(0, depuis - naissance), max(depuis, naissance)
    vivant, total = 1.0, 0.0
    for a in AGES[age:]:
        i = min(annee, FIN) - DEPART
        total += vivant * p.salaires[i][a] / p.prod[i]
        vivant *= p.survie[i][a]
        annee += 1
    return total


def selon_la_naissance(pays: str, ajouts: dict[str, tuple[float, ...]]) -> tuple[dict[int, float], float]:
    """({year of birth: euros won or lost over the rest of life}, points of debt in 2070) for amounts in points of GDP.

    `ajouts`: {item: amounts from 2025 on, the last one holding on}. A measure that costs money leaves a debt that no one repays here.
    """
    c = lire_choix()
    sans, avec = projeter(pays, c), projeter(pays, c, ajouts=tuple(sorted(ajouts.items())))
    return {b: net(avec, b) - net(sans, b) for b in NAISSANCES}, avec[FIN].dette - sans[FIN].dette


def par_age(pays: str, p: Projection, annee: int) -> dict[str, float]:
    """What the under 25, the 25 to 59 and the over 60 receive net of what they pay, per head, in % of GDP per head."""
    i, n = annee - DEPART, lire_population(pays)["central"][annee - DEPART]
    total = [sum(p.recu[k][i][a] for k in DEPENSES) - sum(p.paye[k][i][a] for k in RECETTES) for a in AGES]
    pib = 100 * sum(p.recu["commun"][i][a] * n[a] for a in AGES) / p[annee].depenses["commun"]  # euros
    tete = pib / sum(n)
    tranches = {"moins de 25 ans": (0, 25), "de 25 à 59 ans": (25, 60), "60 ans et plus": (60, 106)}
    return {
        nom: 100 * sum(total[a] * n[a] for a in range(*bornes)) / sum(n[a] for a in range(*bornes)) / tete
        for nom, bornes in tranches.items()
    }


@dataclass(frozen=True)
class Issue:
    """One lever, alone, large enough to bring the debt of 2070 to the target."""

    levier: str
    montant: float | None  # None: even at its largest it is not enough
    projection: Projection | None
    effets: dict[int, float]  # year of birth -> euros won or lost over the rest of life
    gains: dict[int, float]  # year of birth -> euros earned by working longer


def issues(pays: str, c: Choix, cible: float, population: str = "central") -> list[Issue]:
    sans = projeter(pays, c, population)
    reference = {b: net(sans, b) for b in NAISSANCES}
    sortie = []
    for levier in LEVIERS:
        x = regler(pays, c, levier, cible, population)
        if x is None:
            sortie.append(Issue(levier, None, None, {}, {}))
            continue
        p = projeter(pays, c, population, ((levier, x),))
        gains = {b: salaires(p, b) - salaires(sans, b) for b in NAISSANCES}
        sortie.append(Issue(levier, x, p, {b: net(p, b) - reference[b] for b in NAISSANCES}, gains))
    return sortie


def regler(pays: str, c: Choix, levier: str, cible: float, population: str = "central") -> float | None:
    """How much of one lever brings the debt of 2070 to `cible`. Halving: the debt always falls when a lever rises."""

    def dette(x: float) -> float:
        return projeter(pays, c, population, ((levier, x),))[FIN].dette

    bas, haut = 0.0, MAXIMUM.get(levier, POINTS_MAXIMUM)
    if projeter(pays, c, population)[FIN].dette <= cible:
        return 0.0
    if dette(haut) > cible:
        return None
    for _ in range(14):
        milieu = (bas + haut) / 2
        bas, haut = (milieu, haut) if dette(milieu) > cible else (bas, milieu)
    return (bas + haut) / 2


def sensibilites(pays: str, population: str = "central") -> list[tuple[str, float, float, float, float]]:
    """(name, pensions and debt of 2070 at each end of the range), the widest first. Choices that move nothing alone are left out."""
    sortie = []
    for k, r in lire_reactions().items():
        a, b = (projeter(pays, lire_choix({k: x}), population)[FIN] for x in r.plage)
        if abs(a.dette - b.dette) < 0.5:
            continue
        sortie.append((r.nom, a.depenses["retraites"], b.depenses["retraites"], a.dette, b.dette))
    return sorted(sortie, key=lambda x: -abs(x[4] - x[3]))


@dataclass(frozen=True)
class Controle:
    nom: str
    publie: float
    obtenu: float
    tolerance: float
    unite: str
    source: str
    cale: bool  # a choice was fitted on it: finding it again proves nothing

    @property
    def tenu(self) -> bool:
        return abs(self.obtenu - self.publie) <= self.tolerance + 1e-9


@cache
def _publies() -> dict:
    return tomllib.loads((HYPOTHESES / "generations_publies.toml").read_text(encoding="utf-8"))


def controles(pays: str = "fr") -> list[Controle]:
    brut, centre = _publies(), projeter(pays, lire_choix())
    sortie = []
    for x in brut["niveaux"]:
        p = projeter(pays, lire_choix(x.get("choix")), x.get("population", "central"))
        sortie.append(_controle(x, _lire(p, x["mesure"], x["annee"]), brut["sources"]))
    for x in brut["ecarts"]:
        leviers = tuple((k, v * (lire_choix().annee_legale if k == "age" else 1)) for k, v in x.get("leviers", {}).items())
        p = projeter(pays, lire_choix(x.get("choix")), x.get("population", "central"), leviers)
        ecart = _lire(p, x["mesure"], x["annee"]) - _lire(centre, x["mesure"], x["annee"])
        sortie.append(_controle(x, ecart * x.get("echelle", 1.0), brut["sources"]))
    for nom, valeur in par_age(pays, centre, DEPART).items():
        x = brut["par_age"][nom]
        sortie.append(
            _controle({"nom": f"Reçu moins payé, {nom}", "unite": "% du PIB par habitant", **x}, valeur, brut["sources"])
        )
    return sortie


def _controle(x: dict, obtenu: float, sources: dict) -> Controle:
    return Controle(x["nom"], x["publie"], obtenu, x["tolerance"], x["unite"], sources[x["source"]], x.get("cale", False))


def _lire(p: Projection, mesure: str, annee: int) -> float:
    a, depart = p[annee], p[DEPART]
    if mesure in DEPENSES:
        return a.depenses[mesure]
    return {
        "dette": a.dette,
        "deficit": -a.solde,
        "solde_primaire": a.solde_primaire,
        "pib": 100 * (a.pib / depart.pib - 1),
        "actifs": 100 * (a.actifs / depart.actifs - 1),
        "nb_retraites": 100 * (a.retraites / depart.retraites - 1),
        "pension_relative": 54.6 * a.pension_relative,
    }[mesure]
