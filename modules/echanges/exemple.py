"""An invented resident asks for a transport card. The town hall already knows the address: nobody asks for it again.

python -m modules.echanges.exemple
"""

from datetime import date

from modules.demarches.dossier import Dossier, lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.droits.mandats import Mandat, Mandats, lire_droits
from modules.echanges.echanges import Echanges, Institution, JournalAcces, comparer
from modules.echanges.regles import lire_echanges
from modules.registres.registres import Registres
from modules.registres.regles import lire_regles_registres

REGLES = RACINE / "regles"
JOUR = date(2027, 2, 1)
AGENT, CONTROLE = "agent-7", "agent-2"


def ouvrir() -> tuple[Echanges, str]:
    """The two institutions, and the code of the resident at the town hall."""
    echanges = lire_echanges(REGLES / "echanges" / "exemple-mairie-et-transports.toml")
    registres = lire_regles_registres(REGLES / "registres" / "exemple-petite-institution.toml")
    droits = lire_droits(REGLES / "droits" / "exemple-groupe.toml")

    def institution(code: str) -> Institution:
        mandats = Mandats(droits, [Mandat(f"m-{a}", a, "secretariat", date(2026, 1, 1)) for a in (AGENT, CONTROLE)])
        return Institution(code, Registres(registres), mandats, JournalAcces(echanges))

    mairie, transports = institution("mairie"), institution("transports")
    r = mairie.registres
    lou = {"nom": "Exemple", "prenom": "Lou", "naissance": date(1960, 5, 4), "contact": "06 00 00 00 00"}
    fiche = r.inscrire(date(2027, 1, 4), "personnes", lou, "accueil")
    rue = r.inscrire(
        date(2027, 1, 4), "adresses", {"voie": "3 rue des Tilleuls", "localite": "Exempleville", "pays": "FR"}, "accueil"
    )
    r.lier(date(2027, 1, 4), "habite", fiche, rue, "accueil")
    return Echanges(echanges, [mairie, transports]), fiche


def demander(e: Echanges) -> Dossier:
    demarche = lire_demarche(REGLES / "demarches" / "exemple-carte-de-transport.toml")
    identite = {"nom": "Exemple", "prenom": "Lou", "naissance": date(1960, 5, 4)}
    connu = e.preremplir(JOUR, "domicile", demarche, identite)
    dossier = Dossier(demarche, "exemple/transports", "voyageur-12")
    dossier.deposer(JOUR, identite | dict(connu.valeurs))
    return dossier


def main() -> None:
    e, fiche = ouvrir()
    dossier = demander(e)
    reponses = dossier.evenements[0]["reponses"]
    print(f"Adresse remplie sans la redemander : {reponses['voie']}, {reponses['localite']}")
    age = e.lire(date(2027, 2, 3), "soixante_ans", AGENT, dossier)
    print(f"L'agent demande si la personne a 60 ans : {'oui' if age.oui else 'non'}. Il ne reçoit pas la date de naissance")
    mairie, transports = e.institutions["mairie"], e.institutions["transports"]
    vues = mairie.journal.lectures_de(fiche, date(2027, 2, 4))
    print("\nCe que Lou voit à la mairie :")
    for x in vues:
        print(f"  {x['jour']:%d/%m/%Y}  {x['par']} a lu : {', '.join(x['champs'])}. {x['pourquoi']}")
    mairie.journal.signaler(date(2027, 2, 5), fiche, vues[-1]["code"], "Pourquoi mon âge ?")
    print(f"\nÀ examiner par quelqu'un d'autre : {', '.join(mairie.journal.a_examiner().values())}")
    mairie.journal.repondre(date(2027, 2, 6), vues[-1]["code"], "Le tarif dépend de l'âge", CONTROLE)
    print(f"Écarts entre les deux journaux : {'; '.join(comparer(mairie, transports)) or 'aucun'}")


if __name__ == "__main__":
    main()
