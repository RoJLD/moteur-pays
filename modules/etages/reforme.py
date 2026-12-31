"""What a national reform does to the levels below: regions, departments, communes and their groupings live on a share of VAT.

Their share follows what VAT brought the year before. A reform moves it twice: by the measure itself, and by what households then
buy. Everything is a departure from a country without the reform, as in the circuit. Members do not react.
"""

from dataclasses import dataclass
from pathlib import Path

from modules.circuit.modele import Etat
from modules.dette_publique.scenarios import base
from modules.etages.essai import membres
from modules.etages.etage import Membre, couper
from packs.structure import structure

NIVEAUX = {"fr": ("fr/etages/regions", "fr/etages/departements", "fr/etages/communes", "fr/etages/groupements")}
SORTE = "tva"  # the kind of transfer, in each level's file, that is a share of the tax
CODE_TVA = "T_5111"  # value added tax in the OECD's list of taxes
RETARD = 1  # years: a share follows the receipts of the year before
SOURCE = (
    "Loi de finances pour 2027, article 108 : la part de TVA suit le produit de l'année précédente. "
    "https://blog.landot-avocats.net/2026/12/28/projet-de-loi-de-finances-definitivement-adopte-pour-2027-survol-des-principales-dispositions-pour-les-collectivitesarticle-et-video-3/"
)


@dataclass(frozen=True)
class Recette:
    """VAT handed down in one year, in % of what it would be without the reform."""

    annee: int
    mesure: float  # the measure itself
    achats: float  # what households buy more or less, prices included

    @property
    def total(self) -> float:
        return self.mesure + self.achats


def part_de_tva(annees: tuple[int, ...], mesures: tuple[float, ...], etats: list[Etat], poids: float) -> list[Recette]:
    """`mesures`: the VAT cut in force each year, points of GDP. `poids`: what VAT brings, points of GDP."""
    lues = [(-100 * m / poids, e.consommation + e.prix_consommation - e.prix_tva) for m, e in zip(mesures, etats, strict=True)]
    return [Recette(a, *(lues[i - RETARD] if i >= RETARD else (0.0, 0.0))) for i, a in enumerate(annees)]


def lire(chemin: Path) -> tuple[str, list[Recette], tuple[str, ...]]:
    """(name of the reform, what becomes of the share of VAT year by year, the levels that live on it)."""
    from modules.reformes.reforme import activite, chiffree, lire_reforme

    r = chiffree(lire_reforme(chemin))[0]
    pays = r.plan.pays
    if pays not in NIVEAUX:
        raise ValueError(f"{chemin.name}: no level below the State lives on a share of VAT in « {pays} »")
    annees, etats = activite(r)
    depart = base(pays)[0]
    poids = 100 * structure(pays).impots()[depart.annee][CODE_TVA] / depart.pib
    mesures = tuple(sum(p.montant for p in r.montants(a) if p.mesure == "tva") for a in annees)
    return r.plan.nom, part_de_tva(annees, mesures, etats, poids), NIVEAUX[pays]


def appliquer(etage: str, x: Recette) -> tuple[list[Membre], list[Membre]]:
    """Each member before and after, on the accounts of the year its level was read in."""
    avant = membres(etage)
    return avant, [couper(m, {SORTE: -x.total / 100}) for m in avant]
