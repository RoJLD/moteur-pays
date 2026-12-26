"""Invented pupils: a grant from the request to the last instalment, an exam, places in the next school.

python -m modules.ecole.exemple
"""

from datetime import date

from modules.demarches.commande import DEMARCHES
from modules.demarches.dossier import ACCORD, Dossier, lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.ecole.affectation import Voeu, affecter, lire_affectation
from modules.ecole.bourse import Bourse, lire_bourse
from modules.ecole.examen import lire_examen, noter
from modules.regles.commande import montant
from modules.versements.flux import totaliser

REGLES = RACINE / "regles" / "ecole"
RENTREE = date(2026, 9, 1)
EPREUVES = {
    "francais": 12,
    "mathematiques": 9.5,
    "histoire_geographie": 13,
    "enseignement_moral": 15,
    "sciences": 11,
    "oral": 16,
}


def obtenir(niveau: str = "college", revenu: float = 12000, enfants: int = 2) -> Bourse:
    dossier = Dossier(lire_demarche(DEMARCHES / f"fr-bourse-{niveau}.toml"), "fr/etat", "famille inventée")
    dossier.deposer(date(2026, 9, 21), {"revenu": revenu, "enfants": enfants}, ["impot"])
    dossier.decider(date(2026, 11, 5), ACCORD, "", "Une agente")
    return Bourse(lire_bourse(REGLES / "fr-bourse.toml"), dossier, RENTREE, "public")


def main() -> None:
    bourse = obtenir()
    print(f"Bourse de collège : {montant(bourse.accorde)} € pour l'année")
    bourse.payer(date(2026, 12, 31))
    perte = bourse.retenir(date(2027, 2, 10), 18, "Dix-huit jours d'absence sans motif, famille reçue deux fois", "Le principal")
    print(f"Retenue pour 18 jours d'absence injustifiée : {montant(perte)} €")
    bourse.payer(date(2027, 3, 31))
    bourse.payer(date(2027, 6, 30))
    for jour, rang, somme in bourse.verses:
        print(f"  {jour:%d/%m/%Y}, part {rang} : {montant(somme)} €")
    for x in totaliser(bourse.mouvements()):
        print(f"Au budget de {x.annee}, {x.de}, programme {x.programme} : {montant(round(x.montant * 1e6, 2))} €")
    r = noter(lire_examen(REGLES / "fr-brevet.toml"), EPREUVES, {"francais": 13, "mathematiques": 10, "sport": 16})
    print(f"\nBrevet : {montant(round(float(r.moyenne), 2))} sur 20, {'admis' if r.admis else 'non admis'}, mention {r.mention}")
    voeux = {
        "Ali": [Voeu("Lycée Nord", ("secteur",)), Voeu("Lycée Sud")],
        "Béa": [Voeu("Lycée Nord", ("boursier",)), Voeu("Lycée Sud", ("secteur",))],
        "Cléo": [Voeu("Lycée Nord", ("fratrie",)), Voeu("Lycée Sud", ("boursier",))],
    }
    a = affecter(lire_affectation(REGLES / "exemple-affectation.toml"), voeux, {"Lycée Nord": 1, "Lycée Sud": 1}, "4081")
    print()
    for eleve, ecole in a.obtenu.items():
        print(f"{eleve} : {ecole or 'aucune place, à proposer ailleurs'}")
        for x in a.explications[eleve]:
            print(f"  {x}")


if __name__ == "__main__":
    main()
