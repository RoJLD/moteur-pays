"""Three invented institutions, each with its own server on this machine: a request, a refusal, a newcomer, a stolen key.

python -m modules.federation.exemple
"""

from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from threading import Thread

from modules.demarches.dossier import Dossier, lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.echanges.exemple import AGENT
from modules.echanges.exemple import ouvrir as ouvrir_echanges
from modules.federation.annuaire import (
    ADMISSION,
    ADRESSE,
    FONDATION,
    SECOURS,
    Annuaire,
    ReglesFederation,
    approuver,
    lire_federation,
)
from modules.federation.noeud import Noeud, Transport
from modules.federation.reseau import envoyer, servir
from modules.federation.signature import nouvelle_cle, publique, signer
from modules.reglement import Irregularite

REGLES = RACINE / "regles"
JOUR = date(2027, 2, 1)
LOU = {"nom": "Exemple", "prenom": "Lou", "naissance": date(1960, 5, 4)}


@dataclass
class Horloge:
    instant: datetime = field(default_factory=lambda: datetime(2027, 2, 1, 9, 0, tzinfo=UTC))

    def __call__(self) -> datetime:
        return self.instant


def fonder(regles: ReglesFederation, cles: dict[str, bytes], adresses: dict[str, str], jour: date = JOUR) -> dict:
    """The first line of the list of members, signed by all of them."""
    membres = [{"code": k, "nom": k.capitalize(), "adresse": adresses[k], "cle": publique(c).hex()} for k, c in cles.items()]
    e = Annuaire().proposer(jour, FONDATION, nom="Fédération d'exemple", accord=str(regles.accord), membres=membres)
    for k, c in cles.items():
        approuver(e, k, lambda m, c=c: signer(c, m))
    return e


def ouvrir(transport: Transport = envoyer, adresses: dict[str, str] | None = None) -> tuple[dict[str, Noeud], str, Horloge]:
    """Two members, the code of the resident at the town hall, and the clock they share here."""
    e, fiche = ouvrir_echanges()
    regles, horloge = lire_federation(REGLES / "federation" / "exemple.toml"), Horloge()
    cles = {k: nouvelle_cle() for k in e.institutions}
    fondation = fonder(regles, cles, adresses or {k: f"https://{k}.exemple/" for k in cles})
    return (
        {
            k: Noeud(i, e.regles, regles, Annuaire.relire([fondation]), cles[k], transport, horloge)
            for k, i in e.institutions.items()
        },
        fiche,
        horloge,
    )


def demander(transports: Noeud) -> Dossier:
    demarche = lire_demarche(REGLES / "demarches" / "exemple-carte-de-transport.toml")
    connu = transports.preremplir("domicile", demarche, LOU)
    dossier = Dossier(demarche, "exemple/transports", "voyageur-12")
    dossier.deposer(JOUR, LOU | dict(connu.valeurs))
    return dossier


def main() -> None:
    noeuds, fiche, _ = ouvrir()
    mairie, transports = noeuds["mairie"], noeuds["transports"]
    serveurs = {k: servir(n) for k, n in noeuds.items()}
    for s in serveurs.values():
        Thread(target=s.serve_forever, daemon=True).start()
    # Each server got its address on starting: the members announce it, and the lists are brought together.
    for k, s in serveurs.items():
        ligne = mairie.annuaire.proposer(JOUR, ADRESSE, code=k, adresse=f"http://127.0.0.1:{s.server_port}/")
        noeuds[k].approuver(ligne)
        for n in noeuds.values():
            n.annuaire.ajouter(ligne)
    print("Deux institutions, deux serveurs, aucune base commune")
    dossier = demander(transports)
    print(f"Adresse reçue de la mairie : {dossier.evenements[0]['reponses']['voie']}")
    age = transports.lire("soixante_ans", AGENT, dossier)
    print(f"A 60 ans : {'oui' if age.oui else 'non'}, sans recevoir la date de naissance")
    print(f"Ce que Lou voit à la mairie : {len(mairie.institution.journal.lectures_de(fiche, JOUR))} lectures")
    print(f"Écarts entre les deux journaux : {'; '.join(transports.comparer('mairie')) or 'aucun'}")

    cle = nouvelle_cle()
    ligne = mairie.annuaire.proposer(
        JOUR, ADMISSION, code="bibliotheque", nom="Bibliothèque", adresse="https://bibliotheque.exemple/", cle=publique(cle).hex()
    )
    approuver(ligne, "nouvelle", lambda m: signer(cle, m))
    mairie.approuver(ligne)
    print(f"\nLa bibliothèque veut entrer. {mairie.annuaire.manquantes(ligne)}")
    transports.approuver(ligne)
    mairie.annuaire.ajouter(ligne)
    print(f"Les transports recopient la liste de la mairie : {transports.actualiser('mairie')} ligne nouvelle")

    voleur = replace(transports, annuaire=Annuaire.relire(transports.annuaire.evenements))  # the key, and the list of that day
    transports.cle = nouvelle_cle()
    ligne = mairie.annuaire.proposer(
        JOUR, SECOURS, code="transports", cle=publique(transports.cle).hex(), motif="Ordinateur volé"
    )
    approuver(ligne, "nouvelle", lambda m: signer(transports.cle, m))
    mairie.approuver(ligne)
    approuver(ligne, "bibliotheque", lambda m: signer(cle, m))
    for n in noeuds.values():
        n.annuaire.ajouter(ligne)
    try:
        voleur.lire("soixante_ans", AGENT, dossier)
    except Irregularite:
        print(f"\nAvec la clé volée, la mairie ne répond pas. Messages rejetés : {dict(mairie.rejets)}")
    print(f"Avec la nouvelle clé : {'oui' if transports.lire('soixante_ans', AGENT, dossier).oui else 'non'}")
    for s in serveurs.values():
        s.shutdown()
        s.server_close()


if __name__ == "__main__":
    main()
