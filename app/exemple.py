"""An invented group, to try the app without inviting anyone: four people, one costed proposal in debate, one short text."""

from datetime import date, timedelta

from app.demandes import Envoi
from app.groupe import Groupe
from app.magasin import Magasin
from modules.dette_publique.scenarios import RACINE
from modules.participation.consultations import AVIS, UN, Question

REGLES = {
    "droits": "exemple-groupe",
    "assemblee": "exemple-groupe",
    "vote": "exemple-majorite-simple",
    "actes": "exemple-association",
    "participation": "exemple-groupe",
    "conservation": "exemple-groupe",
    "vie_privee": "exemple-groupe",
    "registres": "exemple-petite-institution",
    "comptabilite": "fr-association",
}
TVA = """## Article 1

La TVA augmente d'un demi-point à partir de 2027.

## Article 2

La recette est rendue aux deux cinquièmes les plus modestes, au même montant pour chacun.

Le montant rendu est publié chaque année."""
SALLE = "La salle commune est ouverte à tous les membres le mercredi.\n\nLa clé est gardée par le secrétariat."


def groupe_invente() -> tuple[Groupe, dict[str, tuple[str, str]]]:
    m = Magasin(":memory:")
    g = Groupe(m)
    alix = m.creer_compte("Alix")
    g.fonder("Atelier citoyen", REGLES, alix)
    noa, sacha, lou = (g.accueillir(g.inviter(alix, ["membre"]), nom) for nom in ("Noa", "Sacha", "Lou"))
    reforme = (RACINE / "reformes" / "tva-contre-prime.toml").read_text(encoding="utf-8")
    tva = g.proposer(
        noa, "Rendre un demi-point de TVA aux plus modestes", TVA, "Les plus modestes y gagnent dès le premier jour.", reforme
    )
    g.argumenter(sacha, tva, "1", 1, "contre", "La hausse des prix touche aussi ceux qui ne reçoivent rien.")
    g.argumenter(noa, tva, "2", 1, "pour", "Le même montant pour chacun pèse plus dans un petit budget.")
    g.amender(sacha, tva, TVA.replace("à partir de 2027", "à partir de 2028"), "Laisser un an aux commerces.")
    g.amender(lou, tva, TVA + "\n\nCe texte est réexaminé au bout de trois ans.")
    g.proposer(lou, "Ouvrir la salle commune le mercredi", SALLE)
    g.creer_organisation(alix, "Club de la Rive", "membre", noa)
    g.lancer_petition(sacha, "Éclairer le chemin de l'école", "Le chemin est sombre dès 17 heures en hiver.")
    dans_un_mois = m.aujourdhui() + timedelta(days=30)
    questions = [Question("Quel soir vous convient ?", UN, ("Lundi", "Jeudi")), Question("Faut-il un repas partagé ?", AVIS)]
    g.ouvrir_consultation(alix, "La réunion mensuelle", "Elle dure deux heures.", questions, dans_un_mois)
    budget = g.ouvrir_budget(alix, "Projets du quartier", "Des projets faits dans l'année.", 10_000)
    for qui, titre, cout in (
        (noa, "Un banc devant l'école", 1_200),
        (sacha, "Un four partagé", 6_000),
        (lou, "Des nichoirs", 800),
    ):
        g.deposer_projet(qui, budget, titre, "", cout)
    recit = "La réunion de rentrée a réuni 34 personnes. Le four partagé a été demandé trois fois.\n".encode()
    g.verser(alix, "Compte rendu de la réunion de rentrée", "courant", m.aujourdhui(), "rentree.txt", recit)
    g.ecrire(lou, "Accès à la salle", "J'ai besoin d'une rampe pour venir aux séances. Est-ce possible ?")
    for x in ("exemple-subvention-association", "fr-prime-activite"):
        g.ouvrir_demarche(alix, x)
    envois = [Envoi("statuts", "statuts.txt", "Association du Four partagé.\n".encode())]
    reponses = {"association": "Le Four partagé", "montant": 1500, "objet": "projet"}
    g.deposer_demande(sacha, "exemple-subvention-association", reponses, envois)
    parent = {"naissance": date(1990, 4, 12), "enfant": False, "salaire": 1900}
    foyer = {"residence": True, "couple": False, "logement": True}
    foyer["personnes"] = [parent, {"naissance": date(2021, 2, 3), "enfant": True}]
    prime = g.deposer_demande(lou, "fr-prime-activite", foyer, [Envoi("identite", "carte.txt", b"Une carte inventee.")])
    g.decider_demande(alix, prime, "accord", "")
    fiches = [
        ("personnes", {"nom": "Exemple", "prenom": "Camille"}),
        ("adresses", {"voie": "3 rue des Essais", "code_postal": "00000", "localite": "Ville-Modèle", "pays": "FR"}),
        ("biens", {"nature": "matériel", "designation": "Four à pain", "reference": "M-1", "valeur": 850}),
    ]
    camille, adresse, four = (g.ecrire_registre(alix, lambda r, jour, par, x=x: r.inscrire(jour, *x, par)) for x in fiches)
    g.ecrire_registre(alix, lambda r, jour, par: r.lier(jour, "habite", camille, adresse, par))
    g.ecrire_registre(alix, lambda r, jour, par: r.lier(jour, "situe", four, adresse, par))
    annee, jour = m.aujourdhui().year, m.aujourdhui()
    for forme, valeurs in (
        ("exercice", {"debut": date(annee, 1, 1), "fin": date(annee, 12, 31)}),
        ("soldes", {"jour": jour, "avoirs": [{"compte": "512 Banque", "montant": 4200}],
                    "dettes": [{"compte": "106 Réserves", "montant": 4200}], "piece": "Comptes précédents"}),
        ("budget", {"exercice": str(annee), "jour": jour, "acte": "R1",
                    "recettes": [{"compte": "756 Cotisations", "montant": 1200}, {"compte": "74 Subventions d'exploitation", "montant": 3000}],
                    "depenses": [{"compte": "60 Achats", "montant": 1900}, {"compte": "61 Services extérieurs", "montant": 2300}]}),
        ("recette", {"jour": jour, "compte": "756 Cotisations", "montant": 840, "libelle": "Cotisations de 42 membres",
                     "piece": "Remise 1", "par": "512 Banque"}),
        ("somme-attendue", {"jour": jour, "compte": "74 Subventions d'exploitation", "montant": 3000, "tiers": "Ville",
                            "libelle": "Subvention pour le four", "piece": "Convention 12", "projet": "four"}),
        ("facture", {"jour": jour, "compte": "61 Services extérieurs", "montant": 462.4, "tiers": "Assureur",
                     "libelle": "Assurance de l'année", "piece": "Facture A-88"}),
    ):  # fmt: skip
        g.ecrire_comptes(alix, forme, valeurs)
    roles = {alix: "qui organise, préside et publie", noa: "membre", sacha: "membre", lou: "membre"}
    return g, {c: (m.noms()[c], r) for c, r in roles.items()}
