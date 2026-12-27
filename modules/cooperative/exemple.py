"""An invented cooperative shop over a year: members buy shares, the shop sells, the meeting shares out the surplus.

python lancer.py cooperative
"""

from datetime import date

from modules.comptabilite.etats import rediger as rediger_comptes
from modules.comptabilite.regles import DEPENSE
from modules.cooperative.cooperative import Cooperative
from modules.cooperative.statuts import lire_statuts


def _fiche(prenom: str, annee: int) -> dict:
    return {"prenom": prenom, "nom": "Exemple", "naissance": date(annee, 5, 2)}


def derouler() -> tuple[Cooperative, dict[str, str], list[str]]:
    c = Cooperative(lire_statuts("exemple-fr-cooperative"), "fr/cooperative_exemple")
    bureau = {
        "presidence": [(_fiche("Lou", 1980), 10)],
        "gestion": [(_fiche("Sacha", 1991), 10)],
        "secretariat": [(_fiche("Noa", 1975), 5)],
    }
    codes = c.fonder(date(2027, 1, 4), {"nom": "L'Épicerie du coin"}, bureau, date(2027, 1, 1), date(2027, 12, 31))
    lou, sacha, noa = (codes[f][0] for f in ("presidence", "gestion", "secretariat"))
    camille = c.adherer(date(2027, 2, 1), _fiche("Camille", 1988), 1, noa)

    # Sales are entered by the quarter, one total for each member.
    acheteurs = {lou: 300, sacha: 450, noa: 150, camille: 900, None: 350}
    for rang, jour in enumerate((date(2027, 3, 31), date(2027, 6, 30), date(2027, 9, 30), date(2027, 12, 31)), 1):
        for membre, montant in acheteurs.items():
            c.vendre(jour, montant, "512", f"Caisse, trimestre {rang}", sacha, membre)
        c.comptes.comptant(jour, DEPENSE, "607", 1600, "Marchandises", f"Facture {rang}", "512", sacha)
        c.comptes.comptant(jour, DEPENSE, "613", 300, "Loyer", f"Quittance {rang}", "512", sacha)
        if rang == 2:
            club = c.adherer(date(2027, 7, 1), {"nom": "Club de boules inventé"}, 50, noa, organisation=True)

    points = [
        {"code": "comptes", "genre": "comptes", "objet": "Comptes 2027 et partage", "annee": 2027, "interet": "2/100", "ristournes": 600},
        {"code": "presidence", "genre": "election", "objet": "Élection à la présidence", "fonction": "presidence", "candidats": [camille, lou]},
    ]  # fmt: skip
    code = c.convoquer(date(2028, 2, 1), date(2028, 3, 4), points, lou)
    seance = c.ouvrir_seance(code, lou, noa)
    seance.arriver(lou, sacha, noa, camille)
    seance.donner_pouvoir(club, noa)
    seance.voter("comptes", dict.fromkeys([lou, sacha, noa, camille, club], "pour"))
    seance.voter("presidence", {lou: camille, sacha: camille, noa: camille, camille: camille, club: lou})
    faits = c.conclure(date(2028, 3, 5), code, seance.lever(), lou)
    c.quitter(date(2028, 3, 20), lou, "Déménagement", noa)
    return c, {"Lou": lou, "Sacha": sacha, "Noa": noa, "Camille": camille, "Le club de boules": club}, faits


def lancer_cooperative(options: list[str]) -> int:
    if options:
        print(__doc__)
        return 2
    c, noms, faits = derouler()
    jour, euros = date(2028, 3, 31), c.comptes.regles.ecrire_montant
    print(f"Une coopérative inventée, au {jour:%d/%m/%Y}\nStatuts : {c.statuts.nom}\n")
    print("Une personne, une voix, quel que soit le nombre de parts")
    partage = next(e["contenu"] for e in c.vie if e["genre"] == "partage")
    achats = c.achats(2027)
    for nom, code in noms.items():
        recu = f"intérêt {euros(partage['interets'].get(code, 0))}, ristourne {euros(partage['ristournes'].get(code, 0))}"
        voix = c.empechement(code, jour) or "peut voter"
        print(f"  {nom} : {c.parts(code)} part(s), {euros(achats.get(code, 0))} d'achats en 2027, {recu} ; {voix}")
    print(f"\nExcédent 2027 : {euros(c.comptes.resultat(2027))}")
    print(f"  Mis en réserve : {euros(c.reserves())}")
    print(f"  Intérêts des parts : {euros(sum(partage['interets'].values()))}")
    print(f"  Ristournes, selon les achats : {euros(sum(partage['ristournes'].values()))}")
    print("\nDécidé par l'assemblée générale")
    print("\n".join(f"  {x}" for x in faits))
    print("\nÀ faire")
    print("\n".join(f"  {f'Avant le {limite:%d/%m/%Y} : ' if limite else ''}{x}" for limite, x in c.a_faire(jour)))
    print(f"\n{rediger_comptes(c.comptes, 2027)}")
    return 0
