"""An invented café run by an association, made only from a file of rules: fees, gifts and sales, over a year.

python lancer.py institution
"""

from datetime import date

from modules.comptabilite.etats import rediger as rediger_comptes
from modules.comptabilite.regles import DEPENSE
from modules.institution.fabrique import creer
from modules.institution.institution import Institution


def _fiche(prenom: str, annee: int) -> dict:
    return {"prenom": prenom, "nom": "Exemple", "naissance": date(annee, 5, 2)}


def derouler() -> tuple[Institution, dict[str, str], list[str]]:
    c = creer("exemple-fr-cafe-associatif", "fr/cafe_exemple")
    bureau = {"presidence": [(_fiche("Lou", 1980), "habitue")], "tresorerie": [(_fiche("Sacha", 1991), "habitue")]}
    codes = c.fonder(date(2027, 1, 4), {"nom": "Le Café d'en face"}, bureau, date(2027, 1, 1), date(2027, 12, 31))
    lou, sacha = codes["presidence"][0], codes["tresorerie"][0]
    noa = c.adherer(date(2027, 1, 20), _fiche("Noa", 1975), {"tarif": "habitue", "montant": 25}, sacha)
    club = c.adherer(date(2027, 2, 1), {"nom": "Club de boules inventé"}, "structure", sacha)
    for rang, appel in enumerate(list(c.appels), 1):
        c.encaisser(date(2027, 2, 10), appel, "53", f"Reçu {rang}", sacha)
    c.donner(date(2027, 2, 15), 200, "512", "Virement 1", sacha, donateur=noa)
    # Sales are entered by the quarter, one total for each member.
    for rang, jour in enumerate((date(2027, 3, 31), date(2027, 6, 30), date(2027, 9, 30), date(2027, 12, 31)), 1):
        for membre, montant in {lou: 60, sacha: 45, noa: 120, club: 200, None: 375}.items():
            c.vendre(jour, montant, "53", f"Caisse, trimestre {rang}", sacha, membre)
        c.comptes.comptant(jour, DEPENSE, "60", 500, "Café, thé, gâteaux", f"Facture {rang}", "53", sacha)
        c.comptes.comptant(jour, DEPENSE, "61", 250, "Loyer du local", f"Quittance {rang}", "53", sacha)

    # Fees come in before the meeting approves the year that ended, so the next one is opened first.
    c.comptes.ouvrir(date(2028, 1, 1), date(2028, 12, 31), sacha, inscrit_le=date(2028, 1, 10))
    c.renouveler(date(2028, 1, 10), sacha)
    for rang, appel in enumerate([x.code for x in c.appels.values() if x.reste()], 11):
        c.encaisser(date(2028, 1, 20), appel, "53", f"Reçu {rang}", sacha)
    point = {"code": "comptes", "genre": "comptes", "objet": "Comptes 2027", "annee": 2027}
    code = c.convoquer(date(2028, 2, 1), date(2028, 3, 4), [point], lou)
    seance = c.ouvrir_seance(code, lou, sacha)
    seance.arriver(lou, sacha, noa)
    seance.voter("comptes", dict.fromkeys([lou, sacha, noa], "pour"))
    faits = c.conclure(date(2028, 3, 5), code, seance.lever(), lou)
    return c, {"Lou": lou, "Sacha": sacha, "Noa": noa, "Le club de boules": club}, faits


def lancer_institution(options: list[str]) -> int:
    if options:
        print(__doc__)
        return 2
    c, noms, faits = derouler()
    jour, euros = date(2028, 3, 10), c.comptes.regles.ecrire_montant
    print(f"Un café associatif inventé, au {jour:%d/%m/%Y}\nStatuts : {c.statuts.nom}\n\nMembres")
    achats = c.achats(2027)
    for nom, code in noms.items():
        verse = sum(d.montant for d in c.dons if d.donateur == code and d.jour.year == 2027)
        voix = c.empechement(code, jour) or "peut voter"
        print(f"  {nom} : {euros(verse)} de cotisation et de dons, {euros(achats[code])} d'achats en 2027 ; {voix}")
    print(f"\nVentes à d'autres clients : {euros(achats[None])}")
    print(f"Résultat 2027, reporté sur l'année suivante : {euros(c.comptes.resultat(2027))}")
    print("\nDécidé par l'assemblée générale")
    print("\n".join(f"  {x}" for x in faits))
    print("\nÀ faire")
    print("\n".join(f"  {f'Avant le {limite:%d/%m/%Y} : ' if limite else ''}{x}" for limite, x in c.a_faire(jour)) or "  Rien")
    print(f"\n{rediger_comptes(c.comptes, 2027)}")
    return 0
