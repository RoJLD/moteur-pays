"""An invented parent asks for the prime d'activité, is paid, reports a raise two months late, and gives back the difference.

python -m modules.versements.exemple
"""

import copy
from datetime import date

from modules.demarches.commande import DEMARCHES
from modules.demarches.dossier import ACCORD, Dossier, lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.regles.commande import montant
from modules.versements.suivi import Suivi, ajouter, flux, lire_versement

VERSEMENTS = RACINE / "regles" / "versements"
CAISSE = "La caisse"


def ouvrir(nom: str, reponses: dict, demande: date, decision: date, pieces: tuple[str, ...] = ("identite",)) -> Suivi:
    regles = lire_versement(VERSEMENTS / f"{nom}.toml")
    dossier = Dossier(lire_demarche(DEMARCHES / f"{regles.demarche}.toml"), "fr/caisse", "personne inventée")
    dossier.deposer(demande, reponses, pieces)
    dossier.decider(decision, ACCORD, "", CAISSE)
    return Suivi(regles, dossier)


def foyer(salaire: float) -> dict:
    parent = {"naissance": date(1990, 4, 12), "enfant": False, "salaire": salaire}
    enfant = {"naissance": date(2021, 2, 3), "enfant": True}
    return {"residence": True, "couple": False, "logement": True, "personnes": [parent, enfant]}


def derouler() -> Suivi:
    s = ouvrir("fr-prime-activite", foyer(1900), date(2026, 10, 5), date(2026, 10, 20))
    for mois in (11, 12):
        s.payer(date(2026, mois, 5))
    s.declarer(date(2026, 12, 10), foyer(2300), depuis=date(2026, 11, 1))  # the raise dates from November
    for i in range(6):
        jour = ajouter(date(2027, 1, 1), i).replace(day=5)
        if s.attendue(jour):
            s.declarer(jour, copy.deepcopy(foyer(2300)), depuis=ajouter(jour, -1))
        s.payer(jour)
    return s


def main() -> None:
    s = derouler()
    print(f"{s.regles.nom}, un parent et un enfant inventés\n")
    for e in s.evenements:
        if e["genre"] == "versement":
            (mois, du), retenue = next(iter(e["mois"].items())), sum(e["retenues"].values())
            suite = f", dont {montant(retenue)} € retenus" if retenue else ""
            texte = f"versement pour {mois:%m/%Y} : {montant(du)} € dus{suite}, {montant(e['net'])} € versés"
        elif e["genre"] == "trop-perçu":
            texte = f"trop-perçu {e['code']} de {montant(e['montant'])} €"
        elif e["genre"] == "déclaration":
            texte = f"déclaration à partir de {e['depuis']:%m/%Y}"
        else:
            texte = e["genre"]
        print(f"  {e['jour']:%d/%m/%Y}  {texte}")
    print(f"\nReste à rendre : {montant(s.reste('TP-1'))} €")
    for x in flux([s]):
        print(f"Au budget de {x.annee}, {x.de}, programme {x.programme} : {montant(round(x.montant * 1e6, 2))} €")


if __name__ == "__main__":
    main()
