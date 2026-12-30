"""Reads how the circuit reacts, fits its speeds on published variants, and compares it with the variants left aside."""

import tomllib
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

from modules.circuit.economie import lire_economie
from modules.circuit.modele import Comportements, Economie, Etat, simuler

HYPOTHESES = Path(__file__).parents[2] / "hypotheses"
RESULTATS = ("pib", "consommation", "investissement_total", "exportations", "importations", "prix_consommation", "solde_public")
TOLERANCE = 0.3  # points, on GDP and on the public balance


@dataclass(frozen=True)
class Reaction:
    cle: str
    nom: str
    valeur: float
    plage: tuple[float, float]
    origine: str
    source: str = ""


@dataclass(frozen=True)
class Variante:
    cle: str
    titre: str
    url: str
    mesures: dict[str, float]  # points of GDP
    usage: str
    annees: tuple[int, ...]
    publie: dict[str, tuple[float, ...]]


@cache
def lire_reactions() -> dict[str, Reaction]:
    brut = tomllib.loads((HYPOTHESES / "circuit.toml").read_text(encoding="utf-8"))
    return {k: Reaction(k, **{**v, "plage": tuple(v["plage"])}) for k, v in brut.items()}


def lire_comportements(changes: dict[str, float] | None = None) -> Comportements:
    valeurs = {k: r.valeur for k, r in lire_reactions().items()}
    if inconnus := set(changes or {}) - set(valeurs):
        raise ValueError(f"unknown reactions: {', '.join(sorted(inconnus))}, choose among {', '.join(valeurs)}")
    return Comportements(**valeurs | (changes or {}))


@cache
def lire_variantes() -> tuple[Variante, ...]:
    brut = tomllib.loads((HYPOTHESES / "circuit_variantes.toml").read_text(encoding="utf-8"))
    return tuple(
        Variante(
            cle,
            v["titre"],
            v["url"],
            v.get("mesures") or {v["mesure"]: 1.0},
            v["usage"],
            tuple(v["annees"]),
            {r: tuple(v[r]) for r in RESULTATS if r in v},
        )
        for cle, v in brut.items()
    )


def lire_resultat(eco: Economie, etat: Etat, resultat: str, investissement_public: float = 0.0) -> float:
    if resultat != "investissement_total":
        return getattr(etat, resultat)
    prive = eco.uses["logement"] * etat.logement + eco.uses["entreprises"] * etat.investissement
    return (prive + investissement_public) / (eco.uses["logement"] + eco.uses["entreprises"] + eco.uses["equipement"])


def rejouer(eco: Economie, c: Comportements, v: Variante) -> dict[str, tuple[float, ...]]:
    annees = simuler(eco, c, {m: (x,) for m, x in v.mesures.items()}, max(v.annees))
    public = v.mesures.get("investissement", 0.0)
    return {r: tuple(lire_resultat(eco, annees[a - 1], r, public) for a in v.annees) for r in v.publie}


def ecart(eco: Economie, c: Comportements, variantes: tuple[Variante, ...]) -> float:
    """Mean square gap, each result measured against its own largest published value so that none drowns the others."""
    carres = []
    for v in variantes:
        try:
            trouve = rejouer(eco, c, v)
        except RuntimeError:
            return float("inf")
        for r, publie in v.publie.items():
            taille = max(abs(x) for x in publie)
            carres += [((x - y) / taille) ** 2 for x, y in zip(trouve[r], publie, strict=True)]
    return sum(carres) / len(carres)


def caler(code: str = "fr", depart: Comportements | None = None) -> tuple[Comportements, float]:
    """Moves one fitted reaction at a time, within its published range, as long as the gap shrinks."""
    eco, c = lire_economie(code), depart or lire_comportements()
    variantes = tuple(v for v in lire_variantes() if v.usage == "calage")
    a_caler = [r for r in lire_reactions().values() if r.origine == "calée"]
    meilleur, pas = ecart(eco, c, variantes), 0.25
    while pas > 0.005:
        mieux = False
        for r in a_caler:
            bas, haut = r.plage
            for sens in (1, -1):
                valeur = min(haut, max(bas, getattr(c, r.cle) + sens * pas * (haut - bas)))
                essai = replace(c, **{r.cle: valeur})
                if (e := ecart(eco, essai, variantes)) < meilleur - 1e-9:
                    c, meilleur, mieux = essai, e, True
        if not mieux:
            pas /= 2
    return c, meilleur
