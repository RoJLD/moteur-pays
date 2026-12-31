"""Firms that buy from each other, borrow, and fail when their cash runs out: chains of unpaid bills, lost orders and bank losses.

About 7,000 firms stand for the two million of eight sectors. Each has its size, margin, cash, debt and customers. Every quarter it
sells, pays, borrows if its bank accepts, and fails if it cannot pay. A failure costs its suppliers their bills and part of their
orders, and its bank part of the loan. A competitor then takes its place. Two runs share the same luck, so that they differ by the
shock alone.

Published sizes, margins, cash and equity come from packs/<country>/entreprises; what is not published is a choice of
hypotheses/faillites.toml.
"""

import random
import tomllib
from bisect import bisect_left
from dataclasses import dataclass, field, replace
from functools import cache
from itertools import accumulate
from math import exp
from operator import itemgetter, mul
from pathlib import Path

from modules.circuit.calage import Reaction
from packs.commun import Dossier
from packs.ocde_branches import charger

HYPOTHESES = Path(__file__).parents[2] / "hypotheses"
PACKS = Path(__file__).parents[2] / "packs"
TAILLES = 4
TIRAGES = (550, 220, 80, 25)  # firms drawn in each sector, by size
RODAGE = 12  # quarters run before anything is counted, so that cash, equity and margins fit together
CLIENTS = (1, 2, 4, 6)
IMPOT = 0.25
USURE = 0.5  # share of usual investment that only replaces what wears out
QUARTILE = 0.6745  # of a bell curve


@dataclass(frozen=True)
class Choix:
    """hypotheses/faillites.toml, where each is described."""

    decouvert: float
    persistance: float
    dispersion_tresorerie: float
    dispersion_fonds_propres: float
    remboursement: float
    renouvellement: float
    ajustement_emploi: float
    clients_micro: float
    factures_recuperees: float
    commandes_perdues: float
    distribution: float
    taux_revises: float
    credit_refuse: float
    secours_grandes: float
    secours: tuple[
        tuple[str, float], ...
    ]  # sector -> share of micro firms out of cash that their owners save, or close without a court


@dataclass(frozen=True)
class Choc:
    """What hits firms, quarter after quarter; the last value holds on."""

    demande: dict[str, tuple[float, ...]] = field(default_factory=dict)  # sector -> final demand in %; "tous" for all
    taux: float = 0.0  # points on loans
    banques: float = 0.0  # points of banks' own funds lost at once
    # What a reform changes for every firm, in %: what an hour of work costs it, the price it sells at, its corporate tax.
    travail: tuple[float, ...] = (0.0,)
    prix: tuple[float, ...] = (0.0,)
    impot: tuple[float, ...] = (0.0,)
    chaines: bool = True  # False: failures cost suppliers nothing, to measure what chains add

    def demande_de(self, secteur: str, t: int) -> float:
        serie = self.demande.get(secteur, self.demande.get("tous", (0.0,)))
        return _a(serie, t)


def _a(serie: tuple[float, ...], t: int) -> float:
    return serie[min(t, len(serie) - 1)] / 100


SANS_CHOC = Choc()


@dataclass(frozen=True)
class Trimestre:
    defaillances: dict[tuple[str, int], float]  # (sector, size) -> firms
    emplois: float  # thousands of jobs in the firms that failed
    credits: float  # billions owed to banks by the firms that failed
    impayes: float  # billions of bills lost by suppliers
    activite: float  # sales, in % of normal
    solidite: float  # banks' own funds over weighted assets, in %
    decouverts: float  # share of firms below zero cash, in %

    @property
    def total(self) -> float:
        return sum(self.defaillances.values())


@cache
def _brut() -> dict:
    return tomllib.loads((HYPOTHESES / "faillites.toml").read_text(encoding="utf-8"))


@cache
def lire_reactions() -> dict[str, Reaction]:
    return {k: Reaction(k, **{**v, "plage": tuple(v["plage"])}) for k, v in _brut().items() if k != "secours"}


def lire_choix(changes: dict[str, float] | None = None) -> Choix:
    valeurs = {k: r.valeur for k, r in lire_reactions().items()}
    secours = tuple(_brut()["secours"]["valeurs"].items())
    if inconnus := set(changes or {}) - set(valeurs):
        raise ValueError(f"unknown choices: {', '.join(sorted(inconnus))}, choose among {', '.join(valeurs)}")
    return Choix(**valeurs | (changes or {}), secours=secours)


@cache
def lire_fiche(pays: str) -> dict:
    return Dossier(PACKS / pays / "entreprises").toml("entreprises.toml")


@cache
def debouches(pays: str) -> dict[str, dict[str, float]]:
    """{sector: {buying sector: share of its sales}}. What is missing goes to households, public bodies, exports, investment, others."""
    t, secteurs = charger(pays), lire_fiche(pays)["secteurs"]
    sortie = {}
    for k, s in secteurs.items():
        production = sum(t.comptes[b].production for b in s["branches"])
        ventes = {j: sum(t.ventes[b][c] for b in s["branches"] for c in x["branches"]) for j, x in secteurs.items()}
        sortie[k] = {j: v / production for j, v in ventes.items()}
    return sortie


@dataclass
class _Entreprise:
    secteur: str
    taille: int
    poids: float  # firms it stands for
    va: float  # millions a year, as all amounts
    ca: float
    emplois: float
    bilan: float
    marge: tuple[float, float, float]
    clients: list[tuple[int, float]]  # (rank, share of its sales)
    autres_ventes: float  # share of sales that goes to no firm here
    tresorerie_type: float
    fonds_propres_type: float
    dette_type: float
    investissement: float
    # What changes over time.
    humeur: float = 0.0  # where its margin stands, on a bell curve
    tresorerie: float = 0.0
    besoin: float = 0.0
    fonds_propres: float = 0.0
    dette: float = 0.0
    effectif: float = 1.0  # over normal
    vide: float = 0.0  # share of its purchases that no one makes any more


def _marge(e: _Entreprise) -> float:
    bas, milieu, haut = e.marge
    return (milieu + e.humeur * ((haut - milieu) if e.humeur > 0 else (milieu - bas)) / QUARTILE) / 100


def _creer(e: _Entreprise, c: Choix, r: random.Random) -> None:
    """A balance sheet drawn around the published medians, for a firm at the start or for the one that replaces a failure."""
    e.humeur = r.gauss(0, 1)
    e.tresorerie = e.besoin = e.tresorerie_type * exp(r.gauss(0, c.dispersion_tresorerie))
    part = min(0.95, e.fonds_propres_type + r.gauss(0, c.dispersion_fonds_propres / 100))
    e.fonds_propres = part * e.bilan
    e.dette = e.dette_type * (1 - part) * e.bilan
    e.effectif = 1.0


@cache
def _peupler(pays: str, c: Choix, graine: int) -> tuple[_Entreprise, ...]:
    r, fiche, ventes = random.Random(graine), lire_fiche(pays), debouches(pays)
    secteurs, z_, total = fiche["secteurs"], fiche["tailles"], fiche["total"]
    ca_grandes = sum(s["ca"] * s["parts_ca"][3] for s in secteurs.values())
    eti = sum(s["nombre"] * s["parts_nombre"][2] / 100 for s in secteurs.values())
    marge_tous, cash_tous, propres_tous = (1.8, 16.0, 33.4), 53.3, 43.7  # the same source, all firms together
    entreprises: list[_Entreprise] = []
    for k, s in secteurs.items():
        nombres = [
            s["nombre"] * s["parts_nombre"][0] / 100,
            s["nombre"] * s["parts_nombre"][1] / 100,
            s["nombre"] * s["parts_nombre"][2] / 100 * z_["nombre"][2] / eti,  # rounded to 0.1 % in the source
            z_["nombre"][3] * s["ca"] * s["parts_ca"][3] / ca_grandes,
        ]
        for z in range(TAILLES):
            n = max(1, min(TIRAGES[z], round(1000 * nombres[z])))
            tailles = [exp(r.gauss(0, z_["dispersion"][z])) for _ in range(n)]
            va = total["valeur_ajoutee"] * 1000 * s["va"] / 100 * s["parts_va"][z] / 100
            ca = total["chiffre_affaires"] * 1000 * s["ca"] / 100 * s["parts_ca"][z] / 100
            emplois = total["salaries"] * s["emploi"] / 100 * s["parts_emploi"][z] / 100
            poids = 1000 * nombres[z] / n
            bilan = 10845.3 * z_["passif"][z] / 100 / (total["chiffre_affaires"] * _part_ca(fiche, z))
            for x in tailles:
                p = x / sum(tailles) / poids
                entreprises.append(
                    _Entreprise(
                        secteur=k,
                        taille=z,
                        poids=poids,
                        va=va * p,
                        ca=ca * p,
                        emplois=emplois * p,
                        bilan=bilan * ca * p,
                        marge=tuple(a + b - m for a, b, m in zip(s["marge"], z_["marge"][z], marge_tous, strict=True)),
                        clients=[],
                        autres_ventes=1 - sum(ventes[k].values()),
                        tresorerie_type=s["tresorerie"] * z_["tresorerie"][z] / cash_tous / 365 * ca * p,
                        fonds_propres_type=(s["fonds_propres"] + z_["fonds_propres"][z] - propres_tous) / 100,
                        dette_type=0.0,
                        investissement=z_["investissement"][z] / 100,
                    )
                )
    # Loans of each size add up to what banks lend it.
    for z in range(TAILLES):
        membres = [e for e in entreprises if e.taille == z]
        assiette = sum(e.poids * e.bilan * (1 - e.fonds_propres_type) for e in membres)
        for e in membres:
            e.dette_type = 1000 * z_["credits"][z] / assiette
    # Customers: drawn in each sector as often as they buy, the first weighing most.
    rangs, cumul = {}, {}
    for k in secteurs:
        rangs[k] = [i for i, e in enumerate(entreprises) if e.secteur == k]
        cumul[k] = list(accumulate(entreprises[i].poids * entreprises[i].ca for i in rangs[k]))
    for i, e in enumerate(entreprises):
        parts, n = ventes[e.secteur], round(c.clients_micro * CLIENTS[e.taille])
        poids_clients = [1 / (x + 1) for x in range(n)]
        acheteurs = r.choices(list(parts), weights=list(parts.values()), k=n)
        for secteur, x in zip(acheteurs, poids_clients, strict=True):
            j = rangs[secteur][min(bisect_left(cumul[secteur], r.random() * cumul[secteur][-1]), len(rangs[secteur]) - 1)]
            if j != i:
                e.clients.append((j, x / sum(poids_clients) * (1 - e.autres_ventes)))
        e.autres_ventes = 1 - sum(x for _, x in e.clients)
        _creer(e, c, r)
    return tuple(entreprises)


def _part_ca(fiche: dict, z: int) -> float:
    return (0.126, 0.213, 0.293, 0.362)[z]


def simuler(pays: str, c: Choix, choc: Choc = SANS_CHOC, trimestres: int = 12, graine: int = 1) -> list[Trimestre]:
    """The shock starts with the first quarter returned."""
    fiche = lire_fiche(pays)
    if inconnus := set(choc.demande) - set(fiche["secteurs"]) - {"tous"}:
        raise ValueError(f"unknown sectors: {', '.join(sorted(inconnus))}, choose among tous, {', '.join(fiche['secteurs'])}")
    entreprises = [replace(e) for e in _peupler(pays, c, graine)]
    b, factures = fiche["banques"], fiche["factures"]
    creances = factures["clients"] / 365 / _part_entre_entreprises(entreprises)
    hasard, secours = random.Random(graine + 1), dict(c.secours)
    reste = c.persistance**0.25
    bruit = (1 - reste * reste) ** 0.5
    part_perdue, impaye = b["couverture"] / 100, creances * (1 - c.factures_recuperees)
    rangs, parts = [itemgetter(*(j for j, _ in e.clients)) for e in entreprises], [[x for _, x in e.clients] for e in entreprises]
    activite, tombees = [1.0] * len(entreprises), [False] * len(entreprises)
    exces, normales, pertes_passees = 0.0, [], []
    sortie: list[Trimestre] = []
    for t in range(-RODAGE, trimestres):
        en_cours = choc if t >= 0 else SANS_CHOC
        solidite = 100 * b["fonds_propres"] / b["actifs_ponderes"] - exces - en_cours.banques
        perdus = 100 * b["fonds_propres"] / b["actifs_ponderes"] - solidite
        pertes_passees.append(perdus)
        # Lending falls once for each point lost: loans that come due are refused for a year, and overdrafts stay smaller.
        recente = perdus - (pertes_passees[-5] if len(pertes_passees) > 4 else 0.0)
        volonte = min(1.0, max(0.0, 1 - c.credit_refuse / 100 / c.remboursement * recente))
        ouverture = max(0.0, 1 - c.credit_refuse / 100 * max(0.0, perdus))
        # New loans, and floating ones, carry the shock.
        revises = min(1.0, c.taux_revises + c.remboursement * max(0, t) / 4)
        taux = (b["taux"] + en_cours.taux * revises) / 400
        demande = {k: 1 + en_cours.demande_de(k, max(t, 0)) for k in fiche["secteurs"]}
        travail, prix, impots = (1 + _a(x, max(t, 0)) for x in (en_cours.travail, en_cours.prix, en_cours.impot))
        achats = [x * (1 - e.vide) for x, e in zip(activite, entreprises, strict=True)]
        quelqu_un = choc.chaines and any(tombees)
        suivante, nouvelles = [], []
        comptes: dict[tuple[str, int], float] = {}
        emplois = credits = impayes = ventes = normal = negatifs = nombre = 0.0
        for i, e in enumerate(entreprises):
            e.humeur = reste * e.humeur + bruit * hasard.gauss(0, 1)
            chance = hasard.random()
            a = e.autres_ventes * demande[e.secteur] + sum(map(mul, parts[i], rangs[i](achats)))
            perte = sum(map(mul, parts[i], rangs[i](tombees))) * impaye * e.ca if quelqu_un else 0.0
            suivante.append(a)
            e.effectif += c.ajustement_emploi * (a - e.effectif)
            m = _marge(e)
            ebe = e.va / 4 * (a * prix - (1 - m) * e.effectif * travail)
            interets = taux * (e.dette + max(0.0, -e.tresorerie))
            usure = USURE * e.investissement * e.va / 4
            impot = IMPOT * impots * max(0.0, ebe - interets - usure)
            saine = e.fonds_propres > 0
            renouvele = volonte * (1.0 if saine else c.renouvellement)
            rendu = e.dette * c.remboursement / 4 * (1 - renouvele)
            e.dette -= rendu
            e.tresorerie += ebe - interets - impot - perte - rendu
            e.fonds_propres += ebe - interets - impot - usure - perte
            # Investment waits when cash is short; what is above the usual cash is paid out.
            e.tresorerie -= min(usure, max(0.0, e.tresorerie))
            sorti = c.distribution * max(0.0, e.tresorerie - e.besoin)
            e.tresorerie -= sorti
            e.fonds_propres -= sorti
            limite = c.decouvert / 365 * e.ca * ouverture * (1.0 if saine else 0.5)
            tombe = e.tresorerie < -limite
            if tombe and chance < (secours[e.secteur] if e.taille == 0 else c.secours_grandes if e.taille > 1 else 0.0):
                tombe = False
                e.fonds_propres -= e.tresorerie
                e.tresorerie = 0.0
            nouvelles.append(tombe)
            nombre += e.poids
            ventes += e.poids * e.ca * a
            normal += e.poids * e.ca
            impayes += e.poids * perte / 1000
            negatifs += e.poids * (e.tresorerie < 0)
            if tombe:
                cle = (e.secteur, e.taille)
                comptes[cle] = comptes.get(cle, 0.0) + e.poids
                emplois += e.poids * e.emplois * e.effectif
                credits += e.poids * (e.dette - e.tresorerie) / 1000
        for i, e in enumerate(entreprises):
            if nouvelles[i]:
                _creer(e, c, random.Random(graine * 1_000_003 + i * 1009 + t))
                e.vide = c.commandes_perdues if choc.chaines else 0.0
            else:
                e.vide = max(0.0, e.vide - c.commandes_perdues / 4)
        activite, tombees = suivante, nouvelles
        # Banks expect the losses of an ordinary quarter: only what comes on top eats into their own funds.
        pertes = credits * part_perdue
        if t < 0:
            normales.append(pertes)
        else:
            exces += 100 * (pertes - sum(normales[-8:]) / 8) / b["actifs_ponderes"]
            sortie.append(Trimestre(comptes, emplois, credits, impayes, 100 * ventes / normal, solidite, 100 * negatifs / nombre))
    return sortie


def _part_entre_entreprises(entreprises: list[_Entreprise]) -> float:
    """Share of all sales made to other firms: households pay at once, so bills weigh on that share alone."""
    total = sum(e.poids * e.ca for e in entreprises)
    return sum(e.poids * e.ca * (1 - e.autres_ventes) for e in entreprises) / total
