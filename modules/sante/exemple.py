"""An invented patient: care given back, a sick leave paid every two weeks, and a record that says who read it.

python -m modules.sante.exemple
"""

from datetime import date

from modules.demarches.commande import DEMARCHES
from modules.demarches.dossier import ACCORD, Dossier, lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.regles.commande import montant
from modules.sante.arret import Arret, lire_arret
from modules.sante.dossier import DossierSante, Professionnel, lire_dossier
from modules.sante.remboursement import Assure, Compte, Soin, lire_remboursement
from modules.versements.flux import totaliser

REGLES = RACINE / "regles" / "sante"
AVIS = {
    "debut": date(2026, 11, 2),
    "fin": date(2026, 11, 29),
    "salaire_1": 2100,
    "salaire_2": 2100,
    "salaire_3": 2050,
    "heures": 455,
}


def arreter(**reponses) -> Arret:
    dossier = Dossier(lire_demarche(DEMARCHES / "fr-arret-maladie.toml"), "fr/branche_maladie", "personne inventée")
    dossier.deposer(date(2026, 11, 3), AVIS | reponses, ["avis", "salaires"])
    dossier.decider(date(2026, 11, 12), ACCORD, "", "Une agente")
    return Arret(lire_arret(REGLES / "fr-arret.toml"), dossier)


def main() -> None:
    compte = Compte(lire_remboursement(REGLES / "fr-remboursement.toml"), Assure(date(1984, 3, 9)))
    print("Soins, remboursé puis à payer :")
    for soin in (
        Soin(date(2026, 11, 2), "medecin", 30, 30, "Dr A"),
        Soin(date(2026, 11, 2), "medicament_65", 14.20, 14.20, "Pharmacie B", nombre=3),
        Soin(date(2026, 11, 9), "medecin", 26.5, 37, "Dr C", parcours=False),
    ):
        r = compte.rembourser(soin)
        print(f"  {compte.regles.actes[soin.acte].nom} : {montant(r.verse)} €, {montant(r.reste)} €")
    arret = arreter()
    arret.payer(date(2026, 11, 30))
    print(f"\nArrêt de travail : {montant(arret.par_jour)} € par jour, avant prélèvements")
    for _, de, a, somme in arret.verses:
        print(f"  du {de:%d/%m} au {a:%d/%m} : {montant(somme)} €")
    for x in totaliser([*compte.mouvements(), *arret.mouvements()]):
        print(f"Au budget de {x.annee}, {x.de}, {x.operation}, {x.detail} : {montant(round(x.montant * 1e6, 2))} €")
    d = DossierSante(lire_dossier(REGLES / "exemple-dossier-de-sante.toml"), "patient-1")
    traitant, garde = Professionnel("Dr A", "medecin"), Professionnel("Dr D, urgences", "medecin")
    d.entourer(traitant.code, date(2027, 11, 2))
    d.deposer("synthese", date(2026, 11, 2), traitant, "coffre/1")
    d.masquer(d.deposer("analyse", date(2026, 11, 4), traitant, "coffre/2").code)
    d.consulter(date(2026, 11, 20), garde, urgence="Personne inconsciente")
    print("\nCe que la personne voit :")
    for x in d.lectures(date(2026, 11, 21)):
        print(f"  {x['jour']:%d/%m/%Y}  {x['par']} a lu : {', '.join(x['champs'])}. {x['pourquoi']}")
    print(f"À examiner : {', '.join(d.journal.a_examiner().values())}")


if __name__ == "__main__":
    main()
