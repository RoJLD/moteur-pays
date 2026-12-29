"""Packs built on the OECD's tables, which present every member country's accounts in one format.

A country only supplies its code, its files and what its own statisticians do differently. Figures the OECD does not
publish stay absent: they are never filled in here.
"""

import csv
import io
import json
import re
import time
import urllib.request
from collections.abc import Iterable
from functools import cache, cached_property
from pathlib import Path

from packs.commun import Dossier
from socle.comptes import INSTRUMENTS_EQUILIBRES, RESIDENTS, AnneeAPU, Comptes, Flux

API = "https://sdmx.oecd.org/public/rest/data"
LICENCES = {
    "OCDE": "CC BY 4.0, source à citer : https://www.oecd.org/en/about/terms-conditions.html",
    "FMI": "Réutilisation avec mention de la source : https://www.imf.org/en/about/copyright-and-terms",
    "BEA": "Domaine public (administration fédérale américaine)",
    "Trésor américain": "Domaine public (administration fédérale américaine)",
}

# Table, agency, key. {pays} is the OECD country code; the key is in the path because the OECD's cache ignores filters
# given after the question mark and can answer with another country's data.
TABLES = {
    "pib": ("PIB en valeur, annuel", "OECD.SDD.NAD,DSD_NAMAIN10@DF_TABLE1,2.0", "A.{pays}...B1GQ....XDC.V..T0102"),
    "apu": (
        "Solde, intérêts, recettes et dépenses des administrations publiques, annuel",
        "OECD.SDD.NAD,DSD_NASEC10@DF_TABLE12,1.1",
        "A.{pays}.S13+S1311+S1312+S1313+S1314...B9+D41+OTE+OTR...XDC....",
    ),
    "dette": (
        "Dette publique consolidée en valeur nominale, par instrument, échéance et résidence du créancier, trimestriel",
        "OECD.SDD.NAD,DSD_NASEC20@DF_T7PSD_Q,1.1",
        "Q..{pays}..S13+S1311...L.LE...XDC......INST+RES",
    ),
    "flux_dette": (
        "Endettement net des administrations publiques, consolidé, annuel",
        "OECD.SDD.NAD,DSD_NASEC20@DF_T610GOV_A,1.1",
        "A..{pays}..S13...L.F.F+F2+F3+F4+F6._Z+T.XDC......",
    ),
    "comptes": (
        "Comptes non financiers par secteur, annuel",
        "OECD.SDD.NAD,DSD_NASEC10@DF_TABLE14,1.1",
        "A.{pays}.S1+S11+S12+S13+S1M+S2...B6G+P3+P5+D8+D9+NP+B9...XDC....",
    ),
    "financiers": (
        "Soldes des comptes financiers par secteur, annuel",
        "OECD.SDD.NAD,DSD_NASEC20@DF_T620R_A,1.1",
        "A..{pays}..S11+S12+S13+S1M+S2...N.F.B9F..XDC......",
    ),
    "stocks": (
        "Actifs et passifs financiers par secteur et par instrument, fin d'année",
        "OECD.SDD.NAD,DSD_NASEC20@DF_T720R_A,1.1",
        "A..{pays}..S11+S12+S13+S1M+S2...A+L.LE.F+F1+F2+F3+F4+F5+F511+F52+F6+F7+F8._Z+T.XDC......",
    ),
    "perspectives": (
        "Perspectives économiques de l'OCDE n° {numero}, annuel",  # the edition is asked at each refresh
        "OECD.ECO.MAD,DSD_EO@DF_EO,{version}",
        "{pays}.GDP+NLGQ+IRL+IRS+GGFLQ.A",
    ),
}
FMI = {
    "GGXWDG_NGDP": "Dette publique brute, % du PIB",
    "GGXCNL_NGDP": "Solde public, % du PIB",
    "NGDP_RPCH": "Croissance en volume, %",
    "PCPIPCH": "Inflation, %",
    "PPPGDP": "PIB en valeur, milliards de dollars internationaux",
    "PPPEX": "Taux de conversion en parité de pouvoir d'achat, monnaie nationale par dollar international",
}
MOIS_FMI = {"April": "avril", "October": "octobre"}  # the outlook has two full editions a year
# Columns that qualify an observation without identifying it.
ATTRIBUTS = {"DATAFLOW", "TIME_PERIOD", "OBS_VALUE", "CONF_STATUS", "DECIMALS", "OBS_STATUS", "UNIT_MULT", "CURRENCY",
             "BASE_PER", "METHODOLOGY", "REF_YEAR_PRICE"}  # fmt: skip


# The OECD allows 60 downloads an hour. A single pack stays below; `packs/rafraichir.py`, which asks for them all, sets a
# pause in seconds between two of them.
PAUSE_OCDE = 0.0
_derniere_demande = float("-inf")


def _attendre_ocde() -> None:
    global _derniere_demande
    time.sleep(max(0.0, _derniere_demande + PAUSE_OCDE - time.monotonic()))
    _derniere_demande = time.monotonic()


def telecharger(url: str, accepte: str = "application/json", langue: str = "en") -> str:
    entetes = {"Accept": accepte, "Accept-Language": langue, "User-Agent": "python-urllib"}
    demande = urllib.request.Request(url, headers=entetes)
    for essai in range(3):
        if url.startswith("https://sdmx.oecd.org/"):
            _attendre_ocde()
        try:
            with urllib.request.urlopen(demande, timeout=120) as reponse:
                return reponse.read().decode("utf-8-sig")
        except OSError:
            if essai == 2:
                raise
            time.sleep(5 * (essai + 1))
    raise AssertionError


@cache
def edition_ocde() -> tuple[str, str]:
    """Version and number of the latest Economic Outlook: each edition may come as a new version of the table."""
    url = "https://sdmx.oecd.org/public/rest/dataflow/OECD.ECO.MAD/DSD_EO@DF_EO/latest?references=none&detail=full"
    texte = telecharger(url, "application/vnd.sdmx.structure+xml; version=2.1")
    version = re.search(r'<structure:Dataflow\b[^>]*\bversion="([\d.]+)"', texte)
    numero = re.search(r"Economic Outlook No\.? ?(\d+)", texte)
    if not version or not numero:
        raise RuntimeError("perspectives: the OECD no longer names its latest edition where it did")
    return version[1], numero[1]


def edition_fmi(codes: Iterable[str] = FMI) -> str:
    """Month and year of the IMF publication behind these series of the DataMapper."""
    indicateurs = json.loads(telecharger("https://www.imf.org/external/datamapper/api/v1/indicators"))["indicators"]
    editions = {re.search(r"\((\w+) (\d{4})\)", indicateurs[code]["source"]).groups() for code in codes}
    if len(editions) != 1:
        raise RuntimeError(f"fmi: the series come from several editions, {editions}")
    ((mois, annee),) = editions
    return f"{MOIS_FMI[mois]} {annee}"


def table(nom: str, pays: str, debut: str, tables: dict = TABLES) -> tuple[list[tuple[str, str, str]], dict]:
    titre, flux, cle = tables[nom]
    if "{version}" in flux:
        version, numero = edition_ocde()
        titre, flux = titre.format(numero=numero), flux.format(version=version)
    url = f"{API}/{flux}/{cle.format(pays=pays)}?startPeriod={debut}&dimensionAtObservation=AllDimensions"
    lignes = list(csv.DictReader(io.StringIO(telecharger(url, "application/vnd.sdmx.data+csv; charset=utf-8"))))
    if autres := {x["REF_AREA"] for x in lignes} - {pays}:
        raise RuntimeError(f"{nom}: asked for {pays}, received {autres}")
    champs = [c for c in lignes[0] if c not in ATTRIBUTS]
    # The key names its dimensions, so that reading an extract does not depend on their order.
    observations = [
        (";".join(f"{c}={x[c]}" for c in champs if x[c] not in ("", "_Z", "_T", "_X")), x["TIME_PERIOD"], x["OBS_VALUE"])
        for x in lignes
        if x["TIME_PERIOD"] >= debut
    ]
    source = f"OCDE, jeu {flux.split(',')[1].split('@')[1]}"
    return observations, {"titre": titre, "source": source, "producteur": "OCDE", "licence": LICENCES["OCDE"], "url": url}


def datamapper(
    pays: str, debut: str, codes: dict[str, str] = FMI, titre: str = "Perspectives de l'économie mondiale"
) -> tuple[list[tuple[str, str, str]], dict]:
    """Series of one country in the IMF's DataMapper, all from the publication `titre`."""
    base, observations = "https://www.imf.org/external/datamapper/api/v1", []
    for code in codes:
        valeurs = json.loads(telecharger(f"{base}/{code}/{pays}"))["values"][code][pays]
        observations += [(f"MEASURE={code}", a, str(v)) for a, v in valeurs.items() if a >= debut]
    fiche = {
        "titre": f"{titre}, {edition_fmi(codes)} : " + " ; ".join(codes.values()),
        "source": "FMI, DataMapper",
        "producteur": "FMI",
        "licence": LICENCES["FMI"],
        "url": f"{base}/{'|'.join(codes)}/{pays}",
    }
    return observations, fiche


def rafraichir(dossier: Dossier, pays: str, tables: tuple[str, ...], en_plus: dict | None = None, fmi: bool = True) -> None:
    """Refresh a pack's extracts. `en_plus` maps the name of a national extract to its (observations, entry)."""
    fiches = {}
    for nom in tables:
        fiches[nom] = dossier.figer(nom, *table(nom, pays, "2009"))
    if fmi:
        fiches["fmi"] = dossier.figer("fmi", *datamapper(pays, "2009"))
    for nom, (observations, fiche) in (en_plus or {}).items():
        fiches[nom] = dossier.figer(nom, observations, fiche)
    dossier.ecrire_manifeste(fiches)
    for nom, fiche in fiches.items():
        print(f"{nom}: {fiche['observations']} observations")


class PackOCDE:
    """Turn one country's OECD extracts into the shared accounting base."""

    def __init__(self, racine: Path, pays: str, sous_secteurs: dict[str, str]):
        self.dossier, self.pays, self.sous_secteurs = Dossier(racine), pays, sous_secteurs
        self.manifeste, self.toml = self.dossier.manifeste, self.dossier.toml

    def lire(self, nom: str) -> list[dict]:
        lignes = self.dossier.lire(nom)
        for x in lignes:
            x.update(morceau.split("=", 1) for morceau in x["cle"].split(";"))
        return lignes

    def _serie(self, nom: str, **filtre: str) -> dict[int, float]:
        """One annual series; two different values for a year mean that the filter is too loose."""
        serie: dict[int, float] = {}
        for x in self.lire_une_fois(nom):
            if x["valeur"] is None or any(x.get(c) != v for c, v in filtre.items()):
                continue
            if serie.setdefault(x["annee"], x["valeur"]) != x["valeur"]:
                raise ValueError(f"{nom}: several values for {filtre} in {x['annee']}")
        return serie

    def lire_une_fois(self, nom: str) -> list[dict]:
        if nom not in self._lus:
            self._lus[nom] = self.lire(nom)
        return self._lus[nom]

    @cached_property
    def _lus(self) -> dict[str, list[dict]]:
        return {}

    def _dette(self, secteur: str = "S13", maturite: str = "T") -> dict[str, float]:
        """Gross debt at nominal value without pension liabilities, by quarter. Same scope for every OECD country."""
        totaux: dict[str, float] = {}
        retraites: dict[str, float] = {}
        for x in self.lire_une_fois("dette"):
            if (
                x["SECTOR"] == secteur
                and x.get("MATURITY") == maturite
                and x["DEBT_BREAKDOWN"] == "INST"
                and x["valeur"] is not None
            ):
                if x["INSTR_ASSET"] == "FD4":
                    totaux[x["periode"]] = x["valeur"]
                elif x["INSTR_ASSET"] == "F6":
                    retraites[x["periode"]] = x["valeur"]
        return {p: v - retraites.get(p, 0.0) for p, v in totaux.items()}

    def dette(self, perimetre: str, maturite: str = "T", secteur: str = "S13") -> dict[str, float]:
        """Gross debt at nominal value, by quarter, in one of the scopes of modules/dette_publique/parametres.py."""
        if perimetre == "large":
            return self._dette(secteur, maturite)
        total: dict[str, float] = {}
        for x in self.lire_une_fois("dette"):
            if (
                x["SECTOR"] == secteur
                and x.get("MATURITY") == maturite
                and x["DEBT_BREAKDOWN"] == "INST"
                and x["INSTR_ASSET"] in ("F2", "F3", "F4")
                and x.get("VALUATION") == "N"
                and x["valeur"] is not None
            ):
                total[x["periode"]] = total.get(x["periode"], 0.0) + x["valeur"]
        return total

    def dette_trimestrielle(self) -> dict[str, float]:
        return self._dette()

    def _saisis(self, nom: str) -> dict[int, float]:
        """Figures read on a publisher's page because no extract has them yet, in millions."""
        chemin = self.dossier.racine / "saisis.toml"
        if not chemin.exists():
            return {}
        return {int(a): v * 1e3 for a, v in self.toml("saisis.toml").get(nom, {}).items() if a.isdigit()}

    def _apu(self, perimetre: str = "large") -> dict[int, AnneeAPU]:
        pib = self._serie("pib")
        dette = {int(p[:4]): v for p, v in self.dette(perimetre).items() if p.endswith("-Q4")}
        if perimetre == "large":
            dette |= self._saisis("dette")
        solde, interets = (
            self._serie("apu", SECTOR="S13", TRANSACTION="B9"),
            self._serie("apu", SECTOR="S13", ACCOUNTING_ENTRY="D", TRANSACTION="D41"),
        )
        recettes, depenses = (self._serie("apu", SECTOR="S13", TRANSACTION=t) for t in ("OTR", "OTE"))
        fictifs = self.interets_fictifs()
        ajustements = self.ajustements(solde, perimetre)
        return {
            a: AnneeAPU(
                pib[a], dette[a], solde[a], interets[a] - fictifs.get(a, 0.0), recettes[a], depenses[a],
                ajustements.get(a),
            )
            for a in sorted(set(pib) & set(dette) & set(solde))
        }  # fmt: skip

    def interets_fictifs(self) -> dict[int, float]:
        """Interest counted in the accounts but owed on no debt; none unless a country says otherwise."""
        return {}

    def ecart_statistique(self) -> dict[int, float]:
        """The gap between output and income that a country publishes instead of spreading it; none by default."""
        return {}

    def ajustements(self, solde: dict[int, float], perimetre: str) -> dict[int, float]:
        """Borrowing beyond the deficit: net borrowing in the financial accounts, in the instruments the debt counts."""
        if perimetre == "maastricht":
            series = [self._serie("flux_dette", SECTOR="S13", INSTR_ASSET=i) for i in ("F2", "F3", "F4")]
            return {a: sum(s.get(a, 0.0) for s in series) + solde[a] for a in series[1] if a in solde}
        total, retraites = (self._serie("flux_dette", SECTOR="S13", INSTR_ASSET=i) for i in ("F", "F6"))
        return {a: total[a] - retraites.get(a, 0.0) + solde[a] for a in total if a in solde}

    def _flux(self) -> dict[int, dict[str, Flux]]:
        def v(secteur, operation, sens=None):
            filtre = {"SECTOR": secteur, "TRANSACTION": operation} | ({"ACCOUNTING_ENTRY": sens} if sens else {})
            return self._serie("comptes", **filtre)

        financier = {s: self._serie("financiers", SECTOR=s) for s in (*RESIDENTS, "S2")}
        resultat: dict[int, dict[str, Flux]] = {a: {} for a in sorted(v("S13", "B9")) if a >= 2010}
        for s in RESIDENTS:
            revenu, conso, invest, solde, np = v(s, "B6G"), v(s, "P3"), v(s, "P5"), v(s, "B9"), v(s, "NP")
            retraite = v(s, "D8", "C"), v(s, "D8", "D")
            capital = v(s, "D9", "C"), v(s, "D9", "D")
            for a, annee in resultat.items():
                if capital[0] or capital[1]:
                    transferts = (
                        capital[0].get(a, 0.0)
                        - capital[1].get(a, 0.0)
                        + retraite[0].get(a, 0.0)
                        - retraite[1].get(a, 0.0)
                        - np.get(a, 0.0)
                    )
                else:  # not published by sector: left absent rather than deduced from the balance it should check
                    transferts = None
                annee[s] = Flux(revenu[a], conso.get(a, 0.0), invest[a], transferts, solde[a], financier[s][a])
        etranger = v("S2", "B9")
        nation = v("S1", "B9")
        for a, annee in resultat.items():
            annee["RDM"] = Flux(None, None, None, None, etranger.get(a, -nation[a]), financier["S2"][a])
        return resultat

    def _stocks(self) -> dict:
        stocks: dict = {}
        for x in self.lire_une_fois("stocks"):
            if x["annee"] < 2010:
                continue
            secteur = "RDM" if x["SECTOR"] == "S2" else x["SECTOR"]
            paire = stocks.setdefault(x["annee"], {}).setdefault(secteur, {}).setdefault(x["INSTR_ASSET"], [0.0, 0.0])
            paire[x["ACCOUNTING_ENTRY"] == "L"] = x["valeur"] or 0.0
        return {
            a: {s: {i: tuple(d.get(i, (0.0, 0.0))) for i in ("F", *INSTRUMENTS_EQUILIBRES)} for s, d in secteurs.items()}
            for a, secteurs in sorted(stocks.items())
        }

    def _detenteurs(self, apu: dict[int, AnneeAPU]) -> dict[int, dict[str, float]]:
        """Residents and the rest of the world only: the OECD does not say which residents."""
        fin = [
            x
            for x in self.lire_une_fois("dette")
            if x["SECTOR"] == "S13" and x["periode"].endswith("-Q4") and x["valeur"] is not None
        ]
        etranger, interieur = ({x["annee"]: x["valeur"] for x in fin if x["INSTR_ASSET"] == i} for i in ("FLE", "FLD"))
        retraites = {x["annee"]: x["valeur"] for x in fin if x["INSTR_ASSET"] == "F6" and x.get("MATURITY") == "T"}
        # Pension liabilities are owed to residents and the debt here leaves them out.
        return {
            a: {"non_residents": etranger[a], "residents": interieur[a] - retraites.get(a, 0.0)}
            for a in sorted(etranger)
            if a in apu
        }

    def charger(self, perimetre: str = "large") -> Comptes:
        apu = self._apu(perimetre)
        soldes = {s: self._serie("apu", SECTOR=s, TRANSACTION="B9") for s in self.sous_secteurs}
        dettes = {
            s: {int(p[:4]): v for p, v in self.dette(perimetre, secteur=s).items() if p.endswith("-Q4")}
            for s in self.sous_secteurs
        }
        sous = {a: {s: (soldes[s][a], dettes[s].get(a)) for s in self.sous_secteurs if a in soldes[s]} for a in apu}
        pib = self._serie("pib")
        recents = {
            int(p[:4]): v / pib[int(p[:4])]
            for p, v in self.dette(perimetre).items()
            if p.endswith("-Q4") and int(p[:4]) > max(apu)
        }
        # Who holds the debt is only published for the wider scope.
        detenteurs = self._detenteurs(apu) if perimetre == "large" else {}
        return Comptes(self._flux(), self._stocks(), {}, apu, sous, detenteurs, self.ecart_statistique(), recents)

    def maturites(self, annee: int, perimetre: str = "large") -> tuple[float, float]:
        """Share of the debt issued for a year or less, and share of the longer debt that falls due within a year.

        Falls back on the last year whose breakdown is published.
        """
        courtes, totales = self.dette(perimetre, "S"), self.dette(perimetre)
        periode = max(p for p in courtes if p.endswith("-Q4") and int(p[:4]) <= annee)
        return courtes[periode] / totales[periode], self.part_refinancee(periode)

    def part_refinancee(self, periode: str) -> float:
        proche, loin = self._dette(maturite="LS")[periode], self._dette(maturite="LL")[periode]
        return proche / (proche + loin)
