"""Packs built on the ECB Data Portal, which holds the same tables for every country of the euro area.

A country only supplies its code, its government subsectors and its producers. The ECB publishes debt in the Maastricht
scope; the wider one, shared with countries outside the euro area, comes from the OECD.
"""

import csv
import io
import tomllib
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from packs.commun import Dossier
from packs.ocde import PackOCDE
from packs.ocde import rafraichir as rafraichir_ocde
from socle.comptes import INSTRUMENTS_QUI_A_QUI, RESIDENTS, AnneeAPU, Comptes, Flux

API = "https://data-api.ecb.europa.eu/service/data"
LICENCE = (
    "Réutilisation libre des statistiques du SEBC, source à citer et valeurs non modifiées : "
    "https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/html/usage_policy.en.html"
)
ANNEES = range(2010, 2026)
INSTRUMENTS = ("F", "F1", "F2", "F3", "F4", "F5", "F511", "F52", "F6", "F7", "F8")
DETENTEURS = {
    "non_residents": ("W1", "S1"),
    "banque_centrale": ("W2", "S121"),
    "banques": ("W2", "S12T"),
    "assurances_fonds": ("W2", "S12P"),
    "menages_entreprises": ("W2", "S1U"),
}
# Position of each dimension in a GFS or QSA key, dataset name included.
DIM = {"zone": 4, "secteur": 5, "contrepartie": 6, "sens": 8, "operation": 9, "instrument": 10, "maturite": 11}


class PackBCE:
    """Turn one euro area country's extracts into the shared accounting base."""

    def __init__(self, racine: Path, pays: str, pays_ocde: str, sous_secteurs: dict[str, str], institut: str, banque: str):
        self.dossier, self.pays, self.sous_secteurs = Dossier(racine), pays, sous_secteurs
        self.producteurs = {"institut": institut, "banque": banque}
        self.manifeste, self.toml = self.dossier.manifeste, self.dossier.toml
        self.ocde = PackOCDE(racine / "ocde", pays_ocde, {})
        self._comptes: dict[str, Comptes] = {}

    # Refreshing the extracts

    def series(self) -> dict:
        """The ECB query behind each extract, for this country."""
        series = tomllib.loads((Path(__file__).parent / "bce_series.toml").read_text(encoding="utf-8"))
        for s in series.values():
            s["cle"] = s["cle"].format(pays=self.pays, etat="+".join(self.sous_secteurs))
            s["producteur"] = s["producteur"].format(**self.producteurs)
        return series

    def _telecharger(self, nom: str, serie: dict) -> tuple[str, dict]:
        url = f"{API}/{serie['flux']}/{serie['cle']}?startPeriod={serie['debut']}&detail=dataonly&format=csvdata"
        with urllib.request.urlopen(url, timeout=120) as reponse:
            lignes = list(csv.DictReader(io.StringIO(reponse.read().decode("utf-8"))))
        if serie.get("q4_seulement"):
            lignes = [x for x in lignes if x["TIME_PERIOD"].endswith("-Q4")]
        fiche = {
            "titre": serie["titre"],
            "source": f"BCE, ECB Data Portal, jeu {serie['flux']}",
            "producteur": serie["producteur"],
            "licence": LICENCE,
            "url": url,
        }
        return nom, self.dossier.figer(nom, ((x["KEY"], x["TIME_PERIOD"], x["OBS_VALUE"]) for x in lignes), fiche)

    def rafraichir(self, tables_ocde: tuple[str, ...], fmi: bool = True) -> None:
        rafraichir_ocde(self.ocde.dossier, self.ocde.pays, tables_ocde, fmi=fmi)
        with ThreadPoolExecutor(4) as pool:
            fiches = dict(pool.map(lambda kv: self._telecharger(*kv), self.series().items()))
        self.dossier.ecrire_manifeste(fiches)
        for nom, fiche in fiches.items():
            print(f"{nom}: {fiche['observations']} observations")

    # Reading them

    def lire(self, nom: str) -> list[dict]:
        """One extract, with the dimensions of its ECB key spelled out."""
        lignes = self.dossier.lire(nom)
        for x in lignes:
            cle = x["cle"].split(".")
            if len(cle) > 11:
                x.update({d: cle[i] for d, i in DIM.items()})
        return lignes

    def _flux(self) -> dict[int, dict[str, Flux]]:
        total, trimestres = defaultdict(float), defaultdict(int)
        for x in self.lire("flux"):
            if x["valeur"] is not None:
                k = (x["annee"], x["zone"], x["secteur"], x["sens"], x["operation"])
                total[k] += x["valeur"]
                trimestres[k] += 1
        incomplets = [k for k, n in trimestres.items() if k[0] in ANNEES and n != 4]
        if incomplets:
            raise ValueError(f"flux.csv: not four quarters for {incomplets[:3]}")
        resultat = {}
        for a in ANNEES:
            annee = {}
            for s in RESIDENTS:

                def v(sens, op, s=s, a=a):
                    return total.get((a, "W0", s, sens, op), 0.0)

                transferts = v("C", "D9") - v("D", "D9") + v("C", "D8") - v("D", "D8") - v("D", "NP")
                annee[s] = Flux(
                    v("B", "B6G"), v("D", "P3"), v("D", "P5"), transferts, total[a, "W0", s, "B", "B9"],
                    total[a, "W0", s, "N", "B9F"],
                )  # fmt: skip
            annee["RDM"] = Flux(None, None, None, None, total[a, "W1", "S1", "B", "B9"], total[a, "W1", "S1", "N", "B9F"])
            resultat[a] = annee
        return resultat

    def _stocks(self) -> tuple[dict, dict]:
        v = {(x["annee"], x["zone"], x["secteur"], x["sens"], x["instrument"]): x["valeur"] or 0.0 for x in self.lire("stocks")}
        stocks = {}
        for a in ANNEES:
            annee = {
                s: {i: (v.get((a, "W0", s, "A", i), 0.0), v.get((a, "W0", s, "L", i), 0.0)) for i in INSTRUMENTS}
                for s in RESIDENTS
            }
            # The rest of the world's assets are what residents owe it, and the reverse.
            annee["RDM"] = {i: (v.get((a, "W1", "S1", "L", i), 0.0), v.get((a, "W1", "S1", "A", i), 0.0)) for i in INSTRUMENTS}
            stocks[a] = annee
        return stocks, v

    def _qui_a_qui(self, stocks: dict, v: dict) -> dict:
        # A series that does not exist is a zero (households issue no shares); an empty value is withheld and stays None,
        # including in the years when the extract leaves it out.
        w2 = {(x["annee"], x["instrument"], x["secteur"], x["contrepartie"]): x["valeur"] for x in self.lire("qui_a_qui")}
        retenus = {k[1:] for k, x in w2.items() if x is None}
        resultat = {}
        for a in ANNEES:
            annee = {}
            for i in INSTRUMENTS_QUI_A_QUI:
                if (a, "W1", "S12", "A", i) not in v:  # the first years are not published by counterpart everywhere
                    continue
                lignes = {
                    d: {e: w2.get((a, i, d, e), None if (i, d, e) in retenus else 0.0) for e in RESIDENTS} for d in RESIDENTS
                }
                for d in RESIDENTS:
                    lignes[d]["RDM"] = v.get((a, "W1", d, "A", i), 0.0)
                lignes["RDM"] = {}
                for e in RESIDENTS:
                    publie = v.get((a, "W1", e, "L", i))
                    if publie is None:
                        # Loans from abroad can be published for the country as a whole, not by borrower: take what is left.
                        detenus = [lignes[d][e] for d in RESIDENTS]
                        publie = None if None in detenus else stocks[a][e][i][1] - sum(detenus)
                    lignes["RDM"][e] = publie
                annee[i] = lignes
            resultat[a] = annee
        return resultat

    def _apu(self) -> tuple[dict, dict, dict]:
        v = {}
        for nom in ("apu", "dette", "ajustement"):
            for x in self.lire(nom):
                if x["valeur"] is not None:
                    cle = (x["zone"], x["secteur"], x["contrepartie"], x["sens"], x["operation"], x["maturite"], x["annee"])
                    v[cle] = x["valeur"]

        def f(sens, op, a, secteur="S13"):
            return v["W0", secteur, "S1", sens, op, "_Z", a]

        def dette(a, zone="W0", secteur="S13", contrepartie="S1"):
            return v[zone, secteur, contrepartie, "L", "LE", "T", a]

        apu = {
            a: AnneeAPU(
                f("B", "B1GQ", a, "S1"), dette(a), f("B", "B9", a), f("D", "D41", a), f("C", "OTR", a), f("D", "OTE", a),
                v.get(("W0", "S13", "S1", "N", "GDXB9", "_Z", a)),
            )
            for a in range(2009, 2026)
        }  # fmt: skip
        sous = {a: {s: (f("B", "B9", a, s), dette(a, secteur=s)) for s in self.sous_secteurs} for a in ANNEES}
        detenteurs = {a: {n: dette(a, zone=z, contrepartie=c) for n, (z, c) in DETENTEURS.items()} for a in ANNEES}
        return apu, sous, detenteurs

    def charger(self, perimetre: str = "maastricht") -> Comptes:
        if perimetre not in self._comptes:
            self._comptes[perimetre] = self._charger(perimetre)
        return self._comptes[perimetre]

    def _charger(self, perimetre: str) -> Comptes:
        if perimetre == "large":
            c = self.charger()
            dette = {int(p[:4]): v for p, v in self.ocde.dette("large").items() if p.endswith("-Q4")}
            ajustements = self.ocde.ajustements({a: x.solde for a, x in c.apu.items()}, "large")
            apu = {a: replace(x, dette=dette[a], ajustement_publie=ajustements.get(a)) for a, x in c.apu.items() if a in dette}
            # Who holds the debt and which administration owes it are published in the Maastricht scope only.
            return replace(c, apu=apu, sous_secteurs={}, detenteurs={})
        stocks, v = self._stocks()
        apu, sous, detenteurs = self._apu()
        return Comptes(self._flux(), stocks, self._qui_a_qui(stocks, v), apu, sous, detenteurs)

    def maturites(self, annee: int, perimetre: str = "maastricht") -> tuple[float, float]:
        """Share of the debt issued for a year or less, and share of the longer debt that falls due within a year."""
        prefixe = f"GFS.A.N.{self.pays}.W0.S13.S1."
        v = {x["maturite"]: x["valeur"] for x in self.lire("dette") if x["annee"] == annee and x["cle"].startswith(prefixe)}
        courte, refinancee = v["S"] / v["T"], (v["TS"] - v["S"]) / (v["T"] - v["S"])
        if perimetre == "large":
            courte = self.ocde.dette("large", "S")[f"{annee}-Q4"] / self.ocde.dette("large")[f"{annee}-Q4"]
        return courte, refinancee

    def dette_trimestrielle(self) -> dict[str, float]:
        return {x["periode"]: x["valeur"] for x in self.lire("dette_trim")}
