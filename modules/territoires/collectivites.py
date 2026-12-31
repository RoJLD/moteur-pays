"""What local authorities of each department gain or lose: their own budgets, not the purse of households.

Three readings: a national reform through the share of VAT, a cut of the State's transfers to one level, a move of the communes'
grants. A region's gain or loss is shared among its departments by inhabitants. The Alsace authority covers two departments and is
shared the same way.
"""

import unicodedata
from collections.abc import Iterable
from pathlib import Path

from modules.etages.etage import Membre
from modules.territoires.lecture import regions
from modules.territoires.modele import lire_departements

ETAGES = ("fr/etages/regions", "fr/etages/departements", "fr/etages/communes", "fr/etages/groupements")
ALSACE = ("67", "68")


def _simple(nom: str) -> str:
    sans = "".join(c for c in unicodedata.normalize("NFD", nom) if not unicodedata.combining(c))
    return "".join(c for c in sans.casefold() if c.isalpha())


def lieux(etage: str, m: Membre) -> tuple[str, ...]:
    """The departments of metropolitan France a member covers; none overseas."""
    d = lire_departements()
    if etage.endswith("regions"):
        codes = {_simple(nom): code for code, nom in regions().items()}
        return tuple(x.code for x in d if x.region == codes.get(_simple(m.nom)))
    if not etage.endswith("departements"):
        code = m.cle[1:]
    elif "alsace" in _simple(m.nom):
        return ALSACE
    else:
        code = m.cle[2:4]  # a department's registration number is 22 and then its code
    return tuple(x.code for x in d if x.code == code)


def repartir(etage: str, avant: Iterable[Membre], apres: Iterable[Membre]) -> dict[str, float]:
    """{department: millions gained or lost by the members of this level there}."""
    personnes, sortie = {x.code: x.personnes for x in lire_departements()}, {}
    for a, b in zip(avant, apres, strict=True):
        ou = lieux(etage, a)
        total = sum(personnes[c] for c in ou)
        for c in ou:
            sortie[c] = sortie.get(c, 0.0) + (b.epargne - a.epargne) / 1e6 * personnes[c] / total
    return sortie


def ajouter(tous: Iterable[dict[str, float]]) -> dict[str, float]:
    sortie: dict[str, float] = {}
    for x in tous:
        for c, v in x.items():
            sortie[c] = sortie.get(c, 0.0) + v
    return sortie


def depuis_reforme(chemin: Path) -> dict[str, float]:
    """The last year of a reform, all levels together."""
    from modules.etages.reforme import appliquer, lire

    _, recettes, etages = lire(chemin)
    return ajouter(repartir(e, *appliquer(e, recettes[-1])) for e in etages)


def depuis_etage(chemin: Path) -> tuple[dict[str, float], str]:
    """A scenario of scenarios/etages that cuts what the State hands one level."""
    from modules.etages.essai import lancer, lire_essai

    essai = lire_essai(chemin)
    if essai.etage not in ETAGES:
        raise ValueError(f"{chemin.name}: « {essai.etage} » is not a level of France read by department")
    return repartir(essai.etage, *lancer(essai)), essai.nom


def depuis_dotations(chemin: Path) -> tuple[dict[str, float], str]:
    """A scenario of scenarios/dotations, commune by commune, added up by department."""
    from importlib import import_module

    from modules.dotations.commande import fiche, lire_essai
    from modules.dotations.repartition import deplacer

    essai = lire_essai(chemin)
    if not essai["niveau"].startswith("fr/"):
        raise ValueError(f"{chemin.name}: departments are read for France only")
    connus, sortie = {x.code for x in lire_departements()}, {}
    for commune, solde in deplacer(import_module(fiche(essai["niveau"])["lecteur"]).beneficiaires(), essai["variation"]).items():
        if (code := commune[1:3]) in connus:
            sortie[code] = sortie.get(code, 0.0) + solde / 1e6
    return sortie, essai["nom"]
