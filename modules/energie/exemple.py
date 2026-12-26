"""An invented household: an energy voucher, a bill, and what the supplier may do when it is not paid.

python -m modules.energie.exemple
"""

from datetime import date

from modules.demarches.commande import DEMARCHES
from modules.demarches.dossier import ACCORD, Dossier, lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.energie.cheque import Cheque, lire_cheque
from modules.energie.facture import facturer, lire_tarif
from modules.energie.impaye import calendrier, lire_impaye, permis
from modules.regles.commande import montant
from modules.versements.flux import totaliser

REGLES = RACINE / "regles" / "energie"


def obtenir(revenu: float = 9000, personnes: int = 3, decision: date = date(2026, 10, 12)) -> Cheque:
    dossier = Dossier(lire_demarche(DEMARCHES / "fr-cheque-energie.toml"), "fr/etat", "foyer inventé")
    dossier.deposer(
        date(2026, 9, 14), {"revenu": revenu, "personnes": personnes, "contrat": True}, ["identite", "impot", "contrat"]
    )
    dossier.decider(decision, ACCORD, "", "Une agente")
    return Cheque(lire_cheque(REGLES / "fr-cheque.toml"), dossier)


def main() -> None:
    cheque = obtenir()
    print(f"Chèque énergie : {montant(cheque.montant)} €, valable jusqu'au {cheque.valable_jusquau:%d/%m/%Y}")
    f = facturer(lire_tarif(REGLES / "fr-tarif-reglemente.toml"), date(2026, 9, 1), date(2026, 11, 1), 6, 700)
    print(f"Facture de deux mois : {montant(f.total)} €, dont {montant(f.accise)} € d'accise et {montant(f.tva)} € de TVA")
    print(f"Reste à payer avec le chèque : {montant(cheque.regler(date(2026, 11, 5), f.total))} €")
    regles, echeance = lire_impaye(REGLES / "fr-impaye.toml"), date(2026, 11, 20)
    c = calendrier(regles, echeance)
    print(f"Sans paiement au {echeance:%d/%m/%Y}, rien n'est permis au fournisseur avant le {c.agir:%d/%m/%Y}")
    for jour in (date(2027, 1, 15), date(2027, 4, 1)):
        print(f"  le {jour:%d/%m/%Y}, avec un chèque énergie : {permis(regles, echeance, jour, cheque=True)}")
    for x in totaliser(cheque.mouvements()):
        print(f"Au budget de {x.annee}, {x.de}, programme {x.programme} : {montant(round(x.montant * 1e6, 2))} €")


if __name__ == "__main__":
    main()
