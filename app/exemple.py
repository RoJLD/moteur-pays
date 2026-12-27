"""An invented group, to try the app without inviting anyone: four people, one costed proposal in debate, one short text."""

from datetime import date, timedelta

from app.association import majorites, tarifs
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
    "registres": "fr-association",
    "comptabilite": "fr-association",
    "achats": "exemple-association",
    "subventions": "exemple-groupe",
    "association": "exemple-fr-statuts",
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
        ("adresses", {"voie": "3 rue des Essais", "code_postal": "00000", "ville": "Ville-Modèle"}),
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
    achat, _ = g.agir_achat(alix, None, "nouveau", {
        "objet": "Un four à pain plus grand", "categorie": "Achat", "estimation": 1500, "famille": "four",
        "criteres": [{"critere": "prix", "poids": 60}, {"critere": "consommation", "poids": 40}],
    })  # fmt: skip
    for entreprise, montant in (("Fours Durand", 1450), ("Maison Levain", 1290), ("Chaud Devant", 1610)):
        g.agir_achat(alix, achat, "offre", {"entreprise": entreprise, "montant": montant})
    aide = g.deposer_demande(
        noa,
        "exemple-subvention-association",
        reponses | {"association": "Club de la Rive", "montant": 400},
        [*envois, Envoi("comptes", "comptes.txt", "Comptes de l'année passée.\n".encode())],
    )
    for etape in ("recevabilité", "avis de la commission"):
        g.franchir_etape(alix, aide, etape, "")
    g.decider_demande(alix, aide, "accord", "", 300)
    for impot in ("fr-tva", "fr-impot-societes", "fr-impot-revenu"):
        g.ouvrir_impot(alix, impot)
    mois = f"fr-tva.{jour - timedelta(days=jour.day):%Y-%m}"
    g.agir_impot(sacha, "moi", mois, "declaration", {"ventes_20": 9000, "tva_payee": 620})
    g.agir_impot(alix, "I1", mois, "paiement", {"jour": jour, "montant": 700, "principal": True})
    g.agir_impot(alix, "I1", mois, "rectification", {
        "ventes_20": 9800, "tva_payee": 620, "texte": "Les ventes du marché de fin de mois ne sont pas dans la déclaration",
        "manquement": "bonne foi", "garantie": True,
    })  # fmt: skip
    g.ouvrir_paie(alix, "fr-association-non-cadre")
    g.regler_paie(
        alix,
        {"identite": "Atelier citoyen, 3 rue des Essais, 00000 Ville-Modèle", "effectif_50": False, "taux_accidents": 0.0151},
    )
    # The rates are known for 2026 only: later, the month to pay is still one of that year.
    debut = (min(jour, g.etat.paies["fr-association-non-cadre"].valable[1]).replace(day=1) - timedelta(days=1)).replace(day=1)
    g.agir_personnel(alix, "fr-association-non-cadre", "embauche", {
        "nom": "Exemple Lou", "compte": "Lou", "emploi": "Animation", "debut": debut, "jours": "lundi, mardi, mercredi, jeudi",
        "salaire_base": 1560, "temps": 0.8, "complementaire_agent": 18, "complementaire_employeur": 18,
    })  # fmt: skip
    g.agir_personnel(alix, "", "paie", {"variables": [{"contrat": "Exemple Lou (contrat-1)", "frais": 25}]})
    g.ouvrir_biens(alix, "fr-association")
    for nom, categorie, valeur, annees in (
        ("Four à pain", "Matériel d'activité", 850, 1),
        ("Extincteur de la salle", "Extincteurs", 0, 2),
    ):
        depuis = jour - timedelta(days=365 * annees)
        g.agir_biens(
            alix, "", "entree", {"nom": nom, "categorie": categorie, "lieu": "Salle commune", "valeur": valeur, "depuis": depuis}
        )
    tarif = next(iter(tarifs(g.atelier(alix))))
    bureau = [
        {"b_fonction": f, "nom": "Exemple", "prenom": p, "naissance": date(n, 5, 2), "a_tarif": tarif, "a_compte": p}
        for f, p, n in (("Présidence", "Alix", 1980), ("Trésorerie", "Noa", 1991), ("Secrétariat", "Sacha", 1975))
    ]
    g.agir(alix, "fondation", {"nom": "Atelier citoyen", "bureau": bureau})
    membre = {
        "nom": "Exemple",
        "prenom": "Lou",
        "naissance": date(1988, 3, 9),
        "courriel": "lou@exemple.fr",
        "a_tarif": tarif,
        "a_compte": "Lou",
    }
    g.agir(sacha, "adhesion", membre)
    x = g.atelier(noa)
    majorite = next(iter(majorites(x)))
    for rang, due in enumerate(x.dues()[:2], 2):
        g.agir(noa, "encaissement", {"appel": due, "jour": jour, "par": "512 Banque", "piece": f"Remise {rang}"})
    g.agir(
        noa,
        "don",
        {"jour": jour, "montant": 150, "donateur": "Exemple Lou", "par": "512 Banque", "piece": "Virement 8", "projet": "four"},
    )
    g.agir(alix, "assemblee", {
        "seance": jour + timedelta(days=21), "discussions": [{"objet": "Rapport moral"}], "depuis": date(annee + 1, 9, 1),
        "tarifs": [{"a_tarif": tarif, "montant": 45}],
        "resolutions": [{"objet": "Four partagé", "texte": "Le four sert aussi aux voisins, le dimanche.", "vote": majorite}],
        "elections": [{"fonction": "Secrétariat", "candidat": f"Exemple {p}"} for p in ("Lou", "Sacha")],
    })  # fmt: skip
    roles = {alix: "qui organise, préside et publie", noa: "membre", sacha: "membre", lou: "membre"}
    return g, {c: (m.noms()[c], r) for c, r in roles.items()}
