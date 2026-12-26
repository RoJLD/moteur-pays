"""One file for one reform, whoever reads it: the circuit, the households, the dated rules, and the schools of thought.

It is a file of `plans/` with more in it, so every plan already written is a reform that can be read here.
"""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from modules.circuit.calage import lire_comportements
from modules.circuit.economie import lire_economie
from modules.circuit.modele import Etat, simuler
from modules.dette_publique.scenarios import base
from modules.menages.effets import Part
from modules.plans.hypotheses import RACINE, ecoles
from modules.plans.plan import Mesure, Plan, verifier
from modules.plans.plan import simuler as simuler_plan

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


@dataclass(frozen=True)
class Reforme:
    plan: Plan
    parts: tuple[str, ...]  # one per measure: who bears it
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


def lire_reforme(chemin: Path) -> Reforme:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if inconnus := set(fiche) - CHAMPS - REQUIS:
        raise ValueError(f"{chemin.name}: unknown settings: {', '.join(sorted(inconnus))}")
    if absents := {x for x in REQUIS if not fiche.get(x)}:
        raise ValueError(f"{chemin.name}: needed: {', '.join(sorted(absents))}")
    mesures = [dict(m) for m in fiche.get("mesures", [])]
    parts = tuple(m.pop("part", None) or CORRESPONDANCES.get(m["levier"], ("", "actuelle"))[1] for m in mesures)
    plan = Plan(fiche["nom"], fiche["hypothese"], tuple(Mesure(**m) for m in mesures), fiche.get("pays", "fr"))
    verifier(plan)
    cas, regles = (tuple(chemin.parent / c for c in fiche.get(x, [])) for x in ("cas", "regles"))
    return Reforme(plan, parts, fiche.get("reactions", {}), cas, regles)


def reformes(dossier: Path = RACINE / "reformes") -> dict[str, Reforme]:
    return {c.stem: lire_reforme(c) for c in sorted(dossier.glob("*.toml"))}


def activite(r: Reforme) -> tuple[tuple[int, ...], list[Etat]]:
    """The circuit's answer, year by year, over the years of the debt projection."""
    annees = base(r.plan.pays)[1].annees
    series: dict[str, tuple[float, ...]] = {}
    for i, a in enumerate(annees):
        for p in r.montants(a):
            serie = series.setdefault(p.mesure, (0.0,) * len(annees))
            series[p.mesure] = (*serie[:i], serie[i] + p.montant, *serie[i + 1 :])
    return annees, simuler(lire_economie(r.plan.pays), lire_comportements(r.reactions), series, len(annees))


def selon_les_ecoles(r: Reforme) -> dict[str, tuple[float, float]]:
    """{school: (GDP in %, debt in points)}, in the last year, against the same school without the reform."""
    depuis, sortie = base(r.plan.pays), {}
    for ecole in ecoles().values():
        avec, sans = (simuler_plan(p, ecole, depuis=depuis)[-1] for p in (r.plan, Plan("", "", pays=r.plan.pays)))
        sortie[ecole.nom] = (100 * (avec.pib / sans.pib - 1), 100 * (avec.ratio - sans.ratio))
    return sortie
