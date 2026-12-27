"""Invented people: a birth, a move, a passport, and a town that elects its council.

python -m modules.vie_civile.exemple
"""

from datetime import date

from modules.demarches.guichet import lire_guichet, preparer
from modules.dette_publique.scenarios import RACINE
from modules.regles.commande import montant
from modules.versements.creance import recettes
from modules.vie_civile.elections import BLANC, Bureau, ListeElectorale, attribuer, lire_election
from modules.vie_civile.titres import demander, lire_titres

REGLES = RACINE / "regles" / "vie_civile"
TOUR = date(2032, 3, 14)


def voter() -> Bureau:
    liste = ListeElectorale(lire_election(REGLES / "fr-elections-municipales.toml"), TOUR)
    for n in range(40):
        liste.inscrire(date(2031, 6, 1), f"e{n}", date(1970, 1, 1 + n % 28))
    bureau = Bureau(liste, TOUR, ("Ensemble", "Demain", "Autrement"))
    bureau.donner_procuration("e39", "e0")
    for n in range(40):
        bulletin = "Ensemble" if n < 21 else "Demain" if n < 33 else "Autrement" if n < 38 else BLANC
        bureau.voter(f"e{n}", bulletin, porteur="e0" if n == 39 else None)
    return bureau


def main() -> None:
    evenements = (
        ("fr-naissance", {"maries": False, "reconnu": True}, date(2027, 3, 1)),
        (
            "fr-demenagement",
            {"locataire": True, "preavis_court": True, "vehicule": True, "trois_enfants": False},
            date(2027, 6, 1),
        ),
    )
    for nom, reponses, jour in evenements:
        g = lire_guichet(REGLES / f"{nom}.toml")
        print(f"{g.nom}, le {jour:%d/%m/%Y} :")
        for e in preparer(g, reponses, jour):
            print(f"  avant le {e.finir:%d/%m/%Y} inclus : {e.formalite.nom} ({e.formalite.aupres})")
    demande = demander(lire_titres(REGLES / "fr-titres.toml"), "passeport", date(2010, 5, 2), date(2027, 1, 11))
    demande.creance.payer(date(2027, 1, 11), demande.prix)
    print(f"\nPasseport à 16 ans : {montant(demande.prix)} €, valable jusqu'au {demande.valable_jusquau:%d/%m/%Y}")
    for x in recettes([demande.creance]):
        print(f"Au budget de {x.annee}, {x.vers} : {montant(round(x.montant * 1e6, 2))} €")
    bureau = voter()
    regles, voix = bureau.liste.regles, bureau.depouiller()
    print(f"\nÉlection du {TOUR:%d/%m/%Y}, inscription jusqu'au {regles.limite(TOUR):%d/%m/%Y}")
    r = attribuer(regles, voix, 15)
    for nom, n in voix.most_common():
        print(f"  {nom} : {n} voix" + (f", {r.sieges.get(nom, 0)} sièges" if nom != BLANC else ""))


if __name__ == "__main__":
    main()
