"""A small DSGE model of France inside the euro area: households and firms choose, look ahead, and know what comes next.

It is of the family of Mélèze (Insee, 2016) and of the models of the ECB and the European Commission, reduced to one country
whose partners do not react. Sizes come from the country's accounts, as for the circuit; choices from hypotheses/dsge.toml.

Everything is a departure from the baseline: volumes and prices in %, amounts in points of a quarter's GDP. Prices and wages
are relative to those of goods made in the country, unless said otherwise. One period is a quarter.
"""

import tomllib
from dataclasses import dataclass, replace
from functools import cache

from modules.circuit.calage import HYPOTHESES, Reaction
from modules.circuit.economie import lire_economie
from modules.circuit.modele import MESURES, Economie
from modules.dsge.resolution import Solution, solution

FINANCEMENTS = {
    "forfait": "un prélèvement égal pour tous",
    "travail": "un impôt sur le travail",
    "depenses": "moins de services publics",
}
VARIABLES = (
    "utilite",  # what one more euro is worth to a household that saves
    "utilite_contraints",
    "conso_epargnants",
    "conso_contraints",
    "consommation",
    "valeur_capital",
    "investissement",
    "capital",
    "loyer_capital",
    "salaire",
    "heures",
    "cout",  # of making one more unit
    "production",
    "inflation",  # of goods made in the country
    "inflation_salaires",
    "ecart_etranger",  # foreign prices over the country's own
    "exportations",
    "taux",
    "avoirs_etranger",
    "capital_public",
    "pib",
    "solde_exterieur",
    "solde_primaire",  # of the public purse, before what repays the debt
    "remboursement",
    "dette",
)
RANG = {v: i for i, v in enumerate(VARIABLES)}
CHOCS = tuple(MESURES)


@dataclass(frozen=True)
class Choix:
    """hypotheses/dsge.toml, where each is described."""

    part_contraints: float
    aversion: float
    habitudes: float
    effort: float
    escompte: float
    prix_figes: float
    salaires_figes: float
    indexation_prix: float
    indexation_salaires: float
    concurrence_biens: float
    concurrence_travail: float
    usure: float
    frein_investissement: float
    substitution_etranger: float
    taux_capital: float
    prime_de_risque: float
    inertie_bce: float
    reaction_bce: float
    poids_zone_euro: float
    remboursement: float
    capital_public: float
    financement: str = "forfait"  # who pays the debt back, in the end

    def __post_init__(self):
        if self.financement not in FINANCEMENTS:
            raise ValueError(f"unknown way to pay « {self.financement} », choose among {', '.join(FINANCEMENTS)}")


@cache
def lire_reactions() -> dict[str, Reaction]:
    brut = tomllib.loads((HYPOTHESES / "dsge.toml").read_text(encoding="utf-8"))
    return {k: Reaction(k, **{**v, "plage": tuple(v["plage"])}) for k, v in brut.items()}


def lire_choix(changes: dict[str, float | str] | None = None) -> Choix:
    valeurs = {k: r.valeur for k, r in lire_reactions().items()}
    if inconnus := set(changes or {}) - set(valeurs) - {"financement"}:
        raise ValueError(f"unknown choices: {', '.join(sorted(inconnus))}, choose among {', '.join(valeurs)}, financement")
    return Choix(**valeurs | (changes or {}))


class _Systeme:
    """Equations written as sums equal to zero: `eq({"consommation": 1, "consommation+": -1, "tva!": 2})`.

    `+` reads the next quarter, `-` the previous one, `!` a measure, in points of GDP that it costs the public purse.
    """

    def __init__(self):
        n = len(VARIABLES)
        self.a, self.b, self.c = ([[0.0] * n for _ in range(n)] for _ in range(3))
        self.d = [[0.0] * len(CHOCS) for _ in range(n)]
        self.i = 0

    def eq(self, *sommes: dict[str, float]) -> None:
        for termes in sommes:
            for cle, v in termes.items():
                if cle.endswith("!"):
                    self.d[self.i][CHOCS.index(cle[:-1])] += v
                elif cle[-1] in "+-":
                    (self.c if cle[-1] == "+" else self.a)[self.i][RANG[cle[:-1]]] += v
                else:
                    self.b[self.i][RANG[cle]] += v
        self.i += 1


def fois(x: float, termes: dict[str, float], temps: str = "") -> dict[str, float]:
    return {k + temps: x * v for k, v in termes.items()}


def plus(*sommes: dict[str, float]) -> dict[str, float]:
    total: dict[str, float] = {}
    for s in sommes:
        for k, v in s.items():
            total[k] = total.get(k, 0.0) + v
    return total


def systeme(e: Economie, c: Choix) -> _Systeme:
    s = _Systeme()
    beta, sigma, h, mu = c.escompte, c.aversion / (1 - c.habitudes), c.habitudes, c.part_contraints
    au_pays = {u: 1 - e.importe[u] - e.taxe[u] for u in e.uses}
    ouverture = {u: e.importe[u] / (e.importe[u] + au_pays[u]) for u in e.uses}
    prive = {u: e.uses[u] for u in ("logement", "entreprises")}
    poids_prive = {u: x / sum(prive.values()) for u, x in prive.items()}
    ouverture_investissement = sum(poids_prive[u] * ouverture[u] for u in prive)
    production = sum(e.uses[u] * au_pays[u] for u in e.uses)
    ventes = c.concurrence_biens / (c.concurrence_biens - 1)
    alpha = 1 - e.remunerations * ventes / production  # share of capital in costs
    profits = production - e.remunerations  # rents of capital and margins, both taxed

    # Measures, turned into what each one meets. A VAT cut bears on what households buy, a corporate tax cut on all profits.
    prix_tva = {"tva!": -1 / e.uses["menages"]}
    prix_conso = {"ecart_etranger": ouverture["menages"]}
    prix_conso_tva = plus(prix_conso, prix_tva)
    prix_invest = {"ecart_etranger": ouverture_investissement}
    prix_public = {"ecart_etranger": ouverture["administrations"]}
    prix_equipement = {"ecart_etranger": ouverture["equipement"]}
    prix_export = {"ecart_etranger": ouverture["exportations"]}
    part_travail = e.salaires_bruts / (e.salaires_bruts + e.autres_revenus)  # the rest of the tax is on other income
    net = 1 - e.taux_menages
    par_travail = 1.0 if c.financement == "travail" else 0.0
    salaire_net = plus(  # taxes on wages, per euro of gross wage left to the household
        {"salaire": 1.0, "impot_menages!": part_travail / (net * e.salaires_bruts)},
        {"remboursement": -par_travail / (net * e.salaires_bruts)},
    )
    cout_travail = {"salaire": 1.0, "cotisations_employeurs!": -1 / e.remunerations}
    services = {"fonctionnement!": 1 / e.uses["administrations"]}
    if c.financement == "depenses":
        services["remboursement"] = -1 / e.uses["administrations"]
    equipement = {"investissement!": 1 / e.uses["equipement"]}
    volumes = {
        "menages": {"consommation": 1.0},
        "logement": {"investissement": 1.0},
        "entreprises": {"investissement": 1.0},
        "administrations": services,
        "equipement": equipement,
        "exportations": {"exportations": 1.0},
    }
    importations = {u: plus(v, {"ecart_etranger": -c.substitution_etranger * (1 - ouverture[u])}) for u, v in volumes.items()}
    chez_nous = {u: plus(v, {"ecart_etranger": c.substitution_etranger * ouverture[u]}) for u, v in volumes.items()}

    # Households that save
    s.eq({"utilite": 1.0, "conso_epargnants": sigma, "conso_epargnants-": -sigma * h}, prix_conso_tva)
    s.eq({"utilite": 1.0, "utilite+": -1.0, "taux": -1.0, "inflation+": 1.0, "avoirs_etranger": c.prime_de_risque})
    # Households that spend what they earn: wages and benefits, which follow consumer prices
    paye, aides = net * e.salaires_bruts, e.prestations
    depense = paye + aides
    s.eq(
        {"utilite_contraints": 1.0, "conso_contraints": sigma, "conso_contraints-": -sigma * h},
        prix_conso_tva,
    )
    s.eq(
        {"conso_contraints": -depense, "heures": paye, "prestations!": 1.0},
        fois(-depense, prix_conso_tva),
        fois(paye, salaire_net),
        fois(aides, prix_conso_tva),
        {"remboursement": -1.0} if c.financement == "forfait" else {},
    )
    part = mu * depense / e.uses["menages"]  # of consumption
    s.eq({"consommation": -1.0, "conso_epargnants": 1 - part, "conso_contraints": part})

    # Capital: its value today is what it will bring, tax paid
    loyer = 1 / beta - 1 + c.usure
    avantage = 1 / (profits * (1 - c.taux_capital))
    s.eq(
        {"valeur_capital": -1.0, "valeur_capital+": beta * (1 - c.usure), "taux": -1.0, "inflation+": 1.0},
        fois(beta * loyer, {"loyer_capital": 1.0}, "+"),
        {"impot_societes!": beta * loyer * avantage},
    )
    s.eq(
        {"investissement": -(1 + beta), "investissement-": 1.0, "investissement+": beta},
        {"valeur_capital": 1 / c.frein_investissement},
        fois(-1 / c.frein_investissement, prix_invest),
    )
    s.eq({"capital": -1.0, "capital-": 1 - c.usure, "investissement": c.usure})
    s.eq({"capital_public": -1.0, "capital_public-": 1 - USURE_PUBLIQUE}, fois(USURE_PUBLIQUE, equipement))

    # Firms
    s.eq({"production": -1.0, "capital-": alpha, "heures": 1 - alpha, "capital_public-": c.capital_public})
    s.eq({"loyer_capital": -1.0, "heures": 1.0, "capital-": -1.0}, cout_travail)
    s.eq(
        {"cout": -1.0, "loyer_capital": alpha, "capital_public-": -c.capital_public},
        fois(1 - alpha, cout_travail),
    )
    k_prix = (1 - c.prix_figes) * (1 - beta * c.prix_figes) / c.prix_figes
    s.eq(
        {"inflation": -1.0 - beta * c.indexation_prix, "inflation-": c.indexation_prix, "inflation+": beta, "cout": k_prix},
    )

    # Wages: set for a while, by people who weigh an hour more against what it buys
    k_salaires = (1 - c.salaires_figes) * (1 - beta * c.salaires_figes)
    k_salaires /= c.salaires_figes * (1 + c.effort * c.concurrence_travail)
    inflation_conso = {"inflation": 1.0, "ecart_etranger": ouverture["menages"], "ecart_etranger-": -ouverture["menages"]}
    # Indexation looks at last quarter's prices of goods made here: the model keeps one lag.
    s.eq(
        {"inflation_salaires": -1.0, "inflation_salaires+": beta, "inflation-": c.indexation_salaires},
        {"inflation": -beta * c.indexation_salaires, "heures": k_salaires * c.effort},
        {"utilite": -k_salaires * (1 - mu), "utilite_contraints": -k_salaires * mu},
        fois(-k_salaires, salaire_net),
    )
    s.eq({"salaire": -1.0, "salaire-": 1.0, "inflation_salaires": 1.0, "inflation": -1.0})

    # The rest of the world: its prices do not move, and it buys more when this country's are lower
    s.eq({"ecart_etranger": -1.0, "ecart_etranger-": 1.0, "inflation": -1.0})
    s.eq({"exportations": -1.0, "ecart_etranger": c.substitution_etranger * (1 - ouverture["exportations"])})
    s.eq(
        {"taux": -1.0, "taux-": c.inertie_bce},
        fois((1 - c.inertie_bce) * c.reaction_bce * c.poids_zone_euro, inflation_conso),
    )
    achats = [fois(e.uses[u] * e.importe[u], x) for u, x in importations.items()]
    s.eq(
        {"solde_exterieur": -1.0},
        fois(e.uses["exportations"], plus(volumes["exportations"], prix_export)),
        *(fois(-1.0, x) for x in achats),
        {"ecart_etranger": -e.importations},
    )
    s.eq({"avoirs_etranger": -1.0, "avoirs_etranger-": 1 / beta, "solde_exterieur": 1.0})

    # What is made is what is bought
    s.eq({"production": -production}, *(fois(e.uses[u] * au_pays[u], x) for u, x in chez_nous.items()))
    s.eq({"pib": -1.0}, *(fois(e.uses[u], x) for u, x in volumes.items()), *(fois(-1.0, x) for x in achats))

    # The public purse, in the country's own prices
    prix = {
        "menages": prix_conso, "logement": prix_invest, "entreprises": prix_invest,
        "administrations": prix_public, "equipement": prix_equipement, "exportations": prix_export,
    }  # fmt: skip
    autres = {"production": production, "salaire": -e.remunerations, "heures": -e.remunerations}  # profits before tax
    s.eq(
        {"solde_primaire": -1.0},
        *({k: -1.0} for k in ("prestations!", "impot_menages!", "cotisations_employeurs!", "tva!", "impot_societes!")),
        *(fois(e.uses[u] * e.taxe[u], plus(volumes[u], prix[u])) for u in e.uses),
        fois(e.cotisations_employeurs + e.taux_menages * e.salaires_bruts, {"salaire": 1.0, "heures": 1.0}),
        fois((e.impot_societes + e.taux_menages * e.autres_revenus) / profits, plus(autres, {"cotisations_employeurs!": 1.0})),
        fois(-e.prestations, prix_conso_tva),
        fois(-e.uses["administrations"], plus({"fonctionnement!": 1 / e.uses["administrations"]}, prix_public)),
        fois(-e.uses["equipement"], plus(equipement, prix_equipement)),
    )
    s.eq({"dette": -1.0, "dette-": 1 / beta, "solde_primaire": -1.0, "remboursement": -1.0})
    s.eq({"remboursement": -1.0, "dette-": c.remboursement})
    return s


USURE_PUBLIQUE = 0.01  # a road lasts longer than a machine


@cache
def resoudre_modele(e_code: str, c: Choix) -> Solution:
    s = systeme(lire_economie(e_code), c)
    if s.i != len(VARIABLES):
        raise AssertionError(f"{s.i} equations for {len(VARIABLES)} unknowns")
    return solution(s.a, s.b, s.c, s.d)


@dataclass(frozen=True)
class Annee:
    """Average of four quarters, as departures from the baseline: % for volumes and prices, points of GDP for balances."""

    pib: float
    emploi: float  # hours
    consommation: float
    investissement: float
    exportations: float
    salaires: float  # real, what is left to the household
    prix_consommation: float
    solde_public: float
    dette: float
    solde_exterieur: float


def _annee(e: Economie, trimestres: list[list[float]], tva: float, impot: float) -> Annee:
    m = [sum(x) / len(trimestres) for x in zip(*trimestres, strict=True)]
    lire = lambda v: m[RANG[v]]
    ouverture = e.importe["menages"] / (1 - e.taxe["menages"])
    prix_relatif = ouverture * lire("ecart_etranger") - tva / e.uses["menages"]
    return Annee(
        pib=lire("pib"),
        emploi=lire("heures"),
        consommation=lire("consommation"),
        investissement=lire("investissement"),
        exportations=lire("exportations"),
        salaires=lire("salaire") + impot - prix_relatif,
        prix_consommation=prix_relatif - lire("ecart_etranger"),  # foreign prices stand still
        solde_public=lire("solde_primaire"),
        dette=trimestres[-1][RANG["dette"]] / 4,
        solde_exterieur=lire("solde_exterieur"),
    )


def simuler(code: str, c: Choix, mesures: dict[str, tuple[float, ...]], annees: int, par_trimestre: bool = False) -> list[Annee]:
    """One entry a year, or a quarter when `par_trimestre`. `mesures`: points of GDP a year after year, positive when they cost the public purse; the last one lasts for ever.

    Everybody learns the whole programme on the first day.
    """
    if inconnues := set(mesures) - set(CHOCS):
        raise ValueError(f"unknown measures: {', '.join(sorted(inconnues))}, choose among {', '.join(CHOCS)}")
    n = max((len(x) for x in mesures.values()), default=1)
    valeur = lambda m, a: mesures[m][min(a, len(mesures[m]) - 1)] if mesures.get(m) else 0.0
    chocs = [[valeur(m, a) for m in CHOCS] for a in range(n) for _ in range(4)]
    e = lire_economie(code)
    x = resoudre_modele(code, c).trajectoire(chocs, 4 * annees)
    part = e.salaires_bruts / (e.salaires_bruts + e.autres_revenus) / ((1 - e.taux_menages) * e.salaires_bruts)
    pas = 1 if par_trimestre else 4
    lire = lambda i: _annee(e, x[i : i + pas], valeur("tva", i // 4), part * valeur("impot_menages", i // 4))
    return [lire(i) for i in range(0, 4 * annees, pas)]


def a_long_terme(code: str, c: Choix, mesures: dict[str, float]) -> Annee:
    e = lire_economie(code)
    x = resoudre_modele(code, c).long_terme([mesures.get(m, 0.0) for m in CHOCS])
    part = e.salaires_bruts / (e.salaires_bruts + e.autres_revenus) / ((1 - e.taux_menages) * e.salaires_bruts)
    return _annee(e, [x], mesures.get("tva", 0.0), part * mesures.get("impot_menages", 0.0))


def avec(c: Choix, **changes) -> Choix:
    return replace(c, **changes)
