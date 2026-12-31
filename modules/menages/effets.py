"""Who gains and who loses from a set of measures: on day one, then once activity, jobs and prices have moved."""

from dataclasses import dataclass

from modules.circuit.economie import lire_economie
from modules.circuit.modele import MESURES, Economie, Etat
from modules.dette_publique.scenarios import charger_pack
from modules.menages.population import AGES, Groupe, Population
from packs.menages import QUINTILES, SERVICES, TYPES

# How the amount of a measure is shared. `actuelle` follows who pays or receives today.
CLES = {
    "actuelle": "comme aujourd'hui",
    "uniforme": "même montant par unité de consommation",
    "modestes": "aux deux cinquièmes les plus modestes, même montant par unité",
    "aises": "au cinquième le plus aisé, en proportion du revenu",
    "revenu": "en proportion du revenu",
    "retraites": "aux ménages de 65 ans ou plus, comme leurs pensions",
    "patrimoine": "en proportion des intérêts et des dividendes reçus",
}
ACTUELLES = {
    "prestations": lambda g: g.montants["D62"],
    "impot_menages": lambda g: g.montants["D5"],
    "tva": lambda g: g.tva,
    "fonctionnement": lambda g: sum(g.montants[s] for s in SERVICES),
}
AUTRES = {
    "uniforme": lambda g: g.unites,
    "modestes": lambda g: g.unites if g.quintile in ("QG1", "QG2") else 0.0,
    "aises": lambda g: g.revenu if g.quintile == "QG5" else 0.0,
    "revenu": lambda g: g.revenu,
    "retraites": lambda g: g.montants["D62"] if g.type in AGES else 0.0,
    "patrimoine": lambda g: max(g.montants["D4"], 0.0),
}
AU_CHOIX = ("prestations", "impot_menages")  # a VAT cut goes to whoever buys: nobody chooses its share
HORS_SALAIRES = ("retraites", "patrimoine")  # taxed there, a household does not ask its employer for more
EN_ARGENT = ("prestations", "impot_menages", "tva")


@dataclass(frozen=True)
class Effet:
    """For one group of households, in millions a year, in the prices of the population's year."""

    groupe: Groupe
    argent: float  # purchasing power gained or lost
    services: float  # value of public services received beyond today's


def pib(pop: Population) -> float:
    return charger_pack(pop.pays).charger().apu[pop.annee].pib


def repartir(pop: Population, montant: float, mesure) -> list[float]:
    total = pop.total(mesure)
    return [montant * mesure(g) / total for g in pop.groupes]


@dataclass(frozen=True)
class Part:
    """A measure, its points of GDP (positive when it costs the public purse), and who gets or pays them."""

    mesure: str
    montant: float
    cle: str | tuple[float, ...] = "actuelle"  # or EUR per consumption unit: 5 fifths, or 5 × 8 kinds of family

    def __post_init__(self):
        if self.mesure not in MESURES:
            raise ValueError(f"unknown measure « {self.mesure} », choose among {', '.join(MESURES)}")
        if isinstance(self.cle, tuple):
            if len(self.cle) not in (len(QUINTILES), len(QUINTILES) * len(TYPES)) or min(self.cle) < 0 or not any(self.cle):
                raise ValueError(
                    "a share needs 5 numbers, one per fifth, or 40, one per fifth and kind; none negative, not all 0"
                )
        elif self.cle not in CLES:
            raise ValueError(f"unknown share « {self.cle} », choose among {', '.join(CLES)}")
        if self.cle != "actuelle" and self.mesure not in AU_CHOIX:
            raise ValueError(f"{self.mesure}: its share cannot be chosen, only that of {', '.join(AU_CHOIX)}")

    @property
    def circuit(self) -> str:
        """The measure of the circuit that acts the same way: a tax that spares wages is money given or taken, like a benefit."""
        return "prestations" if self.mesure == "impot_menages" and self.cle in HORS_SALAIRES else self.mesure

    @property
    def repartition(self):
        if isinstance(self.cle, tuple):
            q, t = list(QUINTILES), list(TYPES)
            if len(self.cle) == len(q):
                return lambda g: g.unites * self.cle[q.index(g.quintile)]
            return lambda g: g.unites * self.cle[q.index(g.quintile) * len(t) + t.index(g.type)]
        return ACTUELLES[self.mesure] if self.cle == "actuelle" else AUTRES[self.cle]


def total(parts: list[Part], mesure: str) -> float:
    """`mesure`: one of the circuit's."""
    return sum(p.montant for p in parts if p.circuit == mesure)


def _somme(pop: Population, parts: list[tuple[float, object]]) -> list[float]:
    listes = [repartir(pop, montant, mesure) for montant, mesure in parts if montant]
    return [sum(x) for x in zip(*listes, strict=True)] if listes else [0.0] * len(pop.groupes)


def _effets(pop: Population, argent: list[tuple[float, object]], parts: list[Part]) -> list[Effet]:
    un_point = pib(pop) / 100
    services = [(total(parts, "fonctionnement") * un_point, ACTUELLES["fonctionnement"])]
    sommes = _somme(pop, [(x * un_point, mesure) for x, mesure in argent]), _somme(pop, services)
    return [Effet(*x) for x in zip(pop.groupes, *sommes, strict=True)]


def au_depart(pop: Population, parts: list[Part]) -> list[Effet]:
    """Before anyone reacts, with VAT fully passed on. What goes to firms or to public works reaches no household yet."""
    return _effets(pop, [(p.montant, p.repartition) for p in parts if p.mesure in EN_ARGENT], parts)


def apres_reactions(pop: Population, eco: Economie, etat: Etat, parts: list[Part]) -> list[Effet]:
    """Every payment of the circuit that households make or receive goes to those who make or receive such payments today.

    New wages follow today's wages, so the jobs created do not go to the unemployed first: gains at the bottom are
    understated when activity rises, losses too when it falls.
    """
    flux = {quoi: x for de, vers, quoi, x in etat.flux if "S1M" in (de, vers)}
    chomage = eco.indemnisation * etat.chomage
    indexation = flux["prestations"] - total(parts, "prestations") - chomage
    impot = flux["impôts et cotisations des ménages"] + total(parts, "impot_menages")
    argent = [
        (flux["salaires bruts"], lambda g: g.montants["D1"]),
        (flux["autres revenus"], lambda g: g.montants["B2A3G"] + g.montants["D4"]),
        (indexation, lambda g: g.montants["D62"]),
        (chomage, lambda g: g.montants["D62"] if g.type not in AGES else 0.0),
        (-impot, lambda g: g.montants["D5"] + g.montants["D61"]),
        *((p.montant, p.repartition) for p in parts if p.mesure in AU_CHOIX),
        # Prices: the VAT part weighs on taxed products, the rest on everything bought.
        (-eco.uses["menages"] * etat.prix_tva, lambda g: g.tva),
        (-eco.uses["menages"] * (etat.prix_consommation - etat.prix_tva), lambda g: g.consommation),
    ]
    return _effets(pop, argent, parts)


def resumer(effets: list[Effet], champ: str, quoi: str = "argent") -> dict[str, tuple[float, float]]:
    """{fifth or kind: (euros a year per consumption unit, % of disposable income)}."""
    sommes: dict[str, list[float]] = {}
    for e in effets:
        s = sommes.setdefault(getattr(e.groupe, champ), [0.0, 0.0, 0.0])
        for i, v in enumerate((getattr(e, quoi), e.groupe.unites, e.groupe.revenu)):
            s[i] += v
    return {k: (1e6 * x / u, 100 * x / r) for k, (x, u, r) in sommes.items()}


def perdants(effets: list[Effet], seuil: float = 0.1) -> tuple[float, float]:
    """Share of households, in %, in groups that gain, then lose, more than `seuil` % of their income on average."""
    total = sum(e.groupe.menages for e in effets)
    parts = [(100 * e.argent / e.groupe.revenu, 100 * e.groupe.menages / total) for e in effets]
    return sum(n for x, n in parts if x > seuil), sum(n for x, n in parts if x < -seuil)


def economie(pop: Population) -> Economie:
    return lire_economie(pop.pays)
