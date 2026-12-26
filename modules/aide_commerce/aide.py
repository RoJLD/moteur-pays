"""What a country gives as development aid, how much of it leaves the country, to whom it goes, and what its promise would cost."""

from dataclasses import dataclass

from packs.aide_commerce.donnees import DEPENSES, DONATEURS, aide, liens, noms, receveurs, secteurs, vendu

NETS, EQUIVALENT_DON = "1140", "1160"
DEBUT_EQUIVALENT = 2018  # the DAC counts loans for their gift part since then
SUR_PLACE = ("1820", "1500", "1700", "1810")  # spent in the donor country


@dataclass(frozen=True)
class Bilan:
    """One year, in millions of the national currency."""

    pays: str
    annee: int
    total: float
    part_revenu: float  # published, in % of gross national income
    revenu: float
    depenses: dict[str, float]

    @property
    def sur_place(self) -> float:
        """Share of aid spent in the donor country: refugees, students, administration, campaigns."""
        return sum(self.depenses.get(c, 0.0) for c in SUR_PLACE) / self.total

    @property
    def part_calculee(self) -> float:
        return 100 * self.total / self.revenu

    def manque(self, cible: float) -> float:
        """What reaching `cible`, in % of national income, would have cost that year on top."""
        return self.revenu * cible / 100 - self.total


def annees(pays: str) -> list[int]:
    iso = DONATEURS.get(pays)
    if not iso:
        raise ValueError(f"{pays}: no aid described, only for {', '.join(DONATEURS)}")
    return sorted({a for d, mesure, _, unite, a in aide() if (d, mesure, unite) == (iso, "1", "XDC")})


def bilan(pays: str, annee: int | None = None) -> Bilan:
    connues = annees(pays)
    annee = annee or connues[-1]
    if annee not in connues:
        raise ValueError(f"{pays}: no aid in {annee}, only from {connues[0]} to {connues[-1]}")
    iso, flux = DONATEURS[pays], EQUIVALENT_DON if annee >= DEBUT_EQUIVALENT else NETS

    def lire(mesure: str, unite: str = "XDC", flux: str = flux) -> float | None:
        return aide().get((iso, mesure, flux, unite, annee))

    total = lire("1010")
    part = lire("11002", "PT_B5G") if flux == EQUIVALENT_DON else 100 * total / lire("1", flux=NETS)
    hors = ("1", "1010", "11002")
    depenses = {c: v for c in DEPENSES if c not in hors and (v := lire(c)) is not None}
    return Bilan(pays, annee, total, part, lire("1", flux=NETS), depenses)


def est_un_pays(code: str) -> bool:
    return len(code) == 3 and code.isalpha() and code not in ("LDC", "ACP", "LMC", "UMC", "MIC", "OLI", "LIC", "INC")


@dataclass(frozen=True)
class Receveur:
    code: str
    nom: str
    aide: float  # millions of dollars, net payments
    part: float  # of what is given to named countries
    ventes: float  # what the donor sells there, goods, millions of dollars


def premiers_receveurs(pays: str, annee: int, combien: int = 10) -> list[Receveur]:
    lus = {c: v for c, v in receveurs(pays, annee).items() if est_un_pays(c)}
    total = sum(v for v in lus.values() if v > 0)
    rang = sorted(lus.items(), key=lambda x: -x[1])[:combien]
    return [Receveur(c, noms()[c], v, v / total, vendu(DONATEURS[pays], c, annee)) for c, v in rang]


def par_secteur(pays: str, annee: int) -> dict[str, float]:
    """Shares of the aid given directly, by purpose, as committed that year."""
    s = secteurs(pays, annee)
    return {c: v / s["1000"] for c, v in s.items() if c != "1000"}


def part_liee(pays: str) -> tuple[int, float]:
    """Last year known, and share of direct aid that must be spent on the donor's own firms, wholly or partly."""
    annee, lies = liens(pays)
    return annee, (lies.get("530", 0.0) + lies.get("520", 0.0)) / lies["500"]
