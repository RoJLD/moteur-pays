"""An invented group, to try the app without inviting anyone: four people, one costed proposal in debate, one short text."""

from datetime import timedelta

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
    roles = {alix: "qui organise, préside et publie", noa: "membre", sacha: "membre", lou: "membre"}
    return g, {c: (m.noms()[c], r) for c, r in roles.items()}
