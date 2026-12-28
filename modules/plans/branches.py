"""What a plan does to the emissions of the country and to its industry, by way of the branches of activity.

A study gives the GDP a measure costs. The input-output table then says where: activity lost through a use of the country
(what households, public services or investors buy) falls on the branches that supply it, all along the chain, and takes
their emissions with it. Recipes are fixed, and what the income lost would have bought is not followed further.

A carbon tax is the exception: what it does to emissions comes from the study its school reads.
"""

from dataclasses import dataclass
from functools import cache

from modules.branches.modele import Modele
from modules.branches.prix import Carbone, TaxeCarbone
from modules.plans.hypotheses import Ecole, leviers
from modules.plans.plan import Plan, activite_par_levier
from packs.ocde_branches import MENAGES, charger, emissions
from socle.branches import BRANCHES

INDUSTRIE = tuple(b for b in BRANCHES if b.startswith("C"))
GAZ = "GHG"
TAXE = "taxe_carbone"


@dataclass(frozen=True)
class Poids:
    """How much more than the rest of the country a use bears on industry and on emissions; 1 is the national average."""

    industrie: float
    emissions: float


@dataclass(frozen=True)
class Filiere:
    code: str
    nom: str
    reste_ici: float  # % of what the branch sells that ends up as income in the country, suppliers included
    tonnes: float  # tonnes per million euros sold, suppliers in the country included
    hausse_prix: float  # % its prices rise when 1 point of GDP of carbon tax is passed on in full, before anybody reacts


@dataclass(frozen=True)
class Lecture:
    """Gaps with the same year without the plan, in %."""

    emissions: list[float]
    industrie: list[float]


@cache
def _pays(pays: str) -> tuple[Modele, Carbone]:
    m = Modele(charger(pays))
    return m, Carbone(m, emissions(pays, m.t.annee))


def annee_des_branches(pays: str) -> int:
    return _pays(pays)[0].t.annee


def _pib(m: Modele) -> float:
    """Value added plus taxes on products, in millions."""
    taxes = sum(m.t.taxes_sur_achats(b) for b in BRANCHES) + sum(m.t.taxes_sur_demande(u) for u in m.t.demande)
    return sum(c.valeur_ajoutee for c in m.t.comptes.values()) + taxes


def prix_de_la_tonne(pays: str) -> float:
    """What a tax worth 1 point of GDP costs per tonne, if it bears on every greenhouse gas and nobody reacts."""
    m, c = _pays(pays)
    return 0.01 * _pib(m) * 1e6 / sum(c.de(GAZ).values())


@cache
def poids_des_usages(pays: str) -> dict[str, Poids]:
    """{measure: where the activity it moves is found}."""
    m, c = _pays(pays)
    propre, emis = c.par_unite(GAZ), c.de(GAZ)
    va = {b: x.valeur_ajoutee for b, x in m.t.comptes.items()}
    part_industrie = sum(va[b] for b in INDUSTRIE) / sum(va.values())
    intensite = sum(emis.values()) / sum(va.values())

    def lire(demande: dict[str, float], direct: float = 0.0) -> Poids:
        e = m.effet({b: v for b, v in demande.items() if m.t.comptes[b].production})
        total = sum(e.valeur_ajoutee.values())
        tonnes = sum(propre[b] * x for b, x in e.production.items()) + direct
        return Poids(sum(e.valeur_ajoutee[b] for b in INDUSTRIE) / total / part_industrie, tonnes / total / intensite)

    usages = {
        "menages": lire(m.t.demande["menages"], emis[MENAGES]),
        "administrations": lire(m.t.demande["administrations"]),
        "investissement": lire(m.t.demande["investissement"]),
        "industrie": lire({b: m.t.comptes[b].production for b in INDUSTRIE}),
        "ensemble": Poids(1.0, 1.0),
    }
    # The activity a carbon tax costs is put where the tax is paid: in the branches, and in what households buy for their part.
    menages = emis[MENAGES] / sum(emis.values())
    paye = sum(emis[b] for b in INDUSTRIE) / sum(emis.values()) / part_industrie
    usages["emissions"] = Poids(paye + menages * usages["menages"].industrie, 0.0)
    return {k: usages[x["passe_par"]] for k, x in leviers().items()}


def filieres(pays: str) -> list[Filiere]:
    """The branches of industry, the one that keeps most income in the country first."""
    m, c = _pays(pays)
    chaine, prix = c.chaine(GAZ), c.taxer(TaxeCarbone(prix_de_la_tonne(pays), GAZ)).prix
    sortie = []
    for b in INDUSTRIE:
        if m.t.comptes[b].production:
            ici = sum(m.effet({b: 1.0}).valeur_ajoutee.values())
            sortie.append(Filiere(b, BRANCHES[b], 100 * ici, chaine[b], 100 * prix[b]))
    return sorted(sortie, key=lambda f: -f.reste_ici)


def lire(plan: Plan, ecole: Ecole, annees: tuple[int, ...]) -> Lecture:
    p, activite = poids_des_usages(plan.pays), activite_par_levier(plan, ecole, annees)
    gaz, industrie = [0.0] * len(annees), [0.0] * len(annees)
    for levier, valeurs in activite.items():
        for i, x in enumerate(valeurs):
            gaz[i] += 100 * x * p[levier].emissions
            industrie[i] += 100 * x * p[levier].industrie
    for mesure in plan.mesures:
        if mesure.levier == TAXE:
            for debut, pas in mesure.marches():
                for i, annee in enumerate(annees):
                    if annee >= debut:
                        gaz[i] -= pas * ecole.emissions.a(annee - debut + 1)
    return Lecture(gaz, industrie)
