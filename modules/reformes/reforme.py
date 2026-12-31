"""One file for one reform, whoever reads it: the circuit, the households, the dated rules, and the schools of thought.

It is a file of `plans/` with more in it, so every plan already written is a reform that can be read here.
"""

import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path

from modules.circuit.calage import lire_comportements
from modules.circuit.economie import lire_economie
from modules.circuit.modele import Etat, simuler
from modules.circuit.trimestre import comportements, simuler_trimestres
from modules.dette_publique.scenarios import base
from modules.dsge.lecture import reponse
from modules.foyers.cout import Cout, chiffrer
from modules.generations.lecture import selon_la_naissance as par_naissance
from modules.generations.modele import DEPART, DEPENSES
from modules.menages.effets import Part
from modules.plans.hypotheses import RACINE, ecoles
from modules.plans.plan import Mesure, Plan, verifier
from modules.plans.plan import simuler as simuler_plan
from modules.regles.cas_types import JOUR

REQUIS = {"nom", "hypothese", "ecrite_le"}
CHAMPS = {"mesures", "pays", "ordre", "reactions", "cas", "regles"}

# Where the circuit and the households put each measure of hypotheses/leviers.toml, and who bears it unless the file says so.
CORRESPONDANCES = {
    "fonctionnement": ("fonctionnement", "actuelle"),
    "investissement": ("investissement", "actuelle"),
    "pensions": ("prestations", "retraites"),
    "prestations": ("prestations", "actuelle"),
    "tva": ("tva", "actuelle"),
    "impot_menages": ("impot_menages", "actuelle"),
    "patrimoine": ("impot_menages", "patrimoine"),
    "cotisations_employeurs": ("cotisations_employeurs", "actuelle"),
    "impot_societes": ("impot_societes", "actuelle"),
}


# The same way back, for what new rules cost.
LEVIERS = {"prestations": "prestations", "impot_menages": "impot_menages", "cotisations_employeurs": "cotisations_employeurs"}


@dataclass(frozen=True)
class Reforme:
    plan: Plan
    parts: tuple[str | tuple[float, ...], ...]  # one per measure: who bears it, see modules/menages/effets.Part
    reactions: dict[str, float] = field(default_factory=dict)  # values that replace those of hypotheses/circuit.toml
    cas: tuple[Path, ...] = ()  # cases of modules/regles, each naming the rules before and after
    regles: tuple[Path, ...] = ()  # changes to the country's own rules, read on its typical households

    def __post_init__(self):
        for m, cle in zip(self.plan.mesures, self.parts, strict=True):
            if m.levier not in CORRESPONDANCES:
                raise ValueError(f"« {m.levier} » is not in the circuit yet: `python lancer.py plans` reads it by study")
            Part(CORRESPONDANCES[m.levier][0], 0.0, cle)  # refuses a share that makes no sense
        lire_comportements(self.reactions)

    def montants(self, annee: int) -> list[Part]:
        """What is in force that year. A plan counts what improves the balance, the circuit what costs the public purse."""
        return [
            Part(CORRESPONDANCES[m.levier][0], -sum(x for debut, x in m.marches() if debut <= annee), cle)
            for m, cle in zip(self.plan.mesures, self.parts, strict=True)
        ]


def _part(m: dict) -> str | tuple[float, ...] | None:
    part = m.pop("part", None)
    return tuple(part) if isinstance(part, list) else part


def chiffree(r: Reforme) -> tuple[Reforme, Cout | None]:
    """The same reform with what its new rules cost added to its measures, from the first full year. Takes a few seconds."""
    if not r.regles:
        return r, None
    cout = chiffrer(r.plan.pays, *r.regles)
    ajouts = cout.mesures()
    mesures = tuple(Mesure(LEVIERS[m], -points, JOUR.year + 1) for m, points, _ in ajouts)
    plan = replace(r.plan, mesures=(*r.plan.mesures, *mesures))
    return replace(r, plan=plan, parts=(*r.parts, *(cle or "actuelle" for _, _, cle in ajouts)), regles=()), cout


def lire_reforme(chemin: Path) -> Reforme:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if inconnus := set(fiche) - CHAMPS - REQUIS:
        raise ValueError(f"{chemin.name}: unknown settings: {', '.join(sorted(inconnus))}")
    if absents := {x for x in REQUIS if not fiche.get(x)}:
        raise ValueError(f"{chemin.name}: needed: {', '.join(sorted(absents))}")
    mesures = [dict(m) for m in fiche.get("mesures", [])]
    parts = tuple(_part(m) or CORRESPONDANCES.get(m["levier"], ("", "actuelle"))[1] for m in mesures)
    plan = Plan(fiche["nom"], fiche["hypothese"], tuple(Mesure(**m) for m in mesures), fiche.get("pays", "fr"))
    verifier(plan)
    cas, regles = (tuple(chemin.parent / c for c in fiche.get(x, [])) for x in ("cas", "regles"))
    return Reforme(plan, parts, fiche.get("reactions", {}), cas, regles)


def reformes(dossier: Path = RACINE / "reformes") -> dict[str, Reforme]:
    return {c.stem: lire_reforme(c) for c in sorted(dossier.glob("*.toml"))}


def _series(r: Reforme, annees: tuple[int, ...]) -> dict[str, tuple[float, ...]]:
    """{measure of the circuit: points of GDP in force each year}."""
    series: dict[str, tuple[float, ...]] = {}
    for i, a in enumerate(annees):
        for p in r.montants(a):
            serie = series.setdefault(p.circuit, (0.0,) * len(annees))
            series[p.circuit] = (*serie[:i], serie[i] + p.montant, *serie[i + 1 :])
    return series


def activite(r: Reforme) -> tuple[tuple[int, ...], list[Etat]]:
    """The circuit's answer, year by year, over the years of the debt projection."""
    annees = base(r.plan.pays)[1].annees
    return annees, simuler(lire_economie(r.plan.pays), lire_comportements(r.reactions), _series(r, annees), len(annees))


def activite_trimestrielle(r: Reforme, rythme: str = "central") -> tuple[int, list[Etat]]:
    """(rank of the quarter when the reform starts, the quarterly circuit's answer over the same years)."""
    annees = base(r.plan.pays)[1].annees
    debut = max(0, min((m.debut for m in r.plan.mesures), default=annees[0]) - annees[0])
    c = comportements(rythme, r.reactions)
    return 4 * debut, simuler_trimestres(lire_economie(r.plan.pays), c, _series(r, annees), len(annees))


def anticipee(r: Reforme) -> list[tuple[float, float]]:
    """(GDP, hours worked) in % each year when everyone looks ahead: modules/dsge. Each step surprises on the day it starts."""
    annees = base(r.plan.pays)[1].annees
    marches = [
        (Part(CORRESPONDANCES[m.levier][0], -x, cle).circuit, max(0, debut - annees[0]), -x)
        for m, cle in zip(r.plan.mesures, r.parts, strict=True)
        for debut, x in m.marches()
    ]
    return reponse(r.plan.pays, marches, len(annees))


# Where the accounts by age put each measure; `retraites` when it bears on pensions alone.
POSTES = {
    "fonctionnement": "commun",
    "investissement": "commun",
    "prestations": "solidarite",
    "tva": "consommation",
    "impot_menages": "revenus",
    "cotisations_employeurs": "travail",
    "impot_societes": "production",
}


def poste(mesure: str, part: str | tuple[float, ...]) -> tuple[str, float]:
    """(item of the accounts by age, sign of a measure that costs the public purse)."""
    cle = "retraites" if mesure == "prestations" and part == "retraites" else POSTES[mesure]
    return cle, 1.0 if cle in DEPENSES else -1.0


def par_poste(r: Reforme) -> dict[str, tuple[float, ...]]:
    """{item of the accounts by age: points of GDP each year from DEPART on}, before any effect on activity."""
    fin, ajouts = base(r.plan.pays)[1].annees[-1], {}
    for i, a in enumerate(range(DEPART, fin + 1)):
        for p in r.montants(a):
            cle, signe = poste(p.mesure, p.cle)
            ajouts.setdefault(cle, [0.0] * (fin + 1 - DEPART))[i] += signe * p.montant
    return {k: tuple(v) for k, v in ajouts.items()}


def selon_la_naissance(r: Reforme) -> tuple[dict[int, float], float]:
    """({year of birth: euros won or lost over the rest of life}, points of debt in 2070), before any effect on activity."""
    return par_naissance(r.plan.pays, par_poste(r))


def selon_les_ecoles(r: Reforme) -> dict[str, tuple[float, float]]:
    """{school: (GDP in %, debt in points)}, in the last year, against the same school without the reform."""
    depuis, sortie = base(r.plan.pays), {}
    for ecole in ecoles().values():
        avec, sans = (simuler_plan(p, ecole, depuis=depuis)[-1] for p in (r.plan, Plan("", "", pays=r.plan.pays)))
        sortie[ecole.nom] = (100 * (avec.pib / sans.pib - 1), 100 * (avec.ratio - sans.ratio))
    return sortie
