"""An invented plot is divided and sold, then a house is refused, redrawn, permitted and taxed.

python -m modules.urbanisme.exemple
"""

from dataclasses import replace
from datetime import date

from modules.demarches.dossier import ACCORD
from modules.dette_publique.scenarios import RACINE
from modules.regles.commande import montant
from modules.urbanisme.autorisation import formalite, lire_droit, ouvrir, taxe
from modules.urbanisme.cadastre import lire_cadastre
from modules.urbanisme.geometrie import lire_forme
from modules.urbanisme.plan import ENFREINT, Projet, examiner, lire_plan

REGLES = RACINE / "regles" / "urbanisme"
PIECES = ("situation", "masse", "coupe", "notice", "facades", "insertion")


def rectangle(x: float, y: float, largeur: float, profondeur: float):
    coins = [(x, y), (x + largeur, y), (x + largeur, y + profondeur), (x, y + profondeur)]
    return lire_forme([coins], "rectangle")


def derouler() -> dict:
    plan, cadastre = lire_plan(REGLES / "exemple-plan.toml"), lire_cadastre(REGLES / "exemple-cadastre.toml")
    droit = lire_droit(REGLES / "fr.toml")

    cadastre.diviser(
        date(2026, 1, 5), "A2", {"A4": rectangle(20, 0, 15, 30), "A5": rectangle(35, 0, 15, 30)}, "Document d'arpentage inventé"
    )
    cadastre.muter(date(2026, 2, 2), "A4", {"P-007": "1"}, "Vente inventée")

    jour = date(2026, 3, 2)
    premier = Projet(
        "Maison",
        ("A4",),
        "habitation",
        (rectangle(21, 6, 13, 15),),
        mesures={"hauteur": 6.0, "pleine_terre": 0.4, "places": 2, "logements": 1},
        travaux={"surface_creee": 150, "maison": True},
    )
    refuse = examiner(plan, cadastre, premier, jour)
    projet = replace(premier, contours=(rectangle(23, 6, 9, 13),), travaux={"surface_creee": 110, "maison": True})
    avis = examiner(plan, cadastre, projet, jour)
    f = formalite(droit, projet, avis)

    instruction = ouvrir(droit, f, "exemple/village", "P-007", jour)
    dossier = instruction.dossier
    dossier.deposer(jour, {}, [p for p in PIECES if p != "coupe"])
    limite = instruction.reclamer(date(2026, 3, 20), "coupe")
    complet = dossier.fournir(date(2026, 4, 10), "coupe")
    decision = dossier.decider(date(2026, 5, 20), ACCORD, "", "Maire du village inventé")
    t = taxe(
        droit,
        {
            "surface_taxable": 110,
            "surface_principale": 110,
            "logements_principaux": 1,
            "taux_commune": 0.05,
            "taux_departement": 0.02,
        },
        decision.depuis,
    )
    return {
        "cadastre": cadastre,
        "refuse": refuse,
        "avis": avis,
        "formalite": f,
        "limite_pieces": limite,
        "complet": complet,
        "decision": decision,
        "taxe": t,
        "flux": t.flux(),
    }


if __name__ == "__main__":
    r = derouler()
    print("A2 est divisée en A4 et A5, puis A4 est vendue à P-007")
    print("Premier projet, règles enfreintes :")
    for c in r["refuse"].constats:
        if c.verdict == ENFREINT:
            print(f"  {c.regle} : {c.detail}")
    f = r["formalite"]
    print(f"Second projet conforme. À demander : {f.demarche.nom.lower()}, {f.demarche.delai.mois} mois")
    print(f"Pièce manquante à envoyer avant le {r['limite_pieces']:%d/%m/%Y}, réponse due le {r['complet'].limite:%d/%m/%Y}")
    print(f"Permis {r['decision'].statut} le {r['decision'].depuis:%d/%m/%Y}")
    print(f"Taxe d'aménagement : {montant(r['taxe'].total)} €, en {r['taxe'].versements} versements")
    for e in r["flux"]:
        print(f"  {e.de} vers {e.vers} : {montant(e.montant * 1e6)} €")
    print("\nVillage, plan et personnes inventés ; règles françaises de 2026")
