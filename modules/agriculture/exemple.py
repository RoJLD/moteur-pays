"""An invented farm: a request two working days late, an advance, a check that finds less land, the balance.

python -m modules.agriculture.exemple
"""

from datetime import date

from modules.agriculture.campagne import Aide, lire_campagne
from modules.demarches.commande import DEMARCHES
from modules.demarches.dossier import ACCORD, Dossier, lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.regles.commande import montant
from modules.versements.flux import totaliser

CAMPAGNE = RACINE / "regles" / "agriculture" / "fr-pac-2026.toml"
FERME = {"actif": True, "hectares": 70, "droits": 65, "valeur_droit": 127.7, "ecoregime": 1, "haies": True}


def ouvrir(reponses: dict = FERME, depot: date = date(2026, 5, 20)) -> Aide:
    dossier = Dossier(lire_demarche(DEMARCHES / "fr-pac-surfaces.toml"), "fr/asp", "exploitation inventée")
    dossier.deposer(depot, reponses, ["parcelles"])
    dossier.franchir(date(2026, 9, 1), "contrôle des surfaces")
    dossier.decider(date(2026, 9, 30), ACCORD, "", "Une agente")
    return Aide(lire_campagne(CAMPAGNE), dossier)


def main() -> None:
    a = ouvrir()
    print(f"Aide calculée : {montant(a.dossier.examiner().montant)} €")
    print(f"Demande en retard, {float(a.reduction):.0%} en moins : {montant(a.du)} €")
    a.payer(date(2026, 10, 16))
    a.controler(date(2026, 11, 20), {"hectares": 60}, "60 hectares mesurés sur place", "Un contrôleur")
    print(f"Après un contrôle qui mesure 60 hectares au lieu de 70 : {montant(a.du)} €")
    a.payer(date(2026, 12, 15))
    for jour, nom, m in a.verses:
        print(f"  {jour:%d/%m/%Y}  {nom} : {montant(m)} €")
    for x in totaliser(a.mouvements()):
        print(f"Au budget de {x.annee}, {x.de} : {montant(round(x.montant * 1e6, 2))} €")


if __name__ == "__main__":
    main()
