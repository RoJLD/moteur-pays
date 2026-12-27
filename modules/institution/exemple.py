"""Two invented institutions, each made only from a file of rules.

python lancer.py institution          a café run by an association: fees, gifts and sales, over a year
python lancer.py institution caisse   a neighbourhood fund, where a vote counts only once it is posted
"""

from datetime import date

from modules.comptabilite.etats import rediger as rediger_comptes
from modules.comptabilite.regles import DEPENSE
from modules.institution.fabrique import creer
from modules.institution.institution import Institution
from modules.reglement import Irregularite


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


def derouler_caisse() -> tuple[Institution, list[tuple[date, str]]]:
    """The fund, and what happens after its meeting raises the fee from 1 March."""
    c = creer("exemple-caisse-de-quartier", "fr/caisse_exemple")
    bureau = {"presidence": [(_fiche("Lou", 1980), "foyer")], "tresorerie": [(_fiche("Sacha", 1991), "foyer")]}
    codes = c.fonder(date(2027, 1, 4), {"nom": "La Caisse de la rue"}, bureau, date(2027, 1, 1), date(2027, 12, 31))
    lou, sacha = codes["presidence"][0], codes["tresorerie"][0]
    point = {
        "code": "tarif", "genre": "tarifs", "objet": "Cotisation d'un foyer", "montants": {"foyer": 25}, "depuis": date(2027, 3, 1),
    }  # fmt: skip
    code = c.convoquer(date(2027, 1, 20), date(2027, 2, 10), [point], lou)
    seance = c.ouvrir_seance(code, lou, sacha)
    seance.arriver(lou, sacha)
    seance.voter("tarif", {lou: "pour", sacha: "pour"})
    suite = [(date(2027, 2, 11), f"Procès-verbal enregistré. {c.conclure(date(2027, 2, 11), code, seance.lever(), lou)[0]}")]
    numero = next(iter(c.effets))
    try:
        c.executer(date(2027, 3, 2), numero, lou)
    except Irregularite as err:
        suite.append((date(2027, 3, 2), f"Essai trop tôt, refusé. {err}"))
    c.accomplir(date(2027, 3, 15), numero, "publication", lou)
    suite.append((date(2027, 3, 15), f"{numero} est affiché"))
    suite.append((date(2027, 3, 16), c.executer(date(2027, 3, 16), numero, lou)))
    return c, suite


def _lancer_caisse() -> None:
    c, suite = derouler_caisse()
    print(f"Une caisse de quartier inventée\nStatuts : {c.statuts.nom}\n")
    print("\n".join(f"  {jour:%d/%m/%Y} : {fait}" for jour, fait in suite))
    print("\nCotisation d'un foyer, votée pour le 01/03/2027, affichée le 15")
    for jour in (date(2027, 3, 14), date(2027, 3, 15)):
        print(f"  Le {jour:%d/%m/%Y} : {c.comptes.regles.ecrire_montant(c.tarif('foyer', jour))}")
    print(f"\n{c.actes.journal(date(2027, 1, 1), date(2027, 12, 31))}")


def lancer_institution(options: list[str]) -> int:
    if options == ["caisse"]:
        _lancer_caisse()
        return 0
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
