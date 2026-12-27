"""General equilibrium between branches: what grows and what shrinks once prices have moved.

`branches` keeps recipes fixed and lets a cost travel. Here buyers turn to what has become cheaper, work and machines go where they
are better paid, and prices settle where every market clears. The country has a given amount of work and machines: a branch
grows by taking them from another. So the model tells where activity goes, not how much of it a downturn destroys.

Every quantity is measured at the prices of the starting year, so that all starting prices are 1. World prices are the yardstick.
Behaviours come from hypotheses/equilibre.toml, figures from the input-output table of `packs`.
"""

import tomllib
from dataclasses import dataclass, field
from functools import cache
from math import exp, log
from operator import mul
from pathlib import Path

from modules.circuit.calage import Reaction
from packs.ocde_branches import MENAGES, charger, emissions, fiche_pays
from socle.branches import BRANCHES, USAGES

HYPOTHESES = Path(__file__).parents[2] / "hypotheses"
ENERGIES = ("BZ", "CD", "DZ")  # crude, gas and coal; fuels; electricity and piped gas
ENERGETICIENS = ("CD", "DZ")  # energy is their raw material: they cannot replace it
IMMOBILES = ("BZ", "LZ")  # quarries and wells are where they are, homes stay homes
TRAVAUX = "FZ"
PRECISION = 1e-8
ESSAIS = 1500
MEMOIRE = 8


@dataclass(frozen=True)
class Choix:
    """hypotheses/equilibre.toml, where each is described."""

    energies: float
    achats: float
    fabrication: float
    machines: float
    consommation: float
    importations: float
    exportations: float
    travail: float
    capital: float
    offre: float
    combustion: float


@dataclass(frozen=True)
class Choc:
    """Rates are shares: 0.1 for 10 %. Codes are those of socle/branches."""

    carbone: float = 0.0  # currency per tonne of CO2 equivalent, on top of what is already paid
    menages: bool = True  # households pay it too on what they burn
    exonerees: tuple[str, ...] = ()
    production: dict[str, float] = field(default_factory=dict)  # tax on what a branch sells
    consommation: dict[str, float] = field(default_factory=dict)  # tax on what households buy
    droits: dict[str, float] = field(default_factory=dict)  # tariff on imports
    prix_mondiaux: dict[str, float] = field(default_factory=dict)
    productivite: dict[str, float] = field(default_factory=dict)  # 0.05: the same output with 5 % less of everything
    demande_mondiale: dict[str, float] = field(default_factory=dict)
    depense: float = 0.0  # public consumption, in points of GDP
    investissement: float = 0.0  # public works, in points of GDP
    recettes: str = "menages"  # who gets what new taxes bring: `menages`, or `travail` through lower contributions

    def __post_init__(self):
        if self.recettes not in ("menages", "travail"):
            raise ValueError("`recettes` goes to `menages` or `travail`")
        for nom in ("production", "consommation", "droits", "prix_mondiaux", "productivite", "demande_mondiale"):
            if inconnues := set(getattr(self, nom)) - set(BRANCHES):
                raise ValueError(f"unknown branches in `{nom}`: {', '.join(sorted(inconnues))}")
            if any(x <= -1 for x in getattr(self, nom).values()):
                raise ValueError(f"`{nom}` cannot take away 100 % or more")
        if any(x >= 1 for x in self.production.values()):
            raise ValueError("`production` is a share of the price, below 1")
        if inconnues := set(self.exonerees) - set(BRANCHES):
            raise ValueError(f"unknown branches in `exonerees`: {', '.join(sorted(inconnues))}")


@cache
def _brut() -> dict:
    return tomllib.loads((HYPOTHESES / "equilibre.toml").read_text(encoding="utf-8"))


@cache
def lire_reactions() -> dict[str, Reaction]:
    tables = ("tout_de_suite", "procede")
    return {k: Reaction(k, **{**v, "plage": tuple(v["plage"])}) for k, v in _brut().items() if k not in tables}


def lire_choix(changes: dict[str, float] | None = None, tout_de_suite: bool = False) -> Choix:
    valeurs = {k: r.valeur for k, r in lire_reactions().items()}
    if inconnus := set(changes or {}) - set(valeurs):
        raise ValueError(f"unknown choices: {', '.join(sorted(inconnus))}, choose among {', '.join(valeurs)}")
    if any(x < 0 for x in (changes or {}).values()):
        raise ValueError("a choice cannot be negative")
    return Choix(**valeurs | (_brut()["tout_de_suite"] if tout_de_suite else {}) | (changes or {}))


@dataclass(frozen=True)
class Acheteur:
    """Who buys what. Lists follow the order of the products."""

    total: list[float]  # before taxes
    ici: list[float]  # share made in the country
    taxe: float  # taxes on products it already pays, per unit bought
    carbone: list[float]  # tonnes per million bought


@dataclass(frozen=True)
class Economie:
    """The starting year. Products are the branches that make something, then what no branch here makes."""

    annee: int
    branches: list[str]
    produits: list[str]
    entreprises: list[Acheteur]
    usages: dict[str, Acheteur]
    autres: list[float]  # sold, but found in no customer's purchases, less what comes from stocks: kept as it is
    production: list[float]
    travail: list[float]
    capital: list[float]
    procede: list[float]  # tonnes per million made, whatever is burnt

    @property
    def pib(self) -> float:
        ventes = sum(sum(u.total) * (1 + u.taxe) for u in self.usages.values()) + sum(self.autres)
        acheteurs = [*self.entreprises, *self.usages.values()]
        return ventes - sum(x * (1 - s) for a in acheteurs for x, s in zip(a.total, a.ici, strict=True))


def _acheteur(ici: list[float], ailleurs: list[float], taxes: float, tonnes: float, poids: list[float]) -> Acheteur:
    total = [max(0.0, a) + max(0.0, b) for a, b in zip(ici, ailleurs, strict=True)]
    base = sum(map(mul, total, poids))
    return Acheteur(
        total,
        [max(0.0, a) / t if t else 0.0 for a, t in zip(ici, total, strict=True)],
        taxes / sum(total) if sum(total) else 0.0,
        [tonnes * w / base if base else 0.0 for w in poids],
    )


@cache
def lire_economie(pays: str, combustion: float, annee: int | None = None) -> Economie:
    annee = annee or fiche_pays(pays)["annees"][0]
    t, emis = charger(pays, annee), emissions(pays, annee)
    branches = [b for b in BRANCHES if t.comptes[b].production]
    produits = branches + [p for p in t.achats_importes if p not in branches]
    procede, co2 = _brut()["procede"], emis["CO2"]
    # A country that publishes CO2 alone is read with CO2 alone.
    total = emis.get("GHG", co2)
    poids = [{"BZ": 1.0, "CD": 1.0, "DZ": combustion}.get(p, 0.0) for p in produits]

    def lire(ici: dict, ailleurs: dict, taxes: float, tonnes: float, w: list[float]) -> Acheteur:
        return _acheteur([ici.get(p, 0.0) for p in produits], [ailleurs.get(p, 0.0) for p in produits], taxes, tonnes, w)

    entreprises, fixes = [], []
    for b in branches:
        # Power plants burn what they buy from mines, not the electricity they buy from each other.
        w = [x if p == "BZ" else 0.0 for x, p in zip(poids, produits, strict=True)] if b == "DZ" else poids
        ici, ailleurs = ({p: v[b] for p, v in x.items()} for x in (t.ventes, t.achats_importes))
        brule = co2.get(b, 0.0) * (1 - procede.get(b, 0.0))
        a = lire(ici, ailleurs, t.taxes_sur_achats(b), brule, w)
        entreprises.append(a)
        fixes.append(total.get(b, 0.0) - sum(map(mul, a.total, a.carbone)))
    foyers = {"menages": total.get(MENAGES, 0.0)}
    usages = {u: lire(t.demande[u], t.demande_importee[u], t.taxes_sur_demande(u), foyers.get(u, 0.0), poids) for u in USAGES}
    # A stock that shrinks is output sold another year: it is kept as it is too, since no buyer can hold a negative purchase.
    destockage = {b: sum(min(0.0, t.demande[u][b]) for u in USAGES) for b in branches}
    autres = [t.autres_ventes[b] + destockage[b] for b in branches]
    # Output is what customers buy, and capital earns the rest: the table's own rounding errors end there.
    acheteurs = [*entreprises, *usages.values()]
    production = [sum(a.total[i] * a.ici[i] for a in acheteurs) + autres[i] for i in range(len(branches))]
    travail, capital = [], []
    for b, x, a in zip(branches, production, entreprises, strict=True):
        valeur = x - sum(a.total) * (1 + a.taxe)
        travail.append(min(t.comptes[b].salaires, valeur))
        capital.append(valeur - travail[-1])
    if vides := [b for b, k, n in zip(branches, capital, travail, strict=True) if k < -1e-6 or n < 0]:
        raise ValueError(f"branches that earn nothing in {annee}: {', '.join(vides)}")
    unite = [max(0.0, f) / x for f, x in zip(fixes, production, strict=True)]
    return Economie(annee, branches, produits, entreprises, usages, autres, production, travail, capital, unite)


def _moyenne(parts: list[float], prix: list[float], s: float) -> float:
    """Price of a basket of shares `parts` whose goods replace each other with elasticity `s`; every starting price is 1."""
    total = sum(parts)
    if not total:
        return 1.0
    e = _exposant(s)
    return (sum(map(mul, parts, [p**e for p in prix])) / total) ** (1 / e)


def _exposant(s: float) -> float:
    return 1 - s if abs(s - 1) > 1e-6 else 1e-6


@dataclass(frozen=True)
class Equilibre:
    """Relative to the starting year, 1 for no change, unless said otherwise. Lists follow the branches of the economy."""

    economie: Economie
    production: list[float]
    valeur_ajoutee: list[float]  # what work and machines earn there, at household prices
    emplois: list[float]
    salaires: list[float]  # pay of one job, at household prices
    prix: list[float]  # against world prices
    pib: float  # in volume
    revenus: float  # all that work and machines earn, at household prices
    salaire_moyen: float  # at household prices
    consommation: float  # households, in volume
    exportations: float
    importations: float
    prix_menages: float  # against world prices
    emissions: float  # tonnes
    emissions_depart: float
    recettes: float  # new taxes, in millions
    solde: float  # trade balance minus the starting one, over GDP: zero, unless `aversion` leaves it free
    essais: int


@dataclass
class _Etat:
    """What is being looked for."""

    prix: list[float]
    volumes: list[float]
    salaires: list[float]
    loyers: list[float]  # what machines are paid
    niveau: float = 1.0  # households' volume of purchases
    allegement: float = 0.0  # share of wages that new taxes pay in the employers' place

    def vecteur(self) -> list[float]:
        return [*map(log, (*self.prix, *self.volumes, *self.salaires, *self.loyers, self.niveau)), self.allegement]

    @staticmethod
    def lire(v: list[float]) -> "_Etat":
        n = (len(v) - 2) // 4
        x = [exp(y) for y in v[:-1]]
        return _Etat(x[:n], x[n : 2 * n], x[2 * n : 3 * n], x[3 * n : 4 * n], x[-1], v[-1])


class _Marches:
    """One try: from given prices and pay, what buyers ask for, and what prices, pay and output should then have been."""

    def __init__(self, e: Economie, c: Choix, choc: Choc, aversion: float | None = None):
        self.e, self.c, self.choc, self.aversion = e, c, choc, aversion
        self.n, self.m = len(e.branches), len(e.produits)

        def lire(valeurs: dict[str, float]) -> list[float]:
            return [valeurs.get(p, 0.0) for p in e.produits]

        self.monde = [1 + x for x in lire(choc.prix_mondiaux)]
        self.droits = [m * d for m, d in zip(self.monde, lire(choc.droits), strict=True)]  # tariff on one unit
        self.importe = [m + d for m, d in zip(self.monde, self.droits, strict=True)]
        self.taxes, self.gains = lire(choc.production), [1 + x for x in lire(choc.productivite)]
        self.finales, self.etranger = lire(choc.consommation), [1 + x for x in lire(choc.demande_mondiale)]
        self.tonne = [0.0 if b in choc.exonerees else choc.carbone / 1e6 for b in e.branches]
        self.tonne_menages = choc.carbone / 1e6 if choc.menages else 0.0
        self.nrj = [i for i, p in enumerate(e.produits) if p in ENERGIES]
        self.reste = [i for i, p in enumerate(e.produits) if p not in ENERGIES]
        self.fixes = [b in IMMOBILES for b in e.branches]
        self.mu = 1 - _exposant(c.importations)
        self.parts = [([a.total[i] for i in self.nrj], [a.total[i] for i in self.reste]) for a in e.entreprises]

        # Uses whose volume is set. What a point of GDP buys is counted taxes included.
        admin, investi, points = e.usages["administrations"], e.usages["investissement"], e.pib / 100
        cout = sum(admin.total) * (1 + admin.taxe)
        travaux = choc.investissement * points / (1 + investi.taxe)
        self.paniers = {
            "administrations": [q * (1 + choc.depense * points / cout) for q in admin.total],
            "investissement": [q + travaux * (p == TRAVAUX) for q, p in zip(investi.total, e.produits, strict=True)],
        }
        soldes = self._exporter([1.0] * self.n, [1.0] * self.m, [1.0] * self.m)
        importees = sum(q * (1 - s) for a in (*e.entreprises, *e.usages.values()) for q, s in zip(a.total, a.ici, strict=True))
        self.exterieur = importees - sum(soldes)  # what the rest of the world lends, kept as it is

    def _exporter(self, prix: list[float], monde: list[float], etranger: list[float]) -> list[float]:
        x = self.e.usages["exportations"]
        ici = [
            q * s * d * (m / p) ** self.c.exportations
            for q, s, p, m, d in zip(x.total, x.ici, prix, monde, etranger, strict=False)
        ]
        return ici + [q * (1 - s) for q, s in zip(x.total, x.ici, strict=True)]  # then what is imported to be sold abroad

    def _acheter(self, a: Acheteur, quantites: list[float], avant: list[float]) -> tuple[list[float], list[float]]:
        """(home-made, imported) volumes of each product, `avant` being the price of the two together."""
        pente = [q * p**self.mu for q, p in zip(quantites, avant, strict=True)]
        ici = [q * s * v for q, s, v in zip(pente, a.ici, self.vers_ici, strict=False)]
        return ici, [q * (1 - s) * v for q, s, v in zip(pente, a.ici, self.vers_ailleurs, strict=True)]

    def _avant_taxes(self, a: Acheteur) -> list[float]:
        inverse = 1 / (1 - self.mu)
        return [(s * x + (1 - s) * y) ** inverse for s, x, y in zip(a.ici, self.puissances, self.puissances_monde, strict=True)]

    def _paye(self, a: Acheteur, avant: list[float], tonne: float, finales: list[float] | None = None) -> list[float]:
        """Price paid, new taxes included, against the starting one."""
        t = 1 + a.taxe
        if finales:
            return [(p * (t + f) + tonne * g) / t for p, g, f in zip(avant, a.carbone, finales, strict=True)]
        return [p + tonne * g / t for p, g in zip(avant, a.carbone, strict=True)]

    def _entreprise(self, j: int, salaire: float, loyer: float) -> dict:
        """Price and purchases of a branch, per unit it makes."""
        e, c, a = self.e, self.c, self.e.entreprises[j]
        fixe = e.branches[j] in ENERGETICIENS
        avant = self._avant_taxes(a)
        paye = self._paye(a, avant, self.tonne[j])
        nrj, reste = [paye[i] for i in self.nrj], [paye[i] for i in self.reste]
        s1 = 0.0 if fixe else c.energies
        n, k, (e1, e2) = e.travail[j], e.capital[j], self.parts[j]
        p0, p1, p2 = _moyenne([n, k], [salaire, loyer], c.machines), _moyenne(e1, nrj, s1), _moyenne(e2, reste, c.achats)
        poids = [n + k, sum(e2) * (1 + a.taxe), sum(e1) * (1 + a.taxe)]
        # Energy that is a raw material follows output, as in a recipe: it stays out of what can be replaced.
        noyau = _moyenne(poids[:2], [p0, p2], c.fabrication) if fixe else _moyenne(poids, [p0, p2, p1], c.fabrication)
        cout = (sum(poids[:2]) * noyau + poids[2] * p1) / sum(poids) if fixe else noyau
        unite = 1 / e.production[j] / self.gains[j]
        f0, f2 = unite * (noyau / p0) ** c.fabrication, unite * (noyau / p2) ** c.fabrication
        f1 = unite if fixe else unite * (noyau / p1) ** c.fabrication
        quantites = [0.0] * self.m
        for i, q, p in zip(self.nrj, e1, nrj, strict=True):
            quantites[i] = q * f1 * (p1 / p) ** s1
        for i, q, p in zip(self.reste, e2, reste, strict=True):
            quantites[i] = q * f2 * (p2 / p) ** c.achats
        ici, ailleurs = self._acheter(a, quantites, avant)
        return {
            "prix": (cout / self.gains[j] + self.tonne[j] * e.procede[j]) / (1 - self.taxes[j]),
            "ici": ici,
            "ailleurs": ailleurs,
            "tonnes": sum(map(mul, quantites, a.carbone)) + e.procede[j],
            "travail": n * f0 * (p0 / salaire) ** c.machines,
            "machines": k * f0 * (p0 / loyer) ** c.machines,
        }

    def tour(self, x: _Etat) -> tuple[_Etat, dict]:
        e, c, n, v = self.e, self.c, self.n, x.volumes
        self.puissances = [p ** (1 - self.mu) for p in x.prix] + [1.0] * (self.m - n)
        self.puissances_monde = [p ** (1 - self.mu) for p in self.importe]
        self.vers_ici, self.vers_ailleurs = [p**-self.mu for p in x.prix], [p**-self.mu for p in self.importe]
        branches = [
            self._entreprise(j, w * (1 - x.allegement), r) for j, (w, r) in enumerate(zip(x.salaires, x.loyers, strict=True))
        ]
        # What branches add, new and old taxes included, is the country's income.
        revenu = self.exterieur + sum(
            q * (p - sum(map(mul, b["ici"], x.prix)) - sum(map(mul, b["ailleurs"], self.monde)))
            for q, p, b in zip(v, x.prix, branches, strict=True)
        )
        nouvelles = sum(
            q * (self.tonne[j] * b["tonnes"] + self.taxes[j] * x.prix[j] + sum(map(mul, b["ailleurs"], self.droits)))
            for j, (q, b) in enumerate(zip(v, branches, strict=True))
        )
        importees = [sum(q * b["ailleurs"][i] for q, b in zip(v, branches, strict=True)) for i in range(self.m)]
        ventes = self._exporter(x.prix, self.monde, self.etranger)
        finale = [a + b for a, b in zip(e.autres, ventes, strict=False)]
        transit = ventes[n:]
        for i, q in enumerate(transit):
            importees[i] += q
        revenu -= sum(map(mul, e.autres, x.prix))
        for u, panier in self.paniers.items():
            ici, ailleurs = self._acheter(e.usages[u], panier, self._avant_taxes(e.usages[u]))
            finale = [a + b for a, b in zip(finale, ici, strict=True)]
            importees = [a + b for a, b in zip(importees, ailleurs, strict=True)]
            nouvelles += sum(map(mul, ailleurs, self.droits))
            # Old taxes and tariffs come back to those who pay them: the country only spends what it hands to makers.
            revenu -= sum(map(mul, ici, x.prix)) + sum(map(mul, ailleurs, self.monde))
        foyers = e.usages["menages"]
        avant = self._avant_taxes(foyers)
        paye = self._paye(foyers, avant, self.tonne_menages, self.finales)
        prix_menages = _moyenne(foyers.total, paye, c.consommation)
        panier = [q * (prix_menages / p) ** c.consommation for q, p in zip(foyers.total, paye, strict=True)]
        ici, ailleurs = self._acheter(foyers, panier, avant)
        niveau = revenu / (sum(map(mul, ici, x.prix)) + sum(map(mul, ailleurs, self.monde)))
        if self.aversion:  # the world insures them: they only buy less because life here has become dearer
            niveau = prix_menages ** (-1 / self.aversion)
        finale = [a + niveau * b for a, b in zip(finale, ici, strict=True)]
        importees = [a + niveau * b for a, b in zip(importees, ailleurs, strict=True)]
        nouvelles += niveau * (
            self.tonne_menages * sum(map(mul, panier, foyers.carbone))
            + sum(map(mul, map(mul, panier, avant), self.finales))
            + sum(map(mul, ailleurs, self.droits))
        )
        volumes = [f + sum(q * b["ici"][i] for q, b in zip(v, branches, strict=True)) for i, f in enumerate(finale)]
        travail = [q * b["travail"] for q, b in zip(v, branches, strict=True)]
        machines = [q * b["machines"] for q, b in zip(v, branches, strict=True)]
        masse = sum(map(mul, x.salaires, travail))
        total = sum(e.travail)
        reel = masse / sum(travail) / prix_menages
        emplois = _offre(e.travail, x.salaires, c.travail, total * reel**c.offre, [False] * n)
        capital = _offre(e.capital, x.loyers, c.capital, sum(e.capital), self.fixes)
        suivant = _Etat(
            [b["prix"] for b in branches],
            volumes,
            _corriger(x.salaires, travail, emplois, c.travail),
            _corriger(x.loyers, machines, capital, c.capital),
            niveau,
            nouvelles / masse if self.choc.recettes == "travail" else 0.0,
        )
        lu = {
            "nouvelles": nouvelles,
            "emplois": emplois,
            "capital": capital,
            "prix_menages": prix_menages,
            "exportees": sum(ventes),
            "importees": sum(importees),
            "solde": sum(map(mul, ventes, [*x.prix, *self.monde])) - sum(map(mul, importees, self.monde)) + self.exterieur,
            "tonnes": sum(q * b["tonnes"] for q, b in zip(v, branches, strict=True))
            + niveau * sum(map(mul, panier, foyers.carbone)),
            "reel": reel,
        }
        return suivant, lu


def _offre(depart: list[float], paye: list[float], mobilite: float, total: float, fixes: list[bool]) -> list[float]:
    """Where a given total goes: towards the branches that pay more than the others. `fixes` stay where they are."""
    poids = [d * p**mobilite for d, p in zip(depart, paye, strict=True)]
    libre = sum(p for p, f in zip(poids, fixes, strict=True) if not f)
    reste = total - sum(d for d, f in zip(depart, fixes, strict=True) if f)
    return [d if f else p * reste / libre for d, p, f in zip(depart, poids, fixes, strict=True)]


def _corriger(paye: list[float], demande: list[float], offre: list[float], mobilite: float) -> list[float]:
    """Pay rises where more is asked for than offered."""
    pas = 1 / (1 + mobilite)
    return [p * (d / o) ** pas if o else p for p, d, o in zip(paye, demande, offre, strict=True)]


def _resoudre(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    m = [[*ligne, y] for ligne, y in zip(a, b, strict=True)]
    for k in range(n):
        p = max(range(k, n), key=lambda i: abs(m[i][k]))
        m[k], m[p] = m[p], m[k]
        for i in range(k + 1, n):
            f = m[i][k] / m[k][k]
            m[i] = [x - f * y for x, y in zip(m[i], m[k], strict=True)]
    x = [0.0] * n
    for k in reversed(range(n)):
        x[k] = (m[k][n] - sum(map(mul, m[k][k + 1 : n], x[k + 1 :]))) / m[k][k]
    return x


def _accelerer(points: list[list[float]], ecarts: list[list[float]]) -> list[float]:
    """Anderson's method: the mix of the last tries whose errors cancel best."""
    arrivees = [[p + e for p, e in zip(x, y, strict=True)] for x, y in zip(points, ecarts, strict=True)]
    if len(points) == 1:
        return arrivees[0]
    diffs = [[a - b for a, b in zip(ecarts[-1], e, strict=True)] for e in ecarts[:-1]]
    a = [[sum(map(mul, x, y)) for y in diffs] for x in diffs]
    for i in range(len(a)):
        a[i][i] *= 1 + 1e-9
    poids = _resoudre(a, [sum(map(mul, x, ecarts[-1])) for x in diffs])
    dernier = arrivees[-1]
    return [d - sum(w * (d - x[i]) for w, x in zip(poids, arrivees[:-1], strict=True)) for i, d in enumerate(dernier)]


def resoudre(e: Economie, c: Choix, choc: Choc | None = None, aversion: float | None = None) -> Equilibre:
    """Prices, pay and output at which every market clears.

    `aversion` is there to redo studies whose households share every risk with the rest of the world: trade is then left free, and
    households pay nothing themselves for what happens at home, which is no way to judge a reform.
    """
    choc = choc or Choc()
    m = _Marches(e, c, choc, aversion)
    un = [1.0] * len(e.branches)
    v = _Etat(un, list(e.production), un, un).vecteur()
    points, ecarts = [], []
    for essai in range(1, ESSAIS + 1):
        x = _Etat.lire(v)
        try:
            suivant, lu = m.tour(x)
            y = suivant.vecteur()
        except (ValueError, OverflowError, ZeroDivisionError):
            raise ValueError("no equilibrium found: the shock is too large for these choices") from None
        ecart = [b - a for a, b in zip(v, y, strict=True)]
        taille = max(map(abs, ecart))
        if taille < PRECISION:
            break
        points, ecarts = [*points[-MEMOIRE + 1 :], v], [*ecarts[-MEMOIRE + 1 :], ecart]
        v = _accelerer(points, ecarts)
    else:
        raise ValueError("no equilibrium found: the shock is too large for these choices")
    p = lu["prix_menages"]
    gagne = [w * n + r * k for w, n, r, k in zip(x.salaires, lu["emplois"], x.loyers, lu["capital"], strict=True)]
    depart = [n + k for n, k in zip(e.travail, e.capital, strict=True)]
    foyers = e.usages["menages"]
    # Volumes at starting prices, starting taxes included.
    volume = x.niveau * sum(foyers.total) * (1 + foyers.taxe) + sum(e.autres)
    volume += sum(sum(q) * (1 + e.usages[u].taxe) for u, q in m.paniers.items()) - lu["importees"]
    volume += lu["exportees"] * (1 + e.usages["exportations"].taxe)
    exportees = sum(e.usages["exportations"].total)
    tonnes = sum(
        q * u + sum(map(mul, a.total, a.carbone)) for q, u, a in zip(e.production, e.procede, e.entreprises, strict=True)
    ) + sum(map(mul, foyers.total, foyers.carbone))
    return Equilibre(
        economie=e,
        production=[a / b for a, b in zip(x.volumes, e.production, strict=True)],
        valeur_ajoutee=[a / b / p for a, b in zip(gagne, depart, strict=True)],
        emplois=[a / b if b else 1.0 for a, b in zip(lu["emplois"], e.travail, strict=True)],
        salaires=[w / p for w in x.salaires],
        prix=x.prix,
        pib=volume / e.pib,
        revenus=sum(gagne) / sum(depart) / p,
        salaire_moyen=lu["reel"],
        consommation=x.niveau,
        exportations=lu["exportees"] / exportees,
        importations=lu["importees"] / (m.exterieur + exportees),
        prix_menages=p,
        emissions=lu["tonnes"],
        emissions_depart=tonnes,
        recettes=lu["nouvelles"],
        solde=lu["solde"] / e.pib,
        essais=essai,
    )
