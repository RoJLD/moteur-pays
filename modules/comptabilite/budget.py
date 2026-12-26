"""What makes a budget lawful, whoever votes it: balance by section, mirrored chapters, loans repaid without borrowing again.

A budget is a table: (side, chapter, account) to an amount in the smallest unit.
"""

from collections.abc import Mapping

from modules.comptabilite.regles import DEPENSE, LIBRE, RECETTE, REPORT, ReglesComptables
from modules.reglement import Irregularite

Poste = tuple[str, str, str]  # side, chapter, account
Credits = Mapping[Poste, int]


def total(credits: Credits, sens: str, chapitres=None, comptes: tuple[str, ...] | None = None) -> int:
    return sum(
        m
        for (s, chapitre, compte), m in credits.items()
        if s == sens and (chapitres is None or chapitre in chapitres) and (comptes is None or compte.startswith(comptes))
    )


def ajouter(*tables: Credits) -> dict[Poste, int]:
    somme: dict[Poste, int] = {}
    for t in tables:
        for k, m in t.items():
            somme[k] = somme.get(k, 0) + m
    return somme


def chapitres_de(regles: ReglesComptables, section: str) -> set[str]:
    return {code for code, c in regles.chapitres.items() if c.section == section}


def reels(regles: ReglesComptables, section: str) -> set[str]:
    """The chapters of a section that end in a payment or a receipt."""
    return {code for code, c in regles.chapitres.items() if c.section == section and c.execute and not c.ordre}


def situer(regles: ReglesComptables, sens: str, compte: str, chapitre: str | None = None) -> Poste:
    """Where a budget line goes. The chapter is found from the account, unless it only moves amounts inside the books."""
    if sens not in (DEPENSE, RECETTE):
        raise ValueError(f"unknown side: {sens}")
    chapitre = chapitre or regles.chapitre(compte)
    if chapitre is None and compte in regles.chapitres:
        chapitre = compte  # a line of its own, such as the result carried over
    if chapitre not in regles.chapitres:
        raise Irregularite(f"Aucun chapitre du budget pour le compte {compte}")
    c = regles.chapitres[chapitre]
    if c.sens not in (sens, "deux"):
        raise Irregularite(f"Le chapitre {chapitre}, {c.nom}, n'est pas un chapitre de {sens}s")
    if not c.ordre and compte != chapitre and not compte.startswith(c.comptes or (chapitre,)):
        raise Irregularite(f"Le compte {compte} ne relève pas du chapitre {chapitre}")
    return sens, chapitre, compte


def desequilibres(regles: ReglesComptables, credits: Credits, restes: Credits | None = None) -> list[str]:
    """Why this budget cannot be voted. `restes` are commitments carried over from last year, both sides."""
    restes = restes or {}
    ensemble, dit, erreurs = ajouter(credits, restes), regles.ecrire_montant, []
    for code, s in regles.sections.items():
        chapitres = chapitres_de(regles, code)
        recettes, depenses = total(ensemble, RECETTE, chapitres), total(ensemble, DEPENSE, chapitres)
        if recettes < depenses and not s.deficit:
            erreurs.append(f"{s.nom} : il manque {dit(depenses - recettes)} de recettes")
        admis = None if s.excedent == LIBRE else total(ensemble, RECETTE, {s.report}) if s.excedent == REPORT else 0
        if admis is not None and recettes - depenses > admis:
            motif = "le surplus dépasse l'excédent reporté" if s.excedent == REPORT else "les recettes dépassent les dépenses"
            erreurs.append(f"{s.nom} : {motif} de {dit(recettes - depenses - admis)}")
    for d, r in regles.paires:
        x, y = total(ensemble, DEPENSE, {d}), total(ensemble, RECETTE, {r})
        if x != y:
            erreurs.append(f"Le chapitre {d} en dépenses ({dit(x)}) doit égaler le chapitre {r} en recettes ({dit(y)})")
    for c in regles.couvertures:
        chapitres = chapitres_de(regles, c.section)
        propres = total(credits, RECETTE, chapitres, c.ressources) - total(credits, DEPENSE, chapitres, c.diminutions)
        propres += total(restes, RECETTE, chapitres) - total(restes, DEPENSE, chapitres)
        a_couvrir = total(credits, DEPENSE, chapitres, c.depenses)
        if a_couvrir and propres < a_couvrir:
            erreurs.append(f"{c.nom} : {dit(a_couvrir)} à couvrir, {dit(propres)} de ressources propres ({c.source})")
    return erreurs
