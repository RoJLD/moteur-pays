"""An invented association that hires someone, and an invented municipality with two agents. Nobody here exists."""

from datetime import date

from modules.agents.courrier import Courrier
from modules.agents.paie import lire_regles_paie
from modules.agents.patrimoine import Patrimoine, lire_regles_patrimoine
from modules.agents.personnel import Personnel
from modules.comptabilite.livre import Comptes
from modules.comptabilite.regles import lire_regles
from modules.reglement import Delai

NOMS = {"personnes-lou": "Lou", "personnes-noa": "Noa", "personnes-sacha": "Sacha"}


def association() -> tuple[Personnel, Comptes, Patrimoine, str]:
    comptes = Comptes(lire_regles("fr-association"), "fr/association_exemple")
    comptes.ouvrir(date(2026, 1, 1), date(2026, 12, 31), "tresorerie")
    comptes.comptant(date(2026, 9, 1), "recette", "74", 30000, "Subvention", "Notification", "512", "tresorerie")
    personnel = Personnel(
        {"asso": lire_regles_paie("fr-association-non-cadre")}, {"effectif_50": False, "taux_accidents": 0.0151}
    )
    donnees = {"salaire_base": 1560, "temps": 0.8, "complementaire_agent": 18, "complementaire_employeur": 18}
    contrat = personnel.embaucher(
        date(2026, 9, 1), "personnes-lou", "asso", "Animation", date(2026, 9, 7), donnees, "presidence", jours=(0, 1, 2, 3)
    )
    for mois, jour, variables in ((9, date(2026, 9, 30), {}), (10, date(2026, 10, 30), {"primes": 200, "frais": 25})):
        personnel.payer(jour, date(2026, mois, 1), "tresorerie", {contrat: variables})
        for numero in personnel.comptabiliser(comptes, date(2026, mois, 1), jour, "tresorerie"):
            comptes.regler(jour, numero, "512", "tresorerie")
    conge = personnel.demander_conge(date(2026, 11, 2), contrat, date(2026, 11, 12), date(2026, 11, 14), "personnes-lou")
    personnel.repondre_conge(date(2026, 11, 3), conge, True, "presidence")

    patrimoine = Patrimoine(lire_regles_patrimoine("fr-association"))
    facture = comptes.ordonner(date(2026, 11, 3), "depense", "2183", 900, "boutique", "Ordinateur", "F-12", "tresorerie")
    comptes.regler(date(2026, 11, 5), facture, "512", "tresorerie")
    patrimoine.entrer(date(2026, 11, 5), comptes, "Ordinateur", "informatique", "Local", 900, "tresorerie", date(2026, 10, 1))
    patrimoine.entrer(date(2026, 11, 5), comptes, "Extincteur", "extincteur", "Local", 0, "tresorerie", date(2025, 12, 10))
    return personnel, comptes, patrimoine, contrat


def commune() -> tuple[Personnel, Courrier]:
    regles = {"titulaire": lire_regles_paie("fr-commune-titulaire"), "contractuel": lire_regles_paie("fr-commune-contractuel")}
    employeur = {"effectif_50": False, "taux_centre_gestion": 0.011, "taux_accidents": 0.0166}
    personnel = Personnel(regles, employeur)
    jour = date(2026, 6, 1)
    voirie = personnel.creer_poste(jour, "Adjoint technique", "Voirie", "DEL-2026-011", "mairie")
    accueil = personnel.creer_poste(jour, "Adjoint administratif", "Accueil", "DEL-2026-012", "mairie")
    # Someone on part time keeps the post whole: 80 % of the time gives 6/7 of the pay.
    noa = {"indice": 380, "temps": 0.8, "temps_partiel": True, "enfants_a_charge": 2, "primes": 150}
    personnel.embaucher(jour, "personnes-noa", "titulaire", "Adjoint technique", jour, noa, "mairie", poste=voirie)
    sacha = {"indice": 366, "temps": 0.5}
    personnel.embaucher(
        jour, "personnes-sacha", "contractuel", "Adjoint administratif", date(2026, 6, 15), sacha, "mairie", poste=accueil,
        jours=(0, 1, 2), terme=date(2026, 8, 14),
    )  # fmt: skip
    personnel.payer(date(2026, 6, 26), jour, "mairie")

    courrier = Courrier(Delai(mois=2), Delai(mois=24))
    lettre = courrier.recevoir(date(2026, 6, 4), "personnes-lou", "Trou dans la chaussée", "Accueil", "mairie")
    courrier.confier(date(2026, 6, 5), lettre, "Voirie", "mairie")
    return personnel, courrier


def lancer_agents(options: list[str]) -> int:
    if options:
        raise SystemExit("Usage : python lancer.py agents")
    personnel, comptes, patrimoine, contrat = association()
    print("# Une association inventée, au 10/11/2026\n")
    print(personnel.bulletin_lisible(contrat, date(2026, 10, 1), "Association d'exemple", NOMS["personnes-lou"]))
    print(f"Congés de Lou : {personnel.solde_conges(contrat, date(2026, 11, 10)):f} jours restants")
    for nom, _, montant in personnel.annuelles(2026):
        print(f"{nom}, pour l'année en cours : {comptes.regles.ecrire_montant(montant)}")
    print(f"Payé au personnel et aux organismes : {comptes.regles.ecrire_montant(comptes.solde('64', 2026))}, frais à part")
    for jour, tache in (*personnel.a_faire(date(2026, 11, 10)), *patrimoine.a_faire(date(2026, 11, 10))):
        print(f"À faire{f', avant le {jour:%d/%m/%Y}' if jour else ''} : {tache}")

    personnel, courrier = commune()
    print("\n# Une commune inventée, juin 2026\n")
    for c in personnel.contrats.values():
        print(personnel.bulletin_lisible(c.code, date(2026, 6, 1), "Commune d'exemple", NOMS[c.personne]))
    for jour, tache in (*personnel.a_faire(date(2026, 6, 30)), *courrier.a_faire(date(2026, 6, 30))):
        print(f"À faire, avant le {jour:%d/%m/%Y} : {tache}")
    return 0
