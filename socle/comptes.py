"""The accounting base every country shares: five sectors, their flows, their stocks, and what must balance.

Amounts are in millions of the national currency.
"""

from dataclasses import dataclass, field

# SNA 2008 / ESA 2010 codes. RDM is the rest of the world, seen from its own side.
SECTEURS = {
    "S1M": "Ménages",
    "S11": "Entreprises",
    "S12": "Banques, assurances et fonds",
    "S13": "Administrations publiques",
    "RDM": "Reste du monde",
}
RESIDENTS = ("S1M", "S11", "S12", "S13")
INSTRUMENTS_QUI_A_QUI = {
    "F3": "Titres de dette",
    "F4": "Crédits",
    "F511": "Actions cotées",
    "F52": "Parts de fonds",
}
# Every asset of these has a liability in front; monetary gold (in F1) has none.
INSTRUMENTS_EQUILIBRES = ("F2", "F3", "F4", "F5", "F6", "F7", "F8")


@dataclass(frozen=True)
class Flux:
    """One sector's year, from income to net lending (+) or borrowing (-)."""

    revenu: float | None
    consommation: float | None
    investissement: float | None
    transferts: float | None  # capital transfers, pension adjustment, non-produced assets
    solde: float  # B9, from the non-financial accounts
    solde_financier: float  # B9F, the same balance seen from the financial accounts

    @property
    def ecart_statistique(self) -> float:
        return self.solde - self.solde_financier

    def erreur_interne(self) -> float | None:
        """Income minus uses must give the published balance."""
        if self.revenu is None or self.transferts is None:
            return None
        return self.revenu - self.consommation - self.investissement + self.transferts - self.solde


@dataclass(frozen=True)
class AnneeAPU:
    pib: float
    dette: float
    solde: float
    interets: float
    recettes: float
    depenses: float
    ajustement_publie: float | None = None


@dataclass
class Comptes:
    flux: dict[int, dict[str, Flux]] = field(default_factory=dict)
    # stocks[year][sector][instrument] = (assets, liabilities)
    stocks: dict[int, dict[str, dict[str, tuple[float, float]]]] = field(default_factory=dict)
    # qui_a_qui[year][instrument][holder][issuer]
    qui_a_qui: dict[int, dict[str, dict[str, dict[str, float]]]] = field(default_factory=dict)
    apu: dict[int, AnneeAPU] = field(default_factory=dict)
    sous_secteurs: dict[int, dict[str, tuple[float, float | None]]] = field(default_factory=dict)  # (balance, debt)
    detenteurs: dict[int, dict[str, float]] = field(default_factory=dict)
    # Some countries publish the gap between output and income (output minus income) rather than spreading it.
    ecart_statistique: dict[int, float] = field(default_factory=dict)
    # Debt over GDP for the years whose government accounts are not out yet.
    ratios_recents: dict[int, float] = field(default_factory=dict)

    @property
    def ratios(self) -> dict[int, float]:
        return {a: x.dette / x.pib for a, x in self.apu.items()} | self.ratios_recents


def erreurs_de_flux(flux: dict[str, Flux], ecart_statistique: float = 0.0) -> dict[str, float]:
    """Gaps in one year's flows, a published statistical discrepancy set aside; all should be zero up to rounding."""
    erreurs = {
        "somme des soldes": sum(f.solde for f in flux.values()) + ecart_statistique,
        "somme des soldes financiers": sum(f.solde_financier for f in flux.values()),
    }
    for code, f in flux.items():
        if (e := f.erreur_interne()) is not None:
            erreurs[f"compte de {code}"] = e
    return erreurs


def erreurs_qui_a_qui(
    matrice: dict[str, dict[str, dict[str, float]]], stocks: dict[str, dict[str, tuple[float, float]]]
) -> dict[str, float]:
    """For each instrument, what holders hold must equal what each issuer owes, and each holder's total its assets.

    A total that includes a withheld figure (None) cannot be checked and is left out.
    """
    erreurs = {}
    for instrument, lignes in matrice.items():
        for emetteur in RESIDENTS:
            detenus = [ligne.get(emetteur, 0.0) for ligne in lignes.values()]
            if None not in detenus:
                erreurs[f"{instrument} émis par {emetteur}"] = sum(detenus) - stocks[emetteur][instrument][1]
        for detenteur in RESIDENTS:
            detenus = list(lignes[detenteur].values())
            if None not in detenus:
                erreurs[f"{instrument} détenu par {detenteur}"] = sum(detenus) - stocks[detenteur][instrument][0]
    return erreurs


def erreurs_de_stocks(stocks: dict[str, dict[str, tuple[float, float]]]) -> dict[str, float]:
    """For each instrument, what all sectors hold must equal what all sectors owe."""
    return {i: sum(s[i][0] - s[i][1] for s in stocks.values()) for i in INSTRUMENTS_EQUILIBRES}
