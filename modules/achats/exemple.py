"""An invented town in 2026: a playground rebuilt after a call for offers, small purchases, and a grant to an invented club.

Its books follow `modules/comptabilite`, so every contract is refused when the credits are missing.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from modules.achats.marche import Critere, Marche
from modules.achats.regles import lire_regles_achats, lire_regles_subventions
from modules.achats.subvention import Subvention
from modules.comptabilite.livre import Comptes
from modules.comptabilite.regles import lire_regles
from modules.demarches.commande import DEMARCHES
from modules.demarches.dossier import ACCORD, Dossier, lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite

ACHATS, SUBVENTIONS = RACINE / "regles" / "achats", RACINE / "regles" / "subventions"
MAIRIE, COMPTABLE, BANQUE = "mairie", "comptable", "515"
JOUR = date(2026, 12, 20)


@dataclass
class Exemple:
    comptes: Comptes
    marches: list[Marche]
    subventions: list[Subvention]
    refus: list[str]  # what the rules stopped on the way


def ouvrir_comptes() -> Comptes:
    c = Comptes(lire_regles("fr-commune-m57"), "fr/commune_inventee")
    c.ouvrir(date(2026, 1, 1), date(2026, 12, 31), MAIRIE)
    c.reprendre(date(2026, 1, 1), {"515": 400000, "102": -400000}, "Balance 2025", COMPTABLE)
    lignes = [
        ("depense", "60632", 80000), ("depense", "65748", 30000), ("depense", "023", 190000), ("recette", "73111", 300000),
        ("depense", "2151", 190000), ("recette", "021", 190000),
    ]  # fmt: skip
    c.voter(2026, date(2026, 3, 20), lignes, "DEL-2026-007", MAIRIE)
    return c


def aire_de_jeux(comptes: Comptes, refus: list[str]) -> Marche:
    criteres = (Critere("prix", "3/5"), Critere("qualité", "2/5"))
    regles = lire_regles_achats(ACHATS / "fr-commande-publique.toml")
    m = Marche(regles, "collectivite", "Refaire l'aire de jeux", "travaux", date(2026, 4, 7), 130000, criteres, duree_mois=4)
    try:
        m.publier(date(2026, 4, 10), ["site de la ville"], date(2026, 5, 11))
    except Irregularite as e:
        refus.append(str(e))
    m.publier(date(2026, 4, 10), ["BOAMP", "site de la ville"], date(2026, 5, 11))
    for jour, entreprise, montant in ((4, "Jardins du Pont", 118000), (7, "Bâtir Clair", 126000), (11, "Travaux Dubosc", 109000)):
        m.recevoir(date(2026, 5, jour), entreprise, montant)
    for entreprise, note in (("Jardins du Pont", 90), ("Bâtir Clair", 70), ("Travaux Dubosc", 60)):
        m.noter(date(2026, 5, 18), entreprise, "qualité", note, "service technique")
    m.attribuer(date(2026, 5, 20), "Jardins du Pont", MAIRIE)
    m.informer(date(2026, 5, 21))
    m.signer(date(2026, 6, 3), MAIRIE, comptes, "2151", tva="1/5")
    m.modifier(date(2026, 7, 1), 9000, "faible", "Sol à drainer, découvert en creusant", MAIRIE)
    try:
        m.modifier(date(2026, 7, 20), 12000, "faible", "Un second portique", MAIRIE)
    except Irregularite as e:
        refus.append(str(e))
    m.constater(date(2026, 8, 31), 127000, "Aire de jeux terminée", "service technique")
    facture = m.facturer(date(2026, 9, 2), 127000, "Facture JP-31", MAIRIE)
    m.payer(date(2026, 10, 14), facture, BANQUE, COMPTABLE)
    m.terminer(date(2026, 10, 15), MAIRIE)
    return m


def petits_achats(comptes: Comptes) -> list[Marche]:
    regles, faits = lire_regles_achats(ACHATS / "fr-commande-publique.toml"), []
    for mois, montant in ((10, 21000), (11, 24000), (12, 19000)):
        m = Marche(
            regles,
            "collectivite",
            "Mobilier des écoles",
            "fournitures",
            date(2026, mois, 16),
            montant,
            famille="mobilier scolaire",
        )
        m.recevoir(date(2026, mois, 16), "Meubles Lenoir", montant)
        m.attribuer(date(2026, mois, 17), "Meubles Lenoir", MAIRIE)
        m.signer(date(2026, mois, 17), MAIRIE, comptes, "60632", tva="1/5")
        faits.append(m)
        if mois == 10:
            m.constater(date(2026, 10, 27), montant, "Tables livrées", "service des écoles")
            m.facturer(date(2026, 10, 28), montant, "Facture L-7", MAIRIE)  # still unpaid at the end of the example
    return faits


def subvention_du_club(comptes: Comptes, refus: list[str]) -> Subvention:
    dossier = Dossier(lire_demarche(DEMARCHES / "exemple-subvention-association.toml"), "fr/commune_inventee", "Club des Cimes")
    reponses = {"association": "Club des Cimes", "montant": 25000, "objet": "projet", "debut": date(2026, 6, 1)}
    dossier.deposer(date(2026, 3, 2), reponses, ["statuts", "comptes"])
    for jour, etape in ((9, "recevabilité"), (23, "avis de la commission")):
        dossier.franchir(date(2026, 3, jour), etape)
    dossier.decider(date(2026, 3, 30), ACCORD, "", "conseil municipal", montant=24000)
    regles = lire_regles_subventions(SUBVENTIONS / "fr-associations.toml")
    s = Subvention(regles, dossier, "Stages d'été pour les jeunes", date(2026, 12, 31), cout=40000)
    try:
        s.engager(date(2026, 4, 1), MAIRIE, comptes, "65748")
    except Irregularite as e:
        refus.append(str(e))
    versements = {date(2026, 4, 20): Decimal(16000), date(2026, 10, 20): Decimal(8000)}
    s.convenir(date(2026, 4, 8), "Trois stages en juillet et août", versements, proportionnelle=True)
    s.engager(date(2026, 4, 8), MAIRIE, comptes, "65748")
    return s


def derouler() -> Exemple:
    comptes, refus = ouvrir_comptes(), []
    s = subvention_du_club(comptes, refus)
    s.payer(date(2026, 4, 22), s.ordonner(date(2026, 4, 20), 16000, MAIRIE), BANQUE, COMPTABLE)
    m = aire_de_jeux(comptes, refus)
    petits = petits_achats(comptes)
    return Exemple(comptes, [m, *petits], [s], refus)
