"""A sample of French households that finds the published totals again, to count how many a change of rules touches.

Nobody in it is real. Households are drawn at random, then weighted so that incomes by tax bracket, families and recipients of
the main benefits match what the administrations publish. The draw and the weights are frozen in `packs/<code>/foyers/`.
"""

import csv
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from modules.regles.calcul import Calcul, lire_situation
from modules.regles.cas_types import FOYER, JOUR, PACKS, loi_du_pays
from modules.regles.legislation import Legislation

HYPOTHESES = Path(__file__).parents[2] / "hypotheses" / "foyers.toml"
CHAMPS = (
    "poids", "genre", "union", "salaire_1", "salaire_2", "pension_1", "pension_2", "age_1", "age_2", "enfants",
    "autres_1", "autres_2", "capital", "demi_parts", "aide_logement", "effectif_50",
)  # fmt: skip
SEUL, MARIES, CONCUBINS = 0, 1, 2
FAMILIALES = ("allocations_familiales", "complement_familial", "allocation_jeune_enfant", "rentree_scolaire")
PRESTATIONS = (*FAMILIALES, "minimum_vieillesse", "rsa", "prime_activite")
AGE_RSA = 25  # younger people get it only with a child, or after two years of work


@dataclass(frozen=True)
class Menage:
    """One household of the sample, standing for `poids` thousands of them. Wages gross and pensions, per month."""

    poids: float
    genre: str  # seul, aine, famille, heberge (an adult who files alone but lives with others)
    union: int
    salaires: tuple[float, ...]
    pensions: tuple[float, ...]
    ages: tuple[int, ...]
    enfants: tuple[int, ...]
    autres: tuple[float, ...]  # other yearly income, one per adult; the couple's own goes to the first
    capital: float  # yearly, taxed at a flat rate, declared by the first adult
    demi_parts: int  # on top of those of adults and minors, for the first adult: a grown child attached, or once raised alone
    aide_logement: bool
    effectif_50: bool

    @property
    def situation(self) -> str:
        """The four family situations in which benefits are published."""
        if self.union:
            return "couple_enfants" if self.enfants else "couple"
        return "parent_seul" if self.enfants else "seul"

    @property
    def type(self) -> str:
        """The kind of family of modules/menages; its eighth, several generations together, cannot be told here."""
        if self.enfants:
            return "S_C1" if not self.union else "C_C_LT3" if len(self.enfants) < 3 else "C_C_LE3"
        age = "GE65" if max(self.ages) >= 65 else "LT65"
        return f"C_Y_{age}_C0" if self.union else f"S_Y_{age}"

    @property
    def unites(self) -> float:
        """Consumption units: 1, then 0.5 for anyone of 14 or more, 0.3 below."""
        return 0.5 + 0.5 * len(self.ages) + sum(0.5 if a >= 14 else 0.3 for a in self.enfants)


@dataclass(frozen=True)
class Resultat:
    """What the rules give one household: amounts per year, benefits before asking whether they are claimed."""

    foyers: tuple[tuple[float, float, float, float], ...]  # (net income, tax, shares, capital income) of each tax household
    prestations: dict[str, float]
    salaires: float  # taxable wages
    prelevements_salaries: float
    cout_employeur: float
    impot_capital: float

    @property
    def impot(self) -> float:
        return sum(i for _, i, _, _ in self.foyers)


@cache
def hypotheses() -> dict:
    return tomllib.loads(HYPOTHESES.read_text(encoding="utf-8"))


def marges(code: str) -> dict:
    return tomllib.loads((PACKS / code / "foyers" / "marges.toml").read_text(encoding="utf-8"))


def impot_par_revenu(code: str) -> list[dict[str, float]]:
    with (PACKS / code / "foyers" / marges(code)["impot"]["fichier"]).open(encoding="utf-8") as f:
        return [{k: float(v) for k, v in x.items()} for x in csv.DictReader(f)]


def _nombres(texte: str, genre=float) -> tuple:
    return tuple(genre(x) for x in texte.split()) if texte else ()


@cache
def lire_echantillon(code: str = "fr") -> tuple[Menage, ...]:
    with (PACKS / code / "foyers" / "echantillon.csv").open(encoding="utf-8") as f:
        return tuple(depuis_ligne(x) for x in csv.DictReader(f))


def depuis_ligne(x: dict[str, str]) -> Menage:
    n = 2 if int(x["union"]) else 1
    par_adulte = lambda nom, genre=float: tuple(genre(x[f"{nom}_{i}"]) for i in range(1, n + 1))
    return Menage(
        float(x["poids"]), x["genre"], int(x["union"]), par_adulte("salaire"), par_adulte("pension"), par_adulte("age", int),
        _nombres(x["enfants"], int), par_adulte("autres"), float(x["capital"]), int(x["demi_parts"]),
        x["aide_logement"] == "1", x["effectif_50"] == "1",
    )  # fmt: skip


def vers_ligne(m: Menage) -> tuple:
    deux = lambda v: (*v, *([0] * (2 - len(v))))
    return (
        f"{m.poids:.6g}", m.genre, m.union, *deux(m.salaires), *deux(m.pensions), *deux(m.ages),
        " ".join(map(str, m.enfants)), *deux(m.autres), m.capital, m.demi_parts, int(m.aide_logement), int(m.effectif_50),
    )  # fmt: skip


def _calcul(loi: Legislation, m: Menage, adultes: range, enfants: tuple[int, ...], couple: bool, declare_seul: bool) -> Calcul:
    individus = {
        f"adulte {i}": {
            "salaire_brut": m.salaires[i], "pension": m.pensions[i], "age": m.ages[i], "effectif_50": m.effectif_50,
        }
        for i in adultes
    }  # fmt: skip
    individus |= {f"enfant {i}": {"enfant": True, "age": a} for i, a in enumerate(enfants)}
    foyer = {
        "membres": list(individus), "couple": couple, "en_concubinage": declare_seul,
        "autres_revenus": sum(m.autres[i] for i in adultes), "revenus_du_capital": m.capital if 0 in adultes else 0.0,
        "autres_demi_parts": m.demi_parts if 0 in adultes else 0, "aide_ou_sans_loyer": m.aide_logement,
    }  # fmt: skip
    return Calcul(loi, lire_situation(loi, {"individu": individus, "foyer": {FOYER: foyer}}), JOUR)


def appliquer(loi: Legislation, m: Menage) -> Resultat:
    """Benefits look at the household; tax looks at those who file together, so an unmarried couple files twice."""
    tous = range(len(m.ages))
    ensemble = _calcul(loi, m, tous, m.enfants, m.union != SEUL, False)
    if m.union == CONCUBINS:
        fiscaux = [_calcul(loi, m, range(i, i + 1), m.enfants if i == 0 else (), False, True) for i in tous]
    else:
        fiscaux = [ensemble]
    foyers = tuple(
        tuple(c.valeur(x, FOYER) for x in ("revenu_net_global", "impot_sur_le_revenu", "parts", "revenus_du_capital"))
        for c in fiscaux
    )
    capital = sum(c.valeur("impot_sur_le_capital", FOYER) for c in fiscaux)
    annuel = {p: ensemble.valeur(p, FOYER) * (1 if p == "rentree_scolaire" else 12) for p in PRESTATIONS}
    if not m.enfants and max(m.ages) < AGE_RSA:
        annuel["rsa"] = 0.0
    somme = lambda nom: 12 * sum(ensemble.valeur(nom, f"adulte {i}") for i in tous)
    preleve = somme("cotisations_salarie") + somme("csg_crds")
    return Resultat(foyers, annuel, somme("salaire_imposable"), preleve, somme("cout_du_travail"), capital)


def recours(m: Menage, prestation: str, montant: float) -> float:
    """Share of such households that claim what they are owed."""
    h = hypotheses()
    if montant <= 0:
        return 0.0
    if prestation == "rsa":
        return h["recours_rsa"]["central"]
    if prestation == "minimum_vieillesse":
        return h["recours_minimum_vieillesse"]["central"]
    if prestation == "prime_activite":
        p = h["recours_prime"]
        return min(1.0, p[m.situation] * (p["petit"] if montant / 12 / m.unites < 100 else p["grand"]))
    return 1.0  # family benefits come with the birth certificate


def verse(m: Menage, r: Resultat) -> dict[str, float]:
    """Benefits really paid on average, once those who do not claim are left out."""
    return {p: x * recours(m, p, x) for p, x in r.prestations.items()}


@cache
def resultats(code: str = "fr", *reformes: Path) -> tuple[Resultat, ...]:
    loi = loi_du_pays(code, *reformes)
    return tuple(appliquer(loi, m) for m in lire_echantillon(code))
