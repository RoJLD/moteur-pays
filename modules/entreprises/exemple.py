"""An invented restaurant: what to do before opening, its trademark, an inspection, and what reaches the budget.

python -m modules.entreprises.exemple
"""

from datetime import date

from modules.dette_publique.scenarios import RACINE
from modules.entreprises.guichet import au_plus_tot, lire_guichet, preparer
from modules.entreprises.inspection import Controle, lire_inspection
from modules.entreprises.propriete import Titre, lire_propriete
from modules.entreprises.statistique import Secret, tableau
from modules.registres.registres import Registres
from modules.registres.regles import lire_regles_registres
from modules.regles.commande import montant
from modules.versements.creance import Creance, recettes

REGLES = RACINE / "regles"
DEBUT = date(2027, 1, 4)
RESTAURANT = {
    "forme": "société commerciale",
    "sur_place": True,
    "alcool": "jusqu'à 18 degrés",
    "repas": True,
    "nouvelle_licence": True,
    "majeur": True,
    "aide_creation": False,
}


def creances() -> list[Creance]:
    """A trademark in two classes, and a fine cut by half after the restaurant answered."""
    depot = Titre(lire_propriete(REGLES / "entreprises" / "fr-propriete-industrielle.toml"), "marque", date(2027, 2, 1), unites=2)
    marque = depot.facturer(date(2027, 2, 1), "Dépôt")
    marque.payer(date(2027, 2, 1), marque.montant)
    regles = lire_inspection(REGLES / "entreprises" / "fr-inspection-du-travail.toml")
    controle = Controle(regles, "Le Tilleul", "repos", 3, date(2027, 5, 3), date(2027, 5, 20), "agent-4")
    controle.envisager(date(2027, 6, 1), 3000)
    controle.observer(date(2027, 6, 15), "Le planning a été corrigé le 21 mai")
    amende = controle.decider(date(2027, 7, 5), 1500, "Trois repos manqués, corrigés depuis", "direction").creance
    amende.payer(date(2027, 8, 30), amende.montant)
    return [marque, amende]


def registre() -> Registres:
    r = Registres(lire_regles_registres(REGLES / "registres" / "exemple-entreprises.toml"))
    lignes = [
        ("Le Tilleul", "100000009", "restaurant", 310_000),
        ("Chez Exemple", "100000017", "restaurant", 270_000),
        ("La Table inventée", "100000025", "restaurant", 420_000),
        ("Le Comptoir", "100000033", "restaurant", 350_000),
        ("Atelier Un", "100000041", "menuiserie", 180_000),
        ("Atelier Deux", "100000058", "menuiserie", 90_000),
        ("Bois et Cie", "100000066", "menuiserie", 200_000),
        ("L'Unique", "100000074", "imprimerie", 640_000),
    ]
    for nom, siren, activite, ventes in lignes:
        valeurs = {"nom": nom, "siren": siren, "forme": "société", "activite": activite, "ventes": ventes}
        r.inscrire(DEBUT, "entreprises", valeurs, "guichet")
    return r


def main() -> None:
    guichet = lire_guichet(REGLES / "entreprises" / "fr-ouvrir.toml")
    ouverture = au_plus_tot(guichet, RESTAURANT, DEBUT)
    print(f"En commençant le {DEBUT:%d/%m/%Y}, ouverture possible le {ouverture:%d/%m/%Y} :")
    for e in preparer(guichet, RESTAURANT, ouverture):
        print(f"  à commencer le {e.commencer:%d/%m}, à finir le {e.finir:%d/%m} : {e.formalite.nom} ({e.formalite.aupres})")
    print("\nCe qui arrive au budget :")
    for x in recettes(creances()):
        print(f"  {x.annee}, {x.vers} : {montant(round(x.montant * 1e6, 2))} € ({x.detail})")
    print("\nVentes par activité, sans dévoiler celles de personne :")
    fiches = registre().fiches("entreprises", DEBUT).values()
    cases, total = tableau(((f["activite"], f["ventes"]) for f in fiches), Secret())
    for activite, case in cases.items():
        print(f"  {activite} : {f'{case.nombre} entreprises, {montant(case.total)} €' if case else 'secret'}")
    print(f"  total : {f'{total.nombre} entreprises, {montant(total.total)} €' if total else 'secret'}")


if __name__ == "__main__":
    main()
