"""An invented association over a year: it starts, members join and pay, the general meeting approves the accounts and elects.

python lancer.py association
"""

from datetime import date

from modules.association.association import Association
from modules.association.statuts import lire_statuts
from modules.comptabilite.etats import rediger as rediger_comptes
from modules.comptabilite.regles import DEPENSE
from modules.deliberation.assemblees import rediger as rediger_pv


def _fiche(prenom: str, annee: int) -> tuple[dict, str]:
    return {"prenom": prenom, "nom": "Exemple", "naissance": date(annee, 5, 2)}, "plein"


def derouler() -> tuple[Association, dict[str, str], list[str]]:
    a = Association(lire_statuts("exemple-fr-statuts"), "fr/association_exemple")
    bureau = {"presidence": [_fiche("Lou", 1980)], "tresorerie": [_fiche("Sacha", 1991)], "secretariat": [_fiche("Noa", 1975)]}
    codes = a.fonder(date(2027, 1, 11), {"nom": "Les Amis du parc"}, bureau, date(2027, 1, 1), date(2027, 12, 31))
    lou, sacha, noa = (codes[f][0] for f in ("presidence", "tresorerie", "secretariat"))
    # Budget of the first year, voted by the founders.
    lignes = [("recette", "756", 300), ("recette", "7541", 200), ("depense", "606", 350), ("depense", "616", 150)]
    a.comptes.voter(2027, date(2027, 1, 11), lignes, "Assemblée constitutive", lou)

    camille = a.adherer(date(2027, 2, 3), _fiche("Camille", 1988)[0], "plein", noa)
    alix = a.adherer(date(2027, 2, 3), _fiche("Alix", 2012)[0], "jeune", noa)
    club = a.adherer(date(2027, 3, 1), {"nom": "Club de boules inventé"}, "structure", noa)
    for rang, appel in enumerate([x for x in a.appels.values() if x.membre != camille], 1):
        a.encaisser(date(2027, 3, 10), appel.code, "512", f"Remise {rang}", sacha)
    a.donner(date(2027, 4, 2), 150, "512", "Virement 8", sacha, donateur=camille, projet="mare")
    a.comptes.comptant(date(2027, 5, 6), DEPENSE, "616", 120, "Assurance", "Facture 1", "512", sacha)
    a.comptes.comptant(date(2027, 6, 1), DEPENSE, "606", 60, "Outils pour la mare", "Facture 2", "512", sacha, projet="mare")

    a.renouveler(date(2027, 9, 1), sacha)
    for rang, appel in enumerate([x for x in a.appels.values() if x.debut == date(2027, 9, 1) and x.membre != camille], 1):
        a.encaisser(date(2027, 9, 20), appel.code, "512", f"Remise {rang + 10}", sacha)
    a.comptes.mettre_de_cote(2027, sacha, inscrit_le=date(2028, 1, 8))

    points = [
        {"code": "moral", "genre": "discussion", "objet": "Rapport moral"},
        {"code": "comptes", "genre": "comptes", "objet": "Comptes 2027", "annee": 2027},
        {"code": "cotisations", "genre": "tarifs", "objet": "Cotisations dès septembre", "montants": {"plein": 45}, "depuis": date(2028, 9, 1)},
        {"code": "budget", "genre": "budget", "objet": "Budget 2028", "annee": 2028, "lignes": [("recette", "756", 400), ("depense", "606", 400)]},
        {"code": "presidence", "genre": "election", "objet": "Élection à la présidence", "fonction": "presidence", "candidats": [noa, lou]},
    ]  # fmt: skip
    code = a.convoquer(date(2028, 2, 1), date(2028, 3, 4), points, lou)
    seance = a.ouvrir_seance(code, lou, noa)
    seance.arriver(lou, sacha, noa)
    seance.donner_pouvoir(club, noa)
    pour = dict.fromkeys([lou, sacha, noa, club], "pour")
    seance.voter("comptes", pour)
    seance.voter("cotisations", pour | {sacha: "contre"})
    seance.voter("budget", pour)
    seance.voter("presidence", {lou: noa, sacha: noa, noa: noa, club: lou})
    faits = a.conclure(date(2028, 3, 5), code, seance.lever(), lou)
    noms = {"Lou": lou, "Sacha": sacha, "Noa": noa, "Camille": camille, "Alix": alix, "Le club de boules": club}
    return a, noms, faits


def lancer_association(options: list[str]) -> int:
    if options:
        print(__doc__)
        return 2
    a, noms, faits = derouler()
    jour = date(2028, 3, 10)
    print(f"Une association inventée, au {jour:%d/%m/%Y}\nStatuts : {a.statuts.nom}\n\nMembres")
    for nom, code in noms.items():
        print(f"  {nom} : {'peut voter' if (x := a.empechement(code, jour)) is None else x}")
    par_code = {code: nom for nom, code in noms.items()}
    print("\nBureau")
    for m in a.bureau(jour):
        print(f"  {a.statuts.fonctions[m.role].nom} : {par_code[m.personne]}, depuis le {m.debut:%d/%m/%Y}")
    print("\nDécidé par l'assemblée générale")
    print("\n".join(f"  {x}" for x in faits))
    print("\nÀ faire")
    print("\n".join(f"  {f'Avant le {limite:%d/%m/%Y} : ' if limite else ''}{x}" for limite, x in a.a_faire(jour)))
    pv = rediger_pv(next(iter(a.reunions.values())).pv)
    for code, nom in par_code.items():
        pv = pv.replace(code, nom)
    print(f"\n{pv}\n{rediger_comptes(a.comptes, 2027)}")
    return 0
