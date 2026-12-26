"""An invented group, to try the app without inviting anyone: four people, one costed proposal in debate, one short text."""

from app.groupe import Groupe
from app.magasin import Magasin
from modules.dette_publique.scenarios import RACINE

REGLES = {
    "droits": "exemple-groupe",
    "assemblee": "exemple-groupe",
    "vote": "exemple-majorite-simple",
    "actes": "exemple-association",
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
    roles = {alix: "qui organise, préside et publie", noa: "membre", sacha: "membre", lou: "membre"}
    return g, {c: (m.noms()[c], r) for c, r in roles.items()}
