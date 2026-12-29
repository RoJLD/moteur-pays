"""The circuit quarter by quarter: the same equations and the same long run, with speeds read in Mésange's own equations.

The annual circuit has its speeds fitted on what the whole of Mésange finds; this one never sees those results, so they are a
test. Its yearly averages are therefore not those of the annual circuit: it starts more slowly. Amounts are in points of a
year's GDP: a balance of -1 in a quarter is a deficit running at 1 point of GDP a year.
"""

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cache

from modules.circuit.calage import HYPOTHESES, TOLERANCE, lire_comportements, lire_resultat, lire_variantes, rejouer
from modules.circuit.economie import lire_economie
from modules.circuit.modele import Comportements, Economie, Etat, simuler
from modules.dette_publique.controles import Controle, Ligne

PAR_AN = 4
HORIZONS = (0, 1, 2, 5)  # columns of `publie`: the quarter of the change, then the average of these years
ENSEMBLE = ("accelerateur", "part_accelerateur", "vitesse_investissement")
MARGE = 1 / 3  # a choice: every speed a third slower, then a third faster
NEGLIGEABLE = 0.005  # %, below which an effect is called none
RYTHMES = {"central": 1.0, "lent": 1 - MARGE, "rapide": 1 + MARGE}
# Government spending raised for good: what GDP gains for each euro spent, in the first quarter, then over twenty.
MULTIPLICATEURS = ((1, 1.1), (20, 0.5))
SOURCE_MULTIPLICATEURS = "Cléaud, Lemoine et Pionnier, Insee G2013/15, 1980 à 2010"


@dataclass(frozen=True)
class Vitesse:
    cle: str
    nom: str
    valeur: float
    origine: str
    publie: tuple[tuple[float, ...], ...]
    lecture: str


@cache
def lire_vitesses() -> dict[str, Vitesse]:
    brut = tomllib.loads((HYPOTHESES / "circuit_trimestre.toml").read_text(encoding="utf-8"))
    return {k: Vitesse(k, **{**v, "publie": tuple(tuple(x) for x in v["publie"])}) for k, v in brut.items()}


def comportements(rythme: str = "central", changes: dict[str, float] | None = None) -> Comportements:
    """`changes`: long-run reactions of circuit.toml only; its yearly speeds mean nothing here."""
    vitesses = {k: v.valeur for k, v in lire_vitesses().items()}
    if annuelles := set(changes or {}) & set(vitesses):
        raise ValueError(f"yearly speeds, not used quarter by quarter: {', '.join(sorted(annuelles))}")
    # The accelerator is a size, not a speed: it keeps its value at every pace.
    vitesses = {k: v if k == "accelerateur" else min(1.0, v * RYTHMES[rythme]) for k, v in vitesses.items()}
    return replace(lire_comportements(changes), **vitesses)


def simuler_trimestres(eco: Economie, c: Comportements, mesures: dict[str, tuple[float, ...]], annees: int) -> list[Etat]:
    """`mesures`: points of GDP a year, one value per year, as for the annual circuit. Each step is taken on 1 January."""
    return simuler(eco, c, {k: tuple(x for x in v for _ in range(PAR_AN)) for k, v in mesures.items()}, PAR_AN * annees)


def moyennes(serie: Sequence[float]) -> list[float]:
    return [sum(serie[i : i + PAR_AN]) / PAR_AN for i in range(0, len(serie), PAR_AN)]


@dataclass(frozen=True)
class Reperes:
    """Quarters counted from 0, the first one drawn. None: nothing measurable happens, or not within the years drawn."""

    sommet: int | None  # where the effect is largest
    moitie: int | None  # first quarter with half of it
    bascule: int | None  # first quarter where the effect has changed sign


def reperes(serie: Sequence[float]) -> Reperes:
    if max(map(abs, serie), default=0.0) < NEGLIGEABLE:
        return Reperes(None, None, None)
    sommet = max(range(len(serie)), key=lambda i: abs(serie[i]))
    moitie = next(i for i, x in enumerate(serie) if x * serie[sommet] > 0 and abs(x) >= abs(serie[sommet]) / 2)
    debut = next(i for i, x in enumerate(serie) if abs(x) >= NEGLIGEABLE)
    bascule = next((i for i, x in enumerate(serie) if i > debut and x * serie[debut] < 0 and abs(x) >= NEGLIGEABLE), None)
    return Reperes(sommet, moitie, bascule)


def nommer_trimestre(premiere: int, rang: int) -> str:
    return f"{premiere + rang // PAR_AN} T{rang % PAR_AN + 1}"


def raconter(serie: Sequence[float], premiere: int) -> str:
    """The landmarks of an effect in one sentence. `premiere`: the year the series starts."""
    r, t = reperes(serie), lambda i: nommer_trimestre(premiere, i)
    if r.sommet is None:
        return "aucun effet mesurable"
    if r.sommet == len(serie) - 1:
        texte = f"la moitié de l'effet de fin {premiere + r.sommet // PAR_AN} est là en {t(r.moitie)}, et il grandit encore"
    else:
        texte = f"la moitié de l'effet le plus fort est là en {t(r.moitie)}, le plus fort en {t(r.sommet)}"
    return texte + (f" ; l'effet change de sens en {t(r.bascule)}" if r.bascule is not None else "")


# Fitting the speeds


def _lire_horizons(serie: list[float]) -> list[float]:
    annees = moyennes(serie)
    return [annees[h - 1] if h else serie[0] for h in HORIZONS]


def rattrapage(vitesse: float) -> list[float]:
    """Share of the way covered at each horizon when the same part of the gap closes every quarter."""
    return _lire_horizons([1 - (1 - vitesse) ** (t + 1) for t in range(PAR_AN * max(HORIZONS))])


def investissement(accelerateur: float, part: float, vitesse: float) -> list[float]:
    """Firms' investment when activity rises by 1 % for good: the equation of modele.py, alone."""
    niveau, commandes, serie = 0.0, accelerateur, []
    for _ in range(PAR_AN * max(HORIZONS)):
        niveau += vitesse * (1 - niveau) + part * commandes
        commandes *= 1 - part
        serie.append(niveau)
    return _lire_horizons(serie)


def _ecart(trouve: list[float], publie: tuple[float, ...]) -> float:
    """Square gap, each row measured against its own long run, the last column."""
    return sum((x - y / publie[-1]) ** 2 for x, y in zip(trouve, publie, strict=False))


def caler() -> dict[str, float]:
    vitesses, sortie = lire_vitesses(), {}
    for k, v in vitesses.items():
        if v.publie and k not in ENSEMBLE:
            sortie[k] = min((i / 100 for i in range(1, 101)), key=lambda x: sum(_ecart(rattrapage(x), p) for p in v.publie))
    essais = ((a / 20, p / 20, x / 100) for a in range(10, 61) for p in range(1, 21) for x in range(1, 31))
    ligne = vitesses["accelerateur"].publie[0]
    return sortie | dict(zip(ENSEMBLE, min(essais, key=lambda e: _ecart(investissement(*e), ligne)), strict=True))


# What it is worth


def ecarts_publies(code: str) -> dict[str, tuple[int, int, float, int, float]]:
    """{result: (figures, met by quarters, mean gap by quarters, met by the annual circuit, its mean gap)}, over every variant."""
    eco, lignes = lire_economie(code), {}
    for v in lire_variantes():
        public = 1.0 if v.mesure == "investissement" else 0.0
        etats = simuler_trimestres(eco, comportements(), {v.mesure: (1.0,)}, max(v.annees))
        annuel = rejouer(eco, lire_comportements(), v)
        for r in ("pib", "solde_public"):
            par_an = moyennes([lire_resultat(eco, e, r, public) for e in etats])
            lignes.setdefault(r, []).extend(
                (abs(par_an[a - 1] - p), abs(x - p)) for a, p, x in zip(v.annees, v.publie[r], annuel[r], strict=True)
            )
    return {
        r: (
            len(x),
            sum(q <= TOLERANCE for q, _ in x),
            sum(q for q, _ in x) / len(x),
            sum(a <= TOLERANCE for _, a in x),
            sum(a for _, a in x) / len(x),
        )
        for r, x in lignes.items()
    }


def multiplicateur(code: str, trimestres: int) -> float:
    """What GDP gains over these quarters for each euro spent on public services."""
    etats = simuler_trimestres(lire_economie(code), comportements(), {"fonctionnement": (1.0,)}, -(-trimestres // PAR_AN))
    return sum(e.pib for e in etats[:trimestres]) / trimestres


def _texte(x: float) -> str:
    return f"{x:.2f}".replace(".", ",").replace("-", "−")


def controler_trimestres(code: str) -> list[Controle]:
    eco, variantes, soldes = lire_economie(code), [], []
    for v in lire_variantes():
        etats = simuler_trimestres(eco, comportements(), {v.mesure: (1.0,)}, max(v.annees))
        soldes.append(max(abs(sum(e.soldes.values())) for e in etats))
        for r, nom in (("pib", "PIB"), ("solde_public", "solde public")):
            par_an = moyennes([getattr(e, r) for e in etats])
            for a, p in zip(v.annees, v.publie[r], strict=True):
                etat = "ok" if abs(par_an[a - 1] - p) <= TOLERANCE else "echec"
                attendu = f"{_texte(p)} à {_texte(TOLERANCE)} près"
                variantes.append(Ligne(f"{v.titre}, {nom}, année {a}", attendu, _texte(par_an[a - 1]), etat))
    comptes = [Ligne("Chaque trimestre", "soldes de somme nulle", _texte(max(soldes)), "ok" if max(soldes) < 1e-6 else "echec")]
    lignes = []
    for n, p in MULTIPLICATEURS:
        x = multiplicateur(code, n)
        nom = "PIB gagné par euro de dépense publique, " + ("premier trimestre" if n == 1 else f"{n} trimestres cumulés")
        lignes.append(
            Ligne(nom, f"{_texte(p)} à {_texte(TOLERANCE)} près", _texte(x), "ok" if abs(x - p) <= TOLERANCE else "echec")
        )
    return [
        Controle("Ce que l'un paie, un autre le reçoit", comptes, origine="calcul"),
        Controle("Moyennes annuelles face à Mésange, laissées de côté pendant le réglage", variantes, origine="calcul"),
        Controle(f"Face à des données françaises, sans modèle d'ensemble ({SOURCE_MULTIPLICATEURS})", lignes, origine="calcul"),
    ]
