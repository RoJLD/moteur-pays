"""A recovery plan: several measures, each with its amount and calendar, read under one school of thought.

A measure of P points spread over n years adds P/n each year. Each of these steps then acts on GDP by its age: what the
study says one year after, two years after, and so on. The steps add up, which leaves out that a large plan may cost more
than several small ones.
"""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from modules.dette_publique.dynamique import Annee, Depart, Reglages, Trajectoire, projeter
from modules.dette_publique.scenarios import base, charger_pack
from modules.plans.hypotheses import RACINE, Ecole, interpoler, leviers, revue
from packs.structure import structure

SERIES = ("taux_an", "croissance_an", "prix_an", "emprunts_an", "activite_an")


@dataclass(frozen=True)
class Mesure:
    levier: str
    montant: float  # points of GDP, or years for the retirement age; positive improves the balance
    debut: int
    annees: int = 1  # years to reach the full amount
    fin: int | None = None  # last year of a temporary measure

    def __post_init__(self):
        if self.levier not in leviers():
            raise ValueError(f"unknown measure « {self.levier} », choose among {', '.join(leviers())}")
        if self.annees < 1:
            raise ValueError("a measure takes at least one year")
        if self.fin is not None and self.fin < self.debut + self.annees - 1:
            raise ValueError("a temporary measure must reach its full amount before it ends")

    def marches(self) -> list[tuple[int, float]]:
        """(year, amount added that year)."""
        montee = [(self.debut + i, self.montant / self.annees) for i in range(self.annees)]
        return montee + ([(self.fin + 1, -self.montant)] if self.fin is not None else [])


@dataclass(frozen=True)
class Plan:
    nom: str
    hypothese: str
    mesures: tuple[Mesure, ...] = ()
    pays: str = "fr"
    ordre: int = 99


@dataclass(frozen=True)
class Monde:
    """What happens whatever the plan: by year and as fractions, beyond the country's calibration."""

    code: str = "calme"
    nom: str = "Rien d'imprévu"
    description: str = ""
    ordre: int = 0
    series: dict[str, dict[int, float]] = field(default_factory=dict)
    repercussion_prix: float | None = None  # None keeps the review's central value


CALME = Monde()


def _lire(chemin: Path, connus: set[str], requis: set[str]) -> dict:
    f = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if inconnus := set(f) - connus - requis:
        raise ValueError(f"{chemin.name}: unknown settings: {', '.join(sorted(inconnus))}")
    if absents := {x for x in requis if not f.get(x)}:
        raise ValueError(f"{chemin.name}: needed: {', '.join(sorted(absents))}")
    return f


def lire_plan(chemin: Path) -> Plan:
    """A plan file. Its hypothesis is written before the run."""
    f = _lire(chemin, {"mesures", "pays", "ordre"}, {"nom", "hypothese", "ecrite_le"})
    return Plan(
        f["nom"], f["hypothese"], tuple(Mesure(**m) for m in f.get("mesures", [])), f.get("pays", "fr"), f.get("ordre", 99)
    )


def lire_monde(chemin: Path) -> Monde:
    f = _lire(chemin, {"series", "repercussion_prix", "ordre"}, {"nom", "description"})
    series = f.get("series", {})
    if inconnus := set(series) - set(SERIES):
        raise ValueError(f"{chemin.name}: unknown series: {', '.join(sorted(inconnus))}")
    return Monde(
        chemin.stem, f["nom"], f["description"], f.get("ordre", 99),
        {k: {int(a): v / 100 for a, v in x.items()} for k, x in series.items()},
        f["repercussion_prix"] / 100 if "repercussion_prix" in f else None,
    )  # fmt: skip


def plans() -> dict[str, Plan]:
    lus = {c.stem: lire_plan(c) for c in (RACINE / "plans").glob("*.toml")}
    return dict(sorted(lus.items(), key=lambda x: x[1].ordre))


def mondes() -> dict[str, Monde]:
    lus = [CALME, *(lire_monde(c) for c in (RACINE / "hypotheses" / "mondes").glob("*.toml"))]
    return {m.code: m for m in sorted(lus, key=lambda m: m.ordre)}


def assiettes(pays: str) -> dict[str, float]:
    """What each measure bears on, in points of GDP of the last year known: a cut cannot exceed it."""
    s, apu = structure(pays), charger_pack(pays).charger().apu
    natures, fonctions, impots = s.natures(), s.depenses(), s.impots()
    a = max(set(natures) & set(fonctions) & set(impots) & set(apu))
    total = {
        "natures": lambda c: natures[a]["_T"][c],
        "fonctions": lambda c: fonctions[a].get(c, 0.0),
        "impots": lambda c: impots[a].get(c, 0.0),
    }
    return {
        nom: 100 * sum(total[t](c) for t, codes in x["assiette"].items() for c in codes) / apu[a].pib
        for nom, x in leviers().items()
        if "assiette" in x
    }


def vieillissement(pays: str, lecture: str, annees: tuple[int, ...]) -> dict[str, list[float]]:
    """Spending added since 2025, in points of GDP, by item. `aucun` leaves ageing out."""
    if lecture == "aucun":
        return {}
    fiche = charger_pack(pays).toml("vieillissement.toml")
    if lecture not in fiche:
        raise ValueError(f"unknown reading of ageing « {lecture} », choose among aucun, {', '.join(fiche)}")
    f = fiche[lecture]
    postes = f["postes"] if "postes" in f else fiche[f["reprend"]]["postes"]
    sortie = {}
    for nom, points in postes.items():
        x = tuple(int(a) for a in points)
        sortie[nom] = [interpoler(x, tuple(points.values()), a) for a in annees]
    if poste := f.get("mecanique"):
        s, apu = structure(pays), charger_pack(pays).charger().apu
        fonctions, dependance = s.depenses(), s.dependance()
        a = max(set(fonctions) & set(apu))
        part = 100 * fonctions[a]["GF1002"] / apu[a].pib
        sortie[poste] = [part * (dependance[x] - dependance[2025]) / dependance[a] for x in annees]
    return sortie


def activite_par_levier(plan: Plan, ecole: Ecole, annees: tuple[int, ...]) -> dict[str, list[float]]:
    """{measure: what it does to GDP each year, as a fraction}."""
    sortie: dict[str, list[float]] = {}
    for m in plan.mesures:
        serie = sortie.setdefault(m.levier, [0.0] * len(annees))
        for debut, pas in m.marches():
            for i, annee in enumerate(annees):
                if annee >= debut:
                    n = annee - debut + 1
                    pib = interpoler(ecole.age.annees, ecole.age.pib, n) if m.levier == "age" else -ecole.leviers[m.levier].a(n)
                    serie[i] += pas * pib / 100
    return sortie


def effets(plan: Plan, ecole: Ecole, depart: Depart, annees: tuple[int, ...]) -> tuple[list[float], list[float]]:
    """The plan's own effect each year: (balance before any effect on activity, GDP), both as fractions."""
    solde, activite = [0.0] * len(annees), [0.0] * len(annees)
    for m in plan.mesures:
        for debut, pas in m.marches():
            for i, annee in enumerate(annees):
                n = annee - debut + 1
                if n < 1:
                    continue
                if m.levier == "age":
                    pib = interpoler(ecole.age.annees, ecole.age.pib, n)
                    # The study's balance already counts what the extra activity brings in; the model adds that itself.
                    propre = interpoler(ecole.age.annees, ecole.age.solde, n) - depart.recettes * pib
                    solde[i] += pas * propre / 100
                    activite[i] += pas * pib / 100
                else:
                    solde[i] += pas / 100
                    activite[i] -= pas * ecole.leviers[m.levier].a(n) / 100
    return solde, activite


def verifier(plan: Plan) -> None:
    """Refuse a spending cut larger than the spending itself."""
    limites, total = assiettes(plan.pays), {}
    for m in plan.mesures:
        total[m.levier] = total.get(m.levier, 0.0) + m.montant
    for levier, points in total.items():
        if "impots" not in leviers()[levier].get("assiette", {"impots": []}) and points > limites[levier]:
            raise ValueError(f"{plan.nom}: {points} points taken from « {levier} », which weighs {limites[levier]:.1f}")


def reglages(
    plan: Plan, ecole: Ecole, depart: Depart, annees: tuple[int, ...], monde: Monde = CALME, age: str = "publie"
) -> Reglages:
    """`age` names the reading of ageing: `publie`, `demographie` or `aucun`."""
    verifier(plan)
    dehors = {k: [monde.series.get(k, {}).get(a, 0.0) for a in annees] for k in SERIES}
    solde, activite = effets(plan, ecole, depart, annees)
    postes = vieillissement(plan.pays, age, annees).values()
    vieux = [sum(p[i] for p in postes) / 100 for i in range(len(annees))]
    r = revue()
    repercussion = monde.repercussion_prix
    return Reglages(
        solde_an=tuple(a - b for a, b in zip(solde, vieux, strict=True)),
        activite_an=tuple(a + b for a, b in zip(activite, dehors["activite_an"], strict=True)),
        croissance_an=tuple(dehors["croissance_an"]),
        prix_an=tuple(dehors["prix_an"]),
        taux_an=tuple(dehors["taux_an"]),
        emprunts_an=tuple(dehors["emprunts_an"]),
        reaction_taux=ecole.reaction_taux / 100,
        part_indexee=r["part_indexee"]["central"] / 100 if plan.pays == "fr" else 0.0,
        repercussion_prix=r["repercussion_prix"]["central"] / 100 if repercussion is None else repercussion,
    )


def simuler(
    plan: Plan,
    ecole: Ecole,
    monde: Monde = CALME,
    age: str = "publie",
    depuis: tuple[Depart, Trajectoire] | None = None,
) -> list[Annee]:
    depart, t = depuis or base(plan.pays)
    return projeter(depart, t, reglages(plan, ecole, depart, t.annees, monde, age))
