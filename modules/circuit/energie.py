"""Dearer imported energy, or a carbon tax: the branches say who pays, the circuit says what follows.

The bill comes from Leontief's price model, on the country's own branch table: it lands on what each use buys, abroad and in the
public purse. Nobody burns less because energy costs more, so the lasting effect is overstated on that side.
"""

import tomllib
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

from modules.branches.modele import Modele
from modules.branches.nombres import nombre
from modules.branches.prix import Carbone, Repercussions, repercuter
from modules.branches.scenarios import Scenario, lire_scenario
from modules.circuit.calage import HYPOTHESES, RESULTATS, TOLERANCE, Variante, lire_comportements
from modules.circuit.economie import lire_economie
from modules.circuit.modele import Comportements, Economie, Etat, Rencherissement, simuler
from modules.dette_publique.controles import Controle, Ligne
from modules.dette_publique.scenarios import charger_pack
from packs.ocde_branches import charger, emissions

SCENARIOS = Path(__file__).parents[2] / "scenarios" / "branches"
COMPARES = {"pib": "PIB", "solde_public": "solde public", "prix_consommation": "prix à la consommation"}
INVESTISSEMENTS = ("logement", "entreprises", "equipement")


def chocs(s: Scenario, code: str) -> list[Repercussions]:
    if s.pack != code:
        raise ValueError(f"{s.nom}: written for {s.pack}, not for {code}")
    if s.demande:
        raise ValueError(f"{s.nom}: the circuit reads dearer imports and carbon taxes here, not a change in demand")
    m = Modele(charger(code, s.annee))
    trouves = [repercuter(m, s.prix_importations, reglages=s.reglages)] if s.prix_importations else []
    if s.taxe_carbone:
        trouves.append(Carbone(m, emissions(code, m.t.annee)).taxer(s.taxe_carbone, s.reglages))
    return trouves


def rencherir(eco: Economie, s: Scenario) -> Rencherissement:
    """The scenario's first-round bill, in points of the GDP of the year it was reckoned on."""
    trouves, annee = chocs(s, eco.pays), charger(eco.pays, s.annee).annee
    en_points = 100 / charger_pack(eco.pays).charger().apu[annee].pib
    investi = sum(r.usages["investissement"] for r in trouves) / sum(eco.uses[u] for u in INVESTISSEMENTS)
    usages = {
        "menages": sum(r.menages for r in trouves),
        "administrations": sum(r.usages["administrations"] for r in trouves),
        "exportations": sum(r.usages["exportations"] for r in trouves),
    } | {u: investi * eco.uses[u] for u in INVESTISSEMENTS}
    return Rencherissement(
        usages={u: en_points * x for u, x in usages.items()},
        facture=en_points * sum(r.facture for r in trouves),
        taxe=en_points * sum(r.charges + r.menages_direct for r in trouves),
        tva=en_points * sum(r.tva for r in trouves),
    )


def ramener(r: Rencherissement, points: float) -> Rencherissement:
    """The same shock, brought to a size: what it costs before VAT and before any reaction, in points of GDP."""
    k = points / (r.facture + r.taxe)
    return Rencherissement({u: k * x for u, x in r.usages.items()}, k * r.facture, k * r.taxe, k * r.tva)


@dataclass(frozen=True)
class VarianteEnergie:
    variante: Variante
    scenario: Path
    points: float
    tva: float

    @property
    def tolerance(self) -> float:
        return TOLERANCE * self.points


@cache
def lire_variantes_energie() -> tuple[VarianteEnergie, ...]:
    brut = tomllib.loads((HYPOTHESES / "circuit_energie.toml").read_text(encoding="utf-8"))
    return tuple(
        VarianteEnergie(
            Variante(
                cle, v["titre"], v["url"], {}, "contrôle", tuple(v["annees"]), {r: tuple(v[r]) for r in RESULTATS if r in v}
            ),
            SCENARIOS / v["scenario"],
            v["points"],
            v["tva"],
        )
        for cle, v in brut.items()
    )


def rejouer_energie(code: str, c: Comportements, v: VarianteEnergie) -> list[Etat]:
    eco, s = lire_economie(code), lire_scenario(v.scenario)
    s = replace(s, reglages=replace(s.reglages, tva=v.tva))
    return simuler(eco, c, {}, max(v.variante.annees), energie=ramener(rencherir(eco, s), v.points))


def controler_energie(code: str) -> list[Controle]:
    """One control per result, against figures nothing here was fitted on."""
    c, lignes = lire_comportements(), {r: [] for r in COMPARES}
    for v in lire_variantes_energie():
        etats = rejouer_energie(code, c, v)
        for r, nom in COMPARES.items():
            for a, publie in zip(v.variante.annees, v.variante.publie[r], strict=True):
                x = getattr(etats[a - 1], r)
                lignes[r].append(
                    Ligne(
                        f"{v.variante.titre}, {nom}, année {a}",
                        f"{nombre(publie, 2)} à {nombre(v.tolerance, 2)} près",
                        nombre(x, 2),
                        "ok" if abs(x - publie) <= v.tolerance else "echec",
                    )
                )
    return [Controle(f"Énergie plus chère, {COMPARES[r]}", x, origine="calcul") for r, x in lignes.items()]
