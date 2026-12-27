"""An invented group, to try the app without inviting anyone: four people, one costed proposal in debate, one short text."""

from datetime import date, timedelta

from app.abonnements import services_proposes
from app.association import majorites, tarifs
from app.demandes import Envoi
from app.gestes_commune import PROPRE
from app.groupe import Groupe
from app.magasin import Magasin
from app.sante import CONSULTER, DEPOSER, PATIENT
from app.urbanisme import LIEUX
from modules.dette_publique.scenarios import RACINE
from modules.participation.consultations import AVIS, UN, Question
from modules.urbanisme.exemple import PIECES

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


RECETTES = (("73111", 135000), ("7411", 60000), ("7067", 15000))
DEPENSES = (("60612", 30000), ("6411", 95000), ("6413", 25000), ("645", 45000), ("633", 5000), ("65748", 10000))


def mairie_inventee(g: Groupe, maintenant, alix: str, noa: str) -> None:
    """A council of seven elected forty days ago. Noa becomes mayor, Sacha deputy, Lou is the accountant, Alix the secretary."""
    m, vrai = g.m, maintenant().astimezone().date()

    def au(jours: int) -> date:
        m.maintenant = lambda: maintenant() - timedelta(days=jours)
        return m.aujourdhui()

    def agir(qui: str, ou: str, acte: str, sur: str = "", /, **v) -> None:
        g.agir_commune(qui, ou, sur, acte, v)

    def options(champ: str, code: str = "compte") -> dict[str, str]:
        x = g.guichet(alix, "conseil")
        budget = next(c for c in g.gestes_commune(alix, "conseil", x)["point-budget"].champs(x) if c.code == champ)
        return {y.partition(" ")[0]: y for y in next(c for c in budget.champs if c.code == code).choix}

    def tenir(jours: int, **votes) -> None:
        seance = vrai - timedelta(days=jours)
        agir(alix, "conseil", "convocation", seance=seance)
        au(jours)
        agir(alix, "conseil", "tenue", f"CM-{seance}", **{f"presence_{i}": "Présent" for i in range(1, 8)}, **votes)

    g.ouvrir_commune(alix, "exemple-fr-commune", "Ville-Modèle")
    prenoms = ("Noa", "Sacha", "Camille", "Max", "Zoé", "Andrea", "Eden")
    elus = [{"nom": f"{p} Exemple", "naissance": date(1950 + 5 * i, 3, 1)} for i, p in enumerate(prenoms)]
    for x in elus[:2]:
        x["compte"] = x["nom"].partition(" ")[0]
    agir(alix, "conseil", "installation", elus=elus, agent_secretariat="Alix", agent_comptable="Lou")
    agir(alix, "conseil", "point-election-maire", objet="Élection du maire")
    agir(alix, "conseil", "point-election-adjoints", objet="Élection des adjoints", nombre=1)
    adjoints = [{"liste": "Ensemble", "adjoint_1": "Sacha Exemple", "tour_1": 6}]
    tenir(35, vote_1=[{"elu": "Noa Exemple", "tour_1": 5}, {"elu": "Max Exemple", "tour_1": 2}], vote_2=adjoints)
    agir(noa, "comptes", "exercice", debut=date(vrai.year, 1, 1), fin=date(vrai.year, 12, 31))
    lignes = {
        champ: [{"compte": options(champ)[c], "montant": n} for c, n in postes]
        for champ, postes in (("recettes", RECETTES), ("depenses", DEPENSES))
    }
    agir(alix, "conseil", "point-budget", objet=f"Budget {vrai.year}", annee=vrai.year, **lignes)
    emplois = [{"nom": "Adjoint technique", "service": "Voirie", "depuis": vrai - timedelta(days=28)}]
    agir(alix, "conseil", "point-emplois", objet="Création d'un emploi", emplois=emplois)
    tranches = [{"seuil": 0, "prix": 1}, {"seuil": 600, "prix": 2.5}, {"seuil": 1200, "prix": 4}]
    depuis = vrai - timedelta(days=20)
    agir(alix, "conseil", "point-tarifs", objet="Tarifs de la cantine", service="Cantine", depuis=depuis, tranches=tranches)
    tenir(28, vote_3=[{"elu": "Max Exemple", "choix": "contre"}, {"elu": "Zoé Exemple", "choix": "abstention"}])
    for numero in list(g.guichet(alix, "actes").c.actes.actes())[:2]:
        for formalite in ("publication", "transmission"):
            agir(alix, "actes", "formalite", numero, formalite=formalite)
        agir(alix, "actes", "execution", numero, certain=True)
    au(0)
    agir(noa, "actes", "decision", pouvoir=PROPRE, objet="Travaux rue des Essais", texte="La rue est fermée aux voitures pendant deux jours.")  # fmt: skip
    ariel = {"nom": "Exemple", "prenoms": "Ariel", "sexe": "féminin", "naissance": vrai - timedelta(days=2), "heure": "08:30"}
    agir(alix, "etat-civil", "naissance", **ariel, lieu="Ville-Modèle", parents="Camille et Max Exemple")
    agir(alix, "services", "famille", nom="Famille Exemple", quotient=640)
    agir(alix, "services", "inscription", service="Cantine", famille="Famille Exemple (famille-1)", personne="Léa Exemple")
    urbanisme_invente(g, alix, vrai)
    trou = {"correspondant": "Un voisin", "objet": "Un trou dans la rue des Essais", "service": "Voirie", "reponse": True}
    agir(alix, "courrier", "arrivee", **trou)
    banc = "Un banc est posé devant l'école.\n\nIl est entretenu par la commune."
    agir(alix, "conseil", "point-deliberation", objet="Un banc devant l'école", texte=banc)
    agir(alix, "conseil", "convocation", seance=vrai + timedelta(days=7))


def urbanisme_invente(g: Groupe, alix: str, jour: date) -> None:
    """A house that Lou would like to build, and Sacha's water."""
    lou = next(k for k, x in g.m.noms().items() if x == "Lou")

    def agir(qui: str, ou: str, acte: str, sur: str = "", /, **v) -> None:
        g.agir_commune(qui, ou, sur, acte, v)

    agir(alix, "conseil", "ouvrir-urbanisme", lieu=next(iter(LIEUX)))
    for nom in services_proposes().values():
        agir(alix, "conseil", "ouvrir-abonnement", service=nom)
    maison = [{"x": 23, "y": 6, "largeur": 9, "profondeur": 13}]
    agir(
        lou, "urbanisme", "projet", nom="Maison", parcelles=[{"parcelle": "A2"}], usage="Habitation", batiments=maison,
        m_hauteur=6, m_pleine_terre=40, m_places=2, m_logements=1, surface_creee=110, maison=True,
    )  # fmt: skip
    agir(lou, "urbanisme", "pieces", "projet-1", **{f"p_{p}": p in ("situation", "masse") for p in PIECES})
    fin = min(jour, date(2026, 12, 31))  # the prices of later years are not known
    agir(
        alix, "abonnements", "abonnement-fr-angers-eau", nom="Sacha Exemple", compte="Sacha", principale=True,
        depuis=fin - timedelta(days=300), index=120,
    )  # fmt: skip
    agir(alix, "abonnements", "releve", "abonne-1", le=fin, index=205)
    agir(alix, "abonnements", "facture", "abonne-1", certain=True)


def groupe_a_composer() -> tuple[Groupe, dict[str, tuple[str, str]]]:
    """Four people and no institution yet: a place to compose one and to try it."""
    g = Groupe(Magasin(":memory:"))
    alix = g.m.creer_compte("Alix")
    g.fonder("Atelier d'institutions", REGLES | {"registres": "exemple-petite-institution", "association": ""}, alix)
    autres = [g.accueillir(g.inviter(alix, ["membre"]), nom) for nom in ("Noa", "Sacha", "Lou")]
    return g, {alix: ("Alix", "qui organise, et compose l'institution")} | {c: (g.m.noms()[c], "membre") for c in autres}


def groupe_invente() -> tuple[Groupe, dict[str, tuple[str, str]]]:
    m = Magasin(":memory:")
    maintenant = m.maintenant
    m.maintenant = lambda: maintenant() - timedelta(days=40)  # a council is called days before it sits
    g = Groupe(m)
    alix = m.creer_compte("Alix")
    g.fonder("Atelier citoyen", REGLES, alix)
    noa, sacha, lou = (g.accueillir(g.inviter(alix, ["membre"]), nom) for nom in ("Noa", "Sacha", "Lou"))
    mairie_inventee(g, maintenant, alix, noa)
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
    adresse_lou = g.ecrire_registre(alix, lambda r, jour, par: r.inscrire(jour, "adresses", {"voie": "8 quai des Essais", "code_postal": "00000", "ville": "Ville-Modèle"}, par))  # fmt: skip
    g.ecrire_registre(alix, lambda r, jour, par: r.lier(jour, "habite", g.etat.relies[lou], adresse_lou, par))
    g.ouvrir_demarche(alix, "exemple-carte-de-transport")
    g.ouvrir_echanges(alix, "exemple-demandes-association")
    carte = g.deposer_demande(lou, "exemple-carte-de-transport", g.remplir_demande(lou, "exemple-carte-de-transport"), [])
    g.lire_registres(alix, carte, "soixante_ans")
    g.essayer_sante({sacha: "medecin", noa: "pharmacien"})
    for genre, texte in (("Ordonnance", "Sirop inventé, trois fois par jour."), ("Résultat d'analyse", "Tout va bien.")):
        g.agir_sante(sacha, DEPOSER, lou, {"type": genre, "texte": texte})
    g.agir_sante(lou, PATIENT["entourer"], None, {"pro": "Sacha", "jusqu": m.aujourdhui() + timedelta(days=365)})
    g.agir_sante(noa, CONSULTER, lou, {"urgence": "Personne inconsciente"})
    roles = {alix: "qui organise, préside et publie", noa: "membre", sacha: "membre", lou: "membre"}
    return g, {c: (m.noms()[c], r) for c, r in roles.items()}
