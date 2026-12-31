"""What each age works, receives and pays from 2025 to 2070, and what it adds up to for the public purse.

Accounting by age, not behaviour: people of an age do what people of that age do today, moved by the choices of
hypotheses/generations.toml. Nothing here says how activity reacts to a tax: that is what the circuit and the DSGE are for.
Amounts by age are in euros of 2025; `prod` is how much more a worker makes than in 2025. Sizes are in points of GDP.
"""

import tomllib
from bisect import bisect_right
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from modules.circuit.calage import Reaction
from modules.dette_publique.dynamique import Depart
from modules.dette_publique.scenarios import base, charger_pack
from packs.commun import Dossier
from packs.structure import structure

HYPOTHESES = Path(__file__).parents[2] / "hypotheses"
PACKS = Path(__file__).parents[2] / "packs"
DEPART, FIN = 2025, 2070
ANNEES = tuple(range(DEPART, FIN + 1))
AGES = tuple(range(106))
ADULTE = 18
CARRIERE = 25  # years of wages behind the first pension
REFERENCE = 0.007  # productivity for which `decrochage` was fitted
SANTE_JUSQU_EN = 2035
MONTEE = (2028, 2037)  # a lever starts the first year and is whole the last

# What each age receives, and what it pays.
DEPENSES = (
    "retraites", "sante", "autonomie", "ecole", "superieur", "famille", "petite_enfance", "chomage", "solidarite", "commun",
)  # fmt: skip
RECETTES = ("travail", "consommation", "revenus", "production", "autres")
# OECD tax codes behind each kind of levy; `autres` is what is left of public revenue.
IMPOTS = {
    "travail": ("T_2000", "T_3000"),
    "consommation": ("T_5000",),
    "revenus": ("T_1100", "T_4000"),
    "production": ("T_1200", "T_6000"),
}

# Who can be asked to pay for ageing: name, unit, item moved, and which way. The first three act on pensions themselves.
LEVIERS = {
    "age": ("Reculer l'âge moyen de départ", "an", "", 0),
    "pensions": ("Baisser toutes les pensions", "%", "", 0),
    "nouvelles_pensions": ("Baisser les pensions des nouveaux retraités", "%", "", 0),
    "cotisations": ("Prélever sur le travail", "point de PIB", "travail", 1),
    "impots": ("Prélever sur tous les revenus", "point de PIB", "autres", 1),
    "tva": ("Prélever sur la consommation", "point de PIB", "consommation", 1),
    "sante": ("Moins rembourser les soins", "point de PIB", "sante", -1),
    "commun": ("Réduire les services communs à tous", "point de PIB", "commun", -1),
}  # fmt: skip


@dataclass(frozen=True)
class Choix:
    """hypotheses/generations.toml, where each is described."""

    productivite: float
    chomage: float
    recul_acquis: float
    emploi_reporte: float
    annee_legale: float
    decrochage: float
    salaires_de_reference: float
    indexation: float
    sante_en_plus: float
    classes: float
    allocations: float
    prix: float
    ecart_taux: float
    reaction_taux: float


@dataclass(frozen=True)
class Annee:
    annee: int
    pib: float  # volume, 1 in 2025
    actifs: float  # people at work, thousands
    retraites: float  # retired people living in France, thousands
    pension_relative: float  # average pension over average earnings, as a ratio to 2025
    depenses: dict[str, float]  # points of GDP
    recettes: dict[str, float]
    effort: float  # already counted in the revenue: what brings 2026 and 2027 to the balance the debt module expects
    interets: float
    dette: float

    @property
    def solde_primaire(self) -> float:
        return sum(self.recettes.values()) - sum(self.depenses.values())

    @property
    def solde(self) -> float:
        return self.solde_primaire - self.interets


@dataclass(frozen=True)
class Projection:
    annees: tuple[Annee, ...]
    recu: dict[str, list[list[float]]]  # item -> year -> age: euros of 2025 per person
    paye: dict[str, list[list[float]]]
    salaires: list[list[float]]  # year -> age: what work earns, levies included
    prod: tuple[float, ...]
    survie: list[list[float]]  # year -> age: chance of reaching the next birthday

    def __getitem__(self, annee: int) -> Annee:
        return self.annees[annee - DEPART]


@cache
def lire_reactions() -> dict[str, Reaction]:
    brut = tomllib.loads((HYPOTHESES / "generations.toml").read_text(encoding="utf-8"))
    return {k: Reaction(k, **{**v, "plage": tuple(v["plage"])}) for k, v in brut.items()}


def lire_choix(changes: dict[str, float] | None = None) -> Choix:
    valeurs = {k: r.valeur for k, r in lire_reactions().items()}
    if inconnus := set(changes or {}) - set(valeurs):
        raise ValueError(f"unknown choices: {', '.join(sorted(inconnus))}, choose among {', '.join(valeurs)}")
    return Choix(**valeurs | (changes or {}))


@cache
def _dossier(pays: str) -> Dossier:
    return Dossier(PACKS / pays / "generations")


@cache
def lire_population(pays: str, table: str = "population") -> dict[str, list[list[float]]]:
    """{scenario: [year][age]}, people on 1 January, or deaths of the year by age reached."""
    sortie: dict[str, list[list[float]]] = {}
    for x in _dossier(pays).lire_table(table):
        lignes = sortie.setdefault(x["scenario"], [[0.0] * len(AGES) for _ in ANNEES])
        for i, a in enumerate(ANNEES):
            lignes[i][int(x["age"])] = float(x[str(a)])
    return sortie


def _ligne(points: dict[str, float]) -> list[float]:
    """One value for each age: straight lines between the ages given, flat outside."""
    x = sorted((float(k), float(v)) for k, v in points.items())
    ages, valeurs = [a for a, _ in x], [v for _, v in x]
    return [_sur(ages, valeurs, a) for a in AGES]


def _sur(ages: list[float], valeurs: list[float], a: float) -> float:
    i = bisect_right(ages, a)
    if i == 0 or i == len(ages):
        return valeurs[min(i, len(ages) - 1)]
    return valeurs[i - 1] + (valeurs[i] - valeurs[i - 1]) * (a - ages[i - 1]) / (ages[i] - ages[i - 1])


@cache
def lire_profils(pays: str) -> dict[str, list[float]]:
    brut = _fiche(pays)
    p = {k: _ligne(_nombres(v["valeurs"])) for k, v in brut.items() if k not in ("taux", "tailles", "partage", "sante")}
    p |= {f"taux_{k}": _ligne(_nombres(v["valeurs"])) for k, v in brut["taux"].items()}
    p["sante"] = _deduire(brut["sante"], lire_population(pays)["central"][0])
    return p


@cache
def _fiche(pays: str) -> dict:
    return _dossier(pays).toml("profils.toml")


def _nombres(valeurs: dict) -> dict[str, float]:
    """TOML reads the age 44.5 as a table within a table: put it back."""
    plats: dict[str, float] = {}
    for k, v in valeurs.items():
        plats |= {f"{k}.{d}": x for d, x in v.items()} if isinstance(v, dict) else {k: v}
    return plats


def _deduire(f: dict, population: list[float]) -> list[float]:
    """The one age left out takes the value that gives the published average."""

    def moyenne(x: float) -> float:
        ligne = _ligne(f["valeurs"] | {str(f["age_deduit"]): x})
        return sum(a * b for a, b in zip(ligne, population, strict=True)) / sum(population)

    m0, m1 = moyenne(0.0), moyenne(1000.0)
    x = 1000 * (f["moyenne"] - m0) / (m1 - m0)
    return _ligne(f["valeurs"] | {str(f["age_deduit"]): x})


def _montee(annee: int) -> float:
    debut, fin = MONTEE
    return min(1.0, max(0.0, (annee - debut + 1) / (fin - debut + 1)))


def _vers(annee: int, fin: int) -> float:
    return min(1.0, (annee - DEPART) / (fin - DEPART))


def _somme(x: list[float], y: list[float]) -> float:
    return sum(a * b for a, b in zip(x, y, strict=True))


def _decaler(profil: list[float], de: float, debut: int = 55) -> list[float]:
    """The same profile reached `de` years later, from the age when people start to leave work."""
    ages = [float(a) for a in AGES]
    return [profil[a] if a < debut else max(_sur(ages, profil, max(debut - 1.0, a - de)), 0.0) for a in AGES]


@cache
def projeter(
    pays: str,
    c: Choix,
    population: str = "central",
    leviers: tuple[tuple[str, float], ...] = (),
    ajouts: tuple[tuple[str, tuple[float, ...]], ...] = (),
    productivite_an: tuple[float, ...] = (),
) -> Projection:
    """`leviers` rise over MONTEE. `ajouts` are points of GDP added to an item each year from DEPART, the last one holding on.

    `productivite_an`: points added to the growth of productivity each year from DEPART on, none after the last one given.
    """
    if inconnus := {k for k, _ in leviers} - set(LEVIERS):
        raise ValueError(f"unknown levers: {', '.join(sorted(inconnus))}, choose among {', '.join(LEVIERS)}")
    if inconnus := {k for k, _ in ajouts} - set(DEPENSES) - set(RECETTES):
        raise ValueError(f"unknown items: {', '.join(sorted(inconnus))}, choose among {', '.join(DEPENSES + RECETTES)}")
    if population not in lire_population(pays):
        raise ValueError(f"unknown population « {population} », choose among {', '.join(lire_population(pays))}")
    # What 2026 and 2027 must save to meet the balance expected by the debt module is found once, without any lever.
    effort = [a.effort for a in projeter(pays, c, population).annees] if leviers or ajouts or productivite_an else None
    levier, pop = dict(leviers), lire_population(pays)[population]
    monde = _travailler(pays, c, pop, levier, productivite_an)
    pensions = _pensions(c, monde.retraites, levier, monde.prod)
    comptes = _Comptes(pays, c, pop, monde, pensions)
    depart, trajectoire = base(pays)
    dette, interets = 100 * depart.dette / depart.pib, 100 * depart.interets / depart.pib
    prime = _Prime(depart, c.reaction_taux / 1e4, dette)
    taux_connu = depart.interets / depart.dette_precedente

    annees: list[Annee] = []
    recu, paye = {k: [] for k in DEPENSES}, {k: [] for k in RECETTES}
    for i, annee in enumerate(ANNEES):
        plus = {k: v[min(i, len(v) - 1)] for k, v in ajouts}
        for k, (_, _, poste, signe) in LEVIERS.items():
            if poste and k in levier:
                plus[poste] = plus.get(poste, 0.0) + signe * levier[k] * _montee(annee)
        par_age = comptes.annee(i, plus)
        points = {k: 100 * _somme(v, pop[i]) / (comptes.pib0 * monde.pib[i]) for k, v in par_age.items()}
        solde = sum(points[k] for k in RECETTES) - sum(points[k] for k in DEPENSES)
        precedente = dette
        if i:
            croissance = monde.pib[i] / monde.pib[i - 1] * (1 + c.prix / 100) - 1
            taux = taux_connu + (croissance + c.ecart_taux / 100 - taux_connu) * _vers(annee, 2035)
            interets = precedente * taux / (1 + croissance) + prime.annee(precedente, croissance)
            precedente /= 1 + croissance
        if effort:
            manque = effort[i]
        elif (
            i and annee in trajectoire.annees and (vise := trajectoire.deficit_vise[trajectoire.annees.index(annee)]) is not None
        ):
            manque = interets - 100 * vise - solde
        else:
            manque = annees[-1].effort if annees else 0.0
        # Spread like other revenue: nobody has said yet who will bear it.
        par_age["autres"] = [x * (1 + manque / points["autres"]) for x in par_age["autres"]]
        points["autres"] += manque
        if i:
            dette = precedente + interets - solde - manque
            prime.emprunter(precedente, dette)
        for k in DEPENSES:
            recu[k].append(par_age[k])
        for k in RECETTES:
            paye[k].append(par_age[k])
        retires = [n * r for n, r in zip(pop[i], monde.retraites[i], strict=True)]
        actifs = _somme(pop[i], monde.emploi[i])
        annees.append(
            Annee(
                annee=annee,
                pib=monde.pib[i],
                actifs=actifs / 1e3,
                retraites=sum(retires) / 1e3,
                pension_relative=_somme(retires, pensions[i]) / sum(retires) / (monde.heures[i] / actifs) * monde.salaire0,
                depenses={k: points[k] for k in DEPENSES},
                recettes={k: points[k] for k in RECETTES},
                effort=manque,
                interets=interets,
                dette=dette,
            )
        )
    return Projection(tuple(annees), recu, paye, comptes.gains, monde.prod, _survie(pays, population))


class _Prime:
    """What lenders ask beyond `ecart_taux` when debt is above its level of the start, on what is borrowed for more than a year.

    As in modules/dette_publique/dynamique: a dearer rate only reaches what is refinanced or added, never old loans.
    """

    def __init__(self, depart: Depart, reaction: float, dette: float):
        self.depart, self.reaction, self.origine = depart, reaction, dette
        self.taux = self.coupons = 0.0  # premium of the year; interest it adds each year on what is already borrowed, % of GDP

    def annee(self, precedente: float, croissance: float) -> float:
        """Interest added this year, in points of GDP. `precedente`: last year's debt over this year's GDP."""
        self.taux = self.reaction * (precedente * (1 + croissance) - self.origine)
        self.coupons *= (1 - self.depart.part_refinancee) / (1 + croissance)
        return self.coupons + self.taux * (1 - self.depart.part_courte) * self.depart.part_refinancee * precedente / 2

    def emprunter(self, precedente: float, dette: float) -> None:
        emis = self.depart.part_refinancee * precedente + dette - precedente
        self.coupons += self.taux * (1 - self.depart.part_courte) * emis


@dataclass(frozen=True)
class _Monde:
    """Work and retirement by year and age."""

    prod: tuple[float, ...]
    emploi: list[list[float]]  # share at work
    retraites: list[list[float]]  # share retired
    recul: list[float]
    chomage: list[float]
    travail: list[list[float]]  # euros earned per person, at the productivity of 2025
    heures: list[float]
    pib: list[float]
    salaire0: float


def _travailler(
    pays: str, c: Choix, pop: list[list[float]], levier: dict[str, float], productivite_an: tuple[float, ...] = ()
) -> _Monde:
    p, chomage0 = lire_profils(pays), _fiche(pays)["emploi"]["chomage"]
    prod, emploi, retraites, reculs, chomage = [], [], [], [], []
    for i, annee in enumerate(ANNEES):
        recul = c.recul_acquis * _vers(annee, 2040) + levier.get("age", 0.0) * _montee(annee)
        u = chomage0 + (c.chomage - chomage0) * _vers(annee, 2040)
        decale = _decaler(p["emploi"], recul)
        taux = [e + c.emploi_reporte * (d - e) for e, d in zip(p["emploi"], decale, strict=True)]
        en_plus = productivite_an[i] if i < len(productivite_an) else 0.0
        prod.append(prod[-1] * (1 + (c.productivite + en_plus) / 100) if i else 1.0)
        emploi.append([x / 100 * (100 - u) / (100 - chomage0) for x in taux])
        retraites.append([x / 100 for x in _decaler(p["retraites"], recul)])
        reculs.append(recul)
        chomage.append(u / chomage0)
    travail = [[e * s for e, s in zip(ligne, p["salaire"], strict=True)] for ligne in emploi]
    heures = [_somme(n, x) for n, x in zip(pop, travail, strict=True)]
    pib = [h / heures[0] * q for h, q in zip(heures, prod, strict=True)]
    return _Monde(tuple(prod), emploi, retraites, reculs, chomage, travail, heures, pib, heures[0] / _somme(pop[0], emploi[0]))


def _pensions(
    c: Choix, retraites: list[list[float]], levier: dict[str, float], prod: tuple[float, ...] | None = None
) -> list[list[float]]:
    """Pension of each age over the wage of the year, 1 for every retiree of 2025. Each generation keeps what it was granted."""
    prod = prod or tuple((1 + c.productivite / 100) ** i for i in range(len(ANNEES)))
    lignes = [[1.0] * len(AGES)]
    for i, annee in enumerate(ANNEES[1:], 1):
        suivi = 1 - (1 - c.indexation) * (1 - prod[i - 1] / prod[i])
        # Wages of the past are worth less beside today's when wages rise faster; it takes a career for this to be full.
        carriere = min(i, CARRIERE)
        moyenne = (prod[i] / prod[i - carriere]) ** (1 / carriere)
        passe = (moyenne / (1 + REFERENCE)) ** (-c.salaires_de_reference * carriere / CARRIERE)
        neuve = (1 - c.decrochage / 100) ** i * passe * (1 - levier.get("nouvelles_pensions", 0.0) / 100 * (annee >= MONTEE[0]))
        ligne = [neuve] * len(AGES)
        for a in AGES[1:]:
            avant, ici = retraites[i - 1][a - 1], retraites[i][a]
            if ici > 0:
                anciens = min(avant, ici)
                ligne[a] = (anciens * lignes[-1][a - 1] * suivi + (ici - anciens) * neuve) / ici
        lignes.append(ligne)
    baisse = [1 - levier.get("pensions", 0.0) / 100 * _montee(a) for a in ANNEES]
    return [[x * b for x in ligne] for ligne, b in zip(lignes, baisse, strict=True)]


@cache
def _solde(pays: str) -> float:
    a = charger_pack(pays).charger().apu[DEPART]
    return a.solde / a.pib


class _Comptes:
    """What a person of each age receives and pays each year, in euros of 2025."""

    def __init__(self, pays: str, c: Choix, pop: list[list[float]], monde: _Monde, pensions: list[list[float]]):
        self.c, self.pop, self.monde, self.pensions, self.p = c, pop, monde, pensions, lire_profils(pays)
        fiche, depart = _fiche(pays), base(pays)[0]
        self.pib0 = depart.pib * 1e6
        self.tailles = dict(fiche["tailles"]["valeurs"])
        impots = structure(pays).impots()[DEPART]
        self.prelevements = {k: 100 * sum(impots[x] for x in codes) / depart.pib for k, codes in IMPOTS.items()}
        self.prelevements["autres"] = 100 * depart.recettes - sum(self.prelevements.values())
        depenses = 100 * (depart.recettes - _solde(pays)) - 100 * depart.interets / depart.pib
        self.tailles["commun"] = depenses - sum(self.tailles.values())

        parts = fiche["partage"]["valeurs"]
        self.salaires = parts["travail"] / 100 * self.pib0 / monde.heures[0]
        adultes = [x if a >= 25 else 0.0 for a, x in zip(AGES, self.p["revenu"], strict=True)]
        echelle = parts["revenu_national"] / 100 * self.pib0 / _somme(adultes, pop[0])
        self.capital = [max(0.0, x * echelle - self.salaires * t) for x, t in zip(adultes, monde.travail[0], strict=True)]
        reste = (parts["revenu_national"] - parts["travail"]) / 100 * self.pib0 / _somme(self.capital, pop[0])
        self.capital = [x * reste for x in self.capital]
        self.gains = [[self.salaires * x * q for x in ligne] for ligne, q in zip(monde.travail, monde.prod, strict=True)]
        self.unites = {k: v / 100 * self.pib0 for k, v in self._echelles(self._bruts_recus(0), self.tailles).items()}
        bruts = self._bruts_payes(0, self._recus(0))
        self.taux = {k: v / 100 * self.pib0 for k, v in self._echelles(bruts, self.prelevements).items()}

    def _echelles(self, bruts: dict[str, list[float]], tailles: dict[str, float]) -> dict[str, float]:
        return {k: tailles[k] / _somme(v, self.pop[0]) for k, v in bruts.items()}

    def _bruts_recus(self, i: int) -> dict[str, list[float]]:
        c, p, m, n, prod = self.c, self.p, self.monde, self.pop[i], self.monde.prod[i]
        soins = (1 + c.sante_en_plus / 100) ** min(i, SANTE_JUSQU_EN - DEPART)
        eleves0, eleves = _somme(p["eleves"], self.pop[0]), _somme(p["eleves"], n)
        classe = (eleves0 + c.classes * (eleves - eleves0)) / eleves
        return {
            "retraites": [r * x * prod for r, x in zip(m.retraites[i], self.pensions[i], strict=True)],
            "sante": [x * prod * soins for x in p["sante"]],
            "autonomie": [x * prod for x in p["autonomie"]],
            "ecole": [x * prod * classe for x in p["eleves"]],
            "superieur": [x * prod for x in p["etudiants"]],
            "famille": [x * (1 + c.productivite / 100 * c.allocations) ** i for x in p["famille"]],
            "petite_enfance": [x * prod for x in p["petite_enfance"]],
            "chomage": [x * prod * m.chomage[i] for x in _decaler(p["chomage"], m.recul[i])],
            "solidarite": [x * prod for x in p["solidarite"]],
            "commun": [m.pib[i] / sum(n)] * len(AGES),  # keeps its share of GDP, whoever is there
        }

    def _recus(self, i: int) -> dict[str, list[float]]:
        return {k: [x * self.unites[k] for x in v] for k, v in self._bruts_recus(i).items()}

    def _bruts_payes(self, i: int, recus: dict[str, list[float]]) -> dict[str, list[float]]:
        m, p = self.monde, self.p
        salaires = self.gains[i]
        capital = m.pib[i] * _somme(self.capital, self.pop[0]) / _somme(self.capital, self.pop[i])  # keeps its share of GDP
        especes = [sum(x) for x in zip(*(recus[k] for k in ("retraites", "chomage", "solidarite", "famille")), strict=True)]
        revenu = [
            s + k * capital + e if a >= ADULTE else 0.0 for a, s, k, e in zip(AGES, salaires, self.capital, especes, strict=True)
        ]
        return {
            "travail": salaires,
            "consommation": [t * x for t, x in zip(p["taux_consommation"], revenu, strict=True)],
            "revenus": [t * x for t, x in zip(p["taux_revenus"], revenu, strict=True)],
            "production": [t * x for t, x in zip(p["taux_production"], revenu, strict=True)],
            "autres": revenu,
        }

    def annee(self, i: int, plus: dict[str, float]) -> dict[str, list[float]]:
        """`plus`: points of GDP added to an item, shared by age as the item is."""
        recus = self._ajouter(self._recus(i), plus, i)
        payes = {k: [x * self.taux[k] for x in v] for k, v in self._bruts_payes(i, recus).items()}
        return recus | self._ajouter(payes, plus, i)

    def _ajouter(self, montants: dict[str, list[float]], plus: dict[str, float], i: int) -> dict[str, list[float]]:
        for k in montants.keys() & plus.keys():
            facteur = 1 + plus[k] / 100 * self.pib0 * self.monde.pib[i] / _somme(montants[k], self.pop[i])
            montants[k] = [x * facteur for x in montants[k]]
        return montants


@cache
def _survie(pays: str, population: str) -> list[list[float]]:
    """Chance for a person of each age on 1 January to reach the next one. Nobody goes past the last age."""
    pop, deces = (lire_population(pays, x)[population] for x in ("population", "deces"))
    return [[1 - min(1.0, deces[i][a + 1] / pop[i][a]) if a < AGES[-1] else 0.0 for a in AGES] for i in range(len(ANNEES))]
