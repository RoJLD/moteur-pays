"""Packs built on the IMF's public finance statistics, for the countries that send the OECD no sector accounts.

Two publications of the IMF fit together, because both count what the government statistics manual counts. The Fiscal
Monitor gives every country's debt and balances up to the latest year, as shares of GDP. The Government Finance Statistics
give the amounts behind them by level of government, a few years later. Amounts in national currency come from the shares
and from the GDP of the OECD's outlook, which covers the large economies outside the OECD.

Neither says anything of households, companies and banks: those accounts stay empty here.
"""

import json
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import quote

from packs.ocde import LICENCES, PackOCDE, datamapper, rafraichir, telecharger
from socle.comptes import AnneeAPU, Comptes

DEBUT = "2010"
MONITEUR = {
    "G_XWDG_G01_GDP_PT": "Dette publique brute, % du PIB",
    "GGXCNL_G01_GDP_PT": "Solde public, % du PIB",
    "GGR_G01_GDP_PT": "Recettes, % du PIB",
    "G_X_G01_GDP_PT": "Dépenses, % du PIB",
}
# The IMF's own data service is not needed: DBnomics republishes its files unchanged, with the same codes.
MIROIR = "https://api.db.nomics.world/v22/series/IMF"
DETTE = ("F2", "F3", "F4")  # deposits, securities, loans


def statistiques(
    jeu: str, titre: str, pays: str, dimensions: dict[str, Iterable[str]], debut: str = DEBUT
) -> tuple[list[tuple[str, str, str]], dict]:
    """Observations of one dataset of the Government Finance Statistics, in billions of the national currency."""
    filtre = {"REF_AREA": [pays], "UNIT_MEASURE": ["XDC"]} | {c: list(v) for c, v in dimensions.items()}
    url = f"{MIROIR}/{jeu}?observations=1&limit=1000&dimensions={quote(json.dumps(filtre))}"
    reponse = json.loads(telecharger(url))
    series = reponse["series"]
    if series["num_found"] > len(series["docs"]):
        raise RuntimeError(f"{jeu}: {series['num_found']} series, {len(series['docs'])} received")
    if autres := {x["dimensions"]["REF_AREA"] for x in series["docs"]} - {pays}:
        raise RuntimeError(f"{jeu}: asked for {pays}, received {autres}")
    observations = [
        (";".join(f"{c}={v}" for c, v in x["dimensions"].items() if c not in ("FREQ", "UNIT_MEASURE")), a, str(v))
        for x in series["docs"]
        for a, v in zip(x["period"], x["value"], strict=True)
        if a >= debut and v != "NA"
    ]
    fiche = {
        "titre": titre,
        "source": f"FMI, statistiques de finances publiques, jeu {jeu}, repris par DBnomics le {reponse['dataset']['indexed_at'][:10]}",
        "producteur": "FMI",
        "licence": LICENCES["FMI"],
        "url": url,
    }
    return observations, fiche


def rafraichir_fmi(dossier, iso3: str, iso2: str) -> None:
    rafraichir(
        dossier,
        iso3,
        ("perspectives",),
        {
            "moniteur": datamapper(iso3, DEBUT, MONITEUR, "Moniteur des finances publiques"),
            "administrations": statistiques(
                "GFSMAB",
                "Recettes, dépenses, intérêts et solde de chaque niveau d'administration, annuel",
                iso2,
                {"REF_SECTOR": ("S13", "S1311", "S1312", "S1313"), "CLASSIFICATION": ("G1__Z", "G2M__Z", "G24__Z", "GNLB__Z")},
            ),
            "endettement": statistiques(
                "GFSIBS",
                "Dettes des administrations par instrument et résidence du créancier, encours et emprunts nets, annuel",
                iso2,
                {
                    "REF_SECTOR": ("S13",),
                    "GFS_STO": ("G33", "G63"),
                    "INSTRUMENT_AND_ASSETS_CLASSIFICATION": DETTE,
                    "COUNTERPART_AREA": ("W0_S1", "W1_S1", "W2_S1"),
                },
            ),
            "avoirs": statistiques(
                "GFSIBS",
                "Dépôts et prêts que possèdent les administrations, encours, annuel",
                iso2,
                {
                    "REF_SECTOR": ("S13",),
                    "GFS_STO": ("G62",),
                    "INSTRUMENT_AND_ASSETS_CLASSIFICATION": ("F2", "F4"),
                    "COUNTERPART_AREA": ("W0_S1",),
                },
            ),
        },
    )


class PackFMI(PackOCDE):
    """Turn one country's IMF extracts into the shared accounting base.

    `saisis.toml` holds what no extract has yet: `[interets]`, and `[maturites]` since the IMF does not say when debt falls due.
    """

    def __init__(self, racine: Path, sous_secteurs: dict[str, str]):
        super().__init__(racine, "", sous_secteurs)

    def _pib(self) -> dict[int, float]:
        return {a: v / 1e6 for a, v in self._serie("perspectives", MEASURE="GDP").items()}

    def _montants(self, code: str) -> dict[int, float]:
        """A share of GDP from the Fiscal Monitor, turned into millions."""
        pib = self._pib()
        return {a: v / 100 * pib[a] for a, v in self._serie("moniteur", MEASURE=code).items() if a in pib}

    def _niveau(self, secteur: str, poste: str) -> dict[int, float]:
        serie = self._serie("administrations", REF_SECTOR=secteur, CLASSIFICATION=f"{poste}__Z")
        return {a: v * 1e3 for a, v in serie.items()}

    def _emprunts(self, stock_ou_flux: str, creancier: str) -> dict[int, float]:
        """Debt (G63) or net borrowing (G33) in the instruments that debt counts, owed to one kind of creditor."""
        total: dict[int, float] = {}
        for i in DETTE:
            filtre = {"GFS_STO": stock_ou_flux, "INSTRUMENT_AND_ASSETS_CLASSIFICATION": i, "COUNTERPART_AREA": creancier}
            for a, v in self._serie("endettement", **filtre).items():
                total[a] = total.get(a, 0.0) + v * 1e3
        return total

    def avoirs(self, instrument: str) -> dict[int, float]:
        """What the government holds in deposits (F2) or has lent (F4), share of GDP."""
        pib, encours = self._pib(), self._serie("avoirs", INSTRUMENT_AND_ASSETS_CLASSIFICATION=instrument)
        return {a: v * 1e3 / pib[a] for a, v in encours.items() if a in pib}

    def dette_trimestrielle(self) -> dict[str, float]:
        """The Fiscal Monitor is yearly: only the last quarter of each year is known."""
        return {f"{a}-Q4": x.dette for a, x in self._apu().items()}

    def _apu(self, perimetre: str = "large") -> dict[int, AnneeAPU]:
        pib, interets = self._pib(), self._niveau("S13", "G24") | self._saisis("interets")
        dette, solde, recettes, depenses = (self._montants(code) for code in MONITEUR)
        emprunts = self._emprunts("G33", "W0_S1")
        return {
            a: AnneeAPU(
                pib[a], dette[a], solde[a], interets[a], recettes[a], depenses[a],
                emprunts[a] + solde[a] if a in emprunts else None,
            )
            for a in sorted(interets.keys() & dette.keys())
        }  # fmt: skip

    def charger(self, perimetre: str = "large") -> Comptes:
        apu = self._apu(perimetre)
        soldes = {s: self._niveau(s, "GNLB") for s in self.sous_secteurs}
        sous = {a: {s: (v[a], None) for s, v in soldes.items() if a in v} for a in apu}
        etranger, interieur = self._emprunts("G63", "W1_S1"), self._emprunts("G63", "W2_S1")
        detenteurs = {a: {"non_residents": etranger[a], "residents": interieur[a]} for a in etranger if a in apu}
        return Comptes(apu=apu, sous_secteurs=sous, detenteurs=detenteurs)

    def maturites(self, annee: int, perimetre: str = "large") -> tuple[float, float]:
        m = self.toml("saisis.toml")["maturites"]
        return m["courte"] / 100, m["refinancee"] / 100
