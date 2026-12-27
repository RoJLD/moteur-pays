from datetime import UTC, date, datetime

import pytest

from app.groupe import Groupe
from app.magasin import Magasin
from modules.reglement import Irregularite
from tests.test_app_groupe import REGLES, Horloge, relire
from tests.test_app_serveur import essai  # noqa: F401

RECETTES = [("73111", 60000), ("7411", 20000)]
DEPENSES = [("6411", 40000), ("645", 20000), ("633", 2000), ("60612", 18000)]


def le(h, *jour):
    h.instant = datetime(*jour, 12, tzinfo=UTC)


def choix(champs, code, debut, liste=None):
    """The option of a form that starts with some words."""
    champ = next(c for c in champs if c.code == code)
    if liste:
        champ = next(c for c in champ.champs if c.code == liste)
    return next(x for x in champ.choix if x.startswith(debut))


def agir(g, qui, ou, acte, sur="", /, **v):
    return g.agir_commune(qui, ou, sur, acte, v)


def champs(g, qui, ou, acte, objet=""):
    x = g.guichet(qui, ou, objet)
    return g.gestes_commune(qui, ou, x)[acte].champs(x)


def tenir(g, h, ada, jour, **votes):
    """Hold the sitting prepared, everyone being there, and carry out what it decided."""
    agir(g, ada, "conseil", "convocation", seance=date(*jour))
    le(h, *jour)
    code = f"CM-{date(*jour)}"
    agir(g, ada, "conseil", "tenue", code, **{f"presence_{i}": "Présent" for i in range(1, 6)}, **votes)
    return code


def finir(g, qui, numero, jusqu_au_bout=True):
    for f in ("publication", "transmission"):
        agir(g, qui, "actes", "formalite", numero, formalite=f)
    if jusqu_au_bout:
        return agir(g, qui, "actes", "execution", numero, certain=True)
    return None


def exercice(g, bob, dan):
    agir(g, bob, "comptes", "exercice", debut=date(2026, 1, 1), fin=date(2026, 12, 31))
    banque, dotation = (
        {"compte": c, "montant": 9000} for c in ("515 Compte au Trésor", "102 Dotations, fonds divers et réserves")
    )
    x = champs(g, dan, "comptes", "soldes")
    banque["compte"], dotation["compte"] = choix(x, "avoirs", "515", "compte"), choix(x, "dettes", "102", "compte")
    agir(g, dan, "comptes", "soldes", jour=date(2026, 9, 7), avoirs=[banque], dettes=[dotation], piece="Balance")


def budget(g, qui):
    x = champs(g, qui, "conseil", "point-budget")
    lignes = {
        cote: [{"compte": choix(x, cote, c + " ", "compte"), "montant": m} for c, m in postes]
        for cote, postes in (("recettes", RECETTES), ("depenses", DEPENSES))
    }
    agir(g, qui, "conseil", "point-budget", objet="Budget 2026", annee=2026, delegation=7.5, **lignes)


@pytest.fixture
def mairie(tmp_path):
    """Ada organises the group and is the secretary. Bob becomes mayor, Chloé his deputy. Dan is the accountant."""
    h = Horloge()
    le(h, 2026, 9, 1)
    g = Groupe(Magasin(tmp_path / "groupe.db", h))
    ada = g.m.creer_compte("Ada")
    g.fonder("Les voisins", REGLES, ada)
    bob, chloe, dan = (g.accueillir(g.inviter(ada, ["membre"]), nom) for nom in ("Bob", "Chloé", "Dan"))
    g.ouvrir_commune(ada, "exemple-fr-commune", "Ville-Modèle")
    elus = [
        {"nom": f"{p} Exemple", "naissance": date(1950 + i, 3, 1), **({"compte": p} if p in ("Bob", "Chloé") else {})}
        for i, p in enumerate(("Bob", "Chloé", "Max", "Zoé", "Luc"))
    ]
    agir(g, ada, "conseil", "installation", elus=elus, agent_secretariat="Ada", agent_comptable="Dan")
    agir(g, ada, "conseil", "point-election-maire", objet="Élection du maire")
    agir(g, ada, "conseil", "point-election-adjoints", objet="Élection des adjoints", nombre=1)
    tenir(
        g, h, ada, (2026, 9, 7),
        vote_1=[{"elu": "Bob Exemple", "tour_1": 2, "tour_2": 3}, {"elu": "Max Exemple", "tour_1": 2, "tour_2": 1}],
        vote_2=[{"liste": "Ensemble", "adjoint_1": "Chloé Exemple", "tour_1": 5}],
    )  # fmt: skip
    return g, h, (ada, bob, chloe, dan)


def test_a_mayor_is_elected_then_a_budget_voted_and_carried_out(mairie):
    g, h, (ada, bob, chloe, dan) = mairie
    c = g.guichet(ada, "conseil").c
    assert c.maire(date(2026, 9, 7)) == bob and c.en_place("adjoint", date(2026, 9, 7)) == [chloe]
    pv = c.etat.reunions["CM-2026-09-07"].pv
    assert len(pv["points"][0]["votes"]) == 2 and pv["points"][0]["votes"][0]["bulletins"] is None
    exercice(g, bob, dan)
    budget(g, ada)
    with pytest.raises(Irregularite, match="trop tard"):
        agir(g, ada, "conseil", "convocation", seance=date(2026, 9, 9))
    seance = tenir(g, h, ada, (2026, 9, 14), vote_1=[{"elu": "Max Exemple", "choix": "contre"}])
    assert g.guichet(ada, "conseil").c.etat.reunions[seance].pv["points"][0]["votes"][0]["decompte"]["contre"] == 1
    with pytest.raises(Irregularite):  # not binding yet
        agir(g, ada, "actes", "execution", "DEL-2026-001", certain=True)
    with pytest.raises(Irregularite):  # and nobody else may read it before it is published
        g.guichet(dan, "actes", "DEL-2026-001")
    assert finir(g, ada, "DEL-2026-001") == "Budget 2026 inscrit"
    g = relire(g)
    assert g.guichet(dan, "actes", "DEL-2026-001") and g.controler() == []
    assert g.guichet(dan, "comptes").c.comptes.exercice(2026).vote == date(2026, 9, 14)
    assert any("a publié l'acte DEL-2026-001" in a.texte for a in g.avis_de(chloe)[0])
    assert any("convoqué le 14/09/2026" in a.texte for a in g.avis_de(chloe)[0])


def test_functions_give_the_rights_not_the_roles_of_the_group(mairie):
    g, _, (ada, bob, chloe, dan) = mairie
    for qui, ou, acte, v in (
        (dan, "conseil", "convocation", {"seance": date(2026, 9, 20)}),
        (ada, "actes", "decision", {}),
        (ada, "conseil", "fonction", {}),
        (chloe, "comptes", "exercice", {}),
        (bob, "comptes", "soldes", {}),
    ):
        with pytest.raises(Irregularite):
            g.agir_commune(qui, ou, "", acte, v)
    for qui, ou in ((dan, "etat-civil"), (dan, "services"), (chloe, "courrier"), (chloe, "personnel")):
        with pytest.raises(Irregularite, match="Introuvable"):
            g.guichet(qui, ou)
    agir(g, bob, "conseil", "fonction", sens="Confier", fonction="Accueil des enfants", compte="Chloé")
    assert g.sert(chloe, "services")
    agir(g, bob, "conseil", "fonction", sens="Retirer", fonction="Accueil des enfants", compte="Chloé")
    assert not g.sert(chloe, "services")


def test_a_sitting_without_a_quorum_comes_back(mairie):
    g, h, (ada, *_) = mairie
    agir(g, ada, "conseil", "point-deliberation", objet="Le banc", texte="Un banc est posé.\n\nIl est en bois.")
    agir(g, ada, "conseil", "convocation", seance=date(2026, 9, 14))
    le(h, 2026, 9, 14)
    presents = {"presence_1": "Présent", "presence_2": "Présent"} | {f"presence_{i}": "Absent" for i in (3, 4, 5)}
    assert "quorum" in agir(g, ada, "conseil", "tenue", "CM-2026-09-14", **presents)
    agir(g, ada, "conseil", "convocation", seance=date(2026, 9, 18))
    le(h, 2026, 9, 18)
    pouvoir = presents | {"presence_3": "Absent, vote confié à Bob Exemple"}
    with pytest.raises(Irregularite, match="absents sans pouvoir"):
        agir(g, ada, "conseil", "tenue", "CM-2026-09-18", **pouvoir, vote_1=[{"elu": "Luc Exemple", "choix": "contre"}])
    assert "DEL-2026-001" in agir(g, ada, "conseil", "tenue", "CM-2026-09-18", **pouvoir)
    x = g.guichet(ada, "actes", "DEL-2026-001")
    assert len(x.c.actes.actes()["DEL-2026-001"]["texte"]["articles"]) == 2 and not x.carnet.points
    assert g.controler() == []


def test_whoever_has_an_interest_must_withdraw(mairie):
    g, h, (ada, *_) = mairie
    agir(g, ada, "conseil", "point-deliberation", objet="Un terrain", texte="Le terrain est vendu.", retraits=[{"elu": "Zoé Exemple"}])  # fmt: skip
    agir(g, ada, "conseil", "convocation", seance=date(2026, 9, 14))
    le(h, 2026, 9, 14)
    tous = {f"presence_{i}": "Présent" for i in range(1, 6)}
    with pytest.raises(Irregularite, match="doivent se retirer du vote, Zoé"):
        agir(g, ada, "conseil", "tenue", "CM-2026-09-14", **tous)
    agir(g, ada, "conseil", "tenue", "CM-2026-09-14", **tous, vote_1=[{"elu": "Zoé Exemple", "choix": "se retire"}])


def test_the_mayor_leaves_the_chair_for_the_accounts(mairie):
    g, h, (ada, bob, chloe, dan) = mairie
    exercice(g, bob, dan)
    le(h, 2027, 3, 1)
    agir(g, ada, "conseil", "point-comptes", objet="Comptes 2026", annee=2026)
    seance = tenir(g, h, ada, (2027, 3, 8))
    pv = g.guichet(ada, "conseil").c.etat.reunions[seance].pv
    assert pv["points"][0]["votes"][0]["deports"] == [bob] and any(chloe in x for x in pv["incidents"])
    assert "clos" in finir(g, ada, "DEL-2027-001")


def test_the_mayor_decides_alone_only_what_was_delegated(mairie):
    g, h, (ada, bob, *_) = mairie
    v = {"objet": "Un marché", "texte": "Le marché est signé.", "montant": 3000}
    marches = "Passer et signer les marchés, quand les crédits sont prévus"
    with pytest.raises(Irregularite):
        agir(g, bob, "actes", "decision", pouvoir=marches, **v)
    agir(g, ada, "conseil", "point-delegations", objet="Délégations", pouvoirs=[{"pouvoir": marches, "plafond": 4000}])
    tenir(g, h, ada, (2026, 9, 14))
    finir(g, ada, "DEL-2026-001")
    assert "DEC-2026-001" in agir(g, bob, "actes", "decision", pouvoir=marches, **v)
    with pytest.raises(Irregularite, match="le conseil décide"):
        agir(g, bob, "actes", "decision", pouvoir=marches, **v | {"montant": 5000})
    assert any("Rendre compte" in quoi for _, quoi in g.guichet(bob, "actes").c.a_faire(date(2026, 9, 14)))


def test_hiring_paying_and_who_sees_it(mairie):
    g, h, (ada, bob, chloe, dan) = mairie
    exercice(g, bob, dan)
    budget(g, ada)
    agir(g, ada, "conseil", "point-emplois", objet="Un emploi", emplois=[{"nom": "Adjoint technique", "service": "Voirie", "depuis": date(2026, 9, 14)}])  # fmt: skip
    tenir(g, h, ada, (2026, 9, 14))
    finir(g, ada, "DEL-2026-001")
    finir(g, ada, "DEL-2026-002")
    agir(g, bob, "personnel", "employeur", identite="Ville-Modèle", effectif_50=False, taux_accidents=0.0166, taux_centre_gestion=0.011)  # fmt: skip
    contrat = {"nom": "Exemple Dan", "compte": "Dan", "emploi": "Adjoint technique", "debut": date(2026, 9, 14), "jours": "lundi, mardi, mercredi, jeudi, vendredi", "indice": 380}  # fmt: skip
    contrat["poste"] = choix(champs(g, bob, "personnel", "embauche", "titulaire"), "poste", "Adjoint")
    agir(g, bob, "personnel", "embauche", "titulaire", **contrat)
    assert g.guichet(dan, "personnel", "contrat-1") and "380" in g.mes_donnees(dan)
    with pytest.raises(Irregularite):
        g.guichet(chloe, "personnel", "contrat-1")
    le(h, 2026, 9, 30)
    assert g.essayer_paie_communale(ada, {})[1]["contrat-1"]["brut"] > 0
    assert "paie est établie" in agir(g, ada, "personnel", "paie", variables=[{"contrat": "Exemple Dan (contrat-1)", "taux": 1.5}])  # fmt: skip
    g = relire(g)
    x = g.guichet(dan, "personnel", "contrat-1")
    assert x.c.personnel.dossiers["contrat-1"].bulletins and not any("Dan" in str(e) for e in x.c.comptes.entrees)
    with pytest.raises(Irregularite):
        agir(g, dan, "personnel", "changement", "contrat-1", mois=date(2026, 10, 1), indice=900)
    assert g.controler() == []


def test_civil_registers(mairie):
    g, _h, (ada, _, chloe, dan) = mairie
    naissance = {"nom": "Exemple", "prenoms": "Ariel", "sexe": "féminin", "naissance": date(2026, 9, 5), "heure": "08:30", "lieu": "Ville-Modèle", "parents": "Max et Zoé"}  # fmt: skip
    assert "N-2026-0001" in agir(g, chloe, "etat-civil", "naissance", **naissance)
    with pytest.raises(Irregularite, match="jugement"):
        agir(g, chloe, "etat-civil", "naissance", **naissance | {"naissance": date(2026, 8, 1)})
    copie = {"forme": "Copie intégrale"}
    with pytest.raises(Irregularite, match="réservée aux proches"):
        g.delivrer_copie(ada, "N-2026-0001", copie)
    assert "Max et Zoé" in g.delivrer_copie(ada, "N-2026-0001", copie | {"qualite": "Un parent ou grand-parent"})
    assert "Max et Zoé" not in g.delivrer_copie(ada, "N-2026-0001", {"forme": "Extrait, sans les parents"})
    agir(g, chloe, "etat-civil", "mention", "N-2026-0001", texte="Mariage le 3 mai", reference="Acte M-1")
    with pytest.raises(Irregularite):
        g.guichet(dan, "etat-civil", "N-2026-0001")
    assert g.guichet(ada, "etat-civil").c.etat_civil.delivrances == {"N-2026-0001": 2}
    assert "Ariel" not in str([e["contenu"] for e in g.m.evenements()])


def test_families_are_billed_by_a_code_then_forgotten(mairie):
    g, h, (ada, bob, chloe, dan) = mairie
    exercice(g, bob, dan)
    agir(g, ada, "services", "famille", nom="Famille Exemple", compte="Chloé", quotient=640)
    agir(g, ada, "services", "inscription", service="Cantine", famille="Famille Exemple (famille-1)", personne="Léa Exemple")
    for jour in (7, 8, 10, 11, 14, 15):
        le(h, 2026, 9, jour)
        assert "1 présents" in agir(g, ada, "services", "presences", "cantine", present_1=True)
    with pytest.raises(Irregularite):
        agir(g, ada, "services", "presences", "cantine", present_1=True)  # once a day
    assert "Une famille" in agir(g, ada, "services", "facturation", jusqu_au=date(2026, 9, 15))
    x = g.guichet(dan, "comptes")
    assert [(f.tiers, f.montant) for f in x.c.comptes.factures.values()] == [("famille-1", 1560)]
    assert "Léa Exemple" in g.mes_donnees(chloe) and "Léa Exemple" not in g.mes_donnees(ada)
    agir(g, ada, "services", "depart", inscrit="Léa Exemple, Cantine")
    with pytest.raises(Irregularite):
        agir(g, ada, "services", "effacement", "famille-1", certain=True)
    le(h, 2027, 9, 20)
    agir(g, ada, "services", "effacement", "famille-1", certain=True)
    g = relire(g)
    assert g.controler() == [] and not g.guichet(ada, "services").carnet.familles
    assert not any(
        "Léa" in str(tuple(x)) or "Famille Exemple" in str(tuple(x)) for x in g.m.base.execute("SELECT * FROM journaux")
    )


def test_letters(mairie):
    g, h, (ada, _bob, *_) = mairie
    agir(g, ada, "courrier", "arrivee", correspondant="Un voisin", objet="Un trou", service="Voirie", reponse=True)
    assert any("Mairie" in t.texte and t.avant for t in g.attentes(ada))
    agir(g, ada, "courrier", "transfert", "A-2026-0001", service="Urbanisme")
    agir(g, ada, "courrier", "reponse", "A-2026-0001", reference="Réponse du 7")
    with pytest.raises(Irregularite):
        agir(g, ada, "courrier", "effacement", "A-2026-0001", certain=True)
    le(h, 2028, 10, 1)
    agir(g, ada, "courrier", "effacement", "A-2026-0001", certain=True)
    assert not g.guichet(ada, "courrier").c.courrier.lettres


def test_altering_or_cutting_any_part_shows(mairie):
    g, _, (ada, bob, _, dan) = mairie
    exercice(g, bob, dan)
    g.m.base.execute("CREATE TABLE copie AS SELECT * FROM journaux")
    for nom in ("commune.conseil", "commune.comptes"):
        g.m.base.execute(
            "DELETE FROM journaux WHERE nom = ? AND rang = (SELECT max(rang) FROM journaux WHERE nom = ?)", (nom, nom)
        )
        neuf = relire(g)
        assert len(neuf.controler()) == 1
        with pytest.raises(Irregularite, match="hors de l'app"):
            neuf.guichet(ada, "conseil")
        g.m.base.execute("DELETE FROM journaux")
        g.m.base.execute("INSERT INTO journaux SELECT * FROM copie")
    assert relire(g).controler() == []


def test_what_is_refused_leaves_nothing(mairie):
    g, _, (ada, bob, *_) = mairie
    avant = len(g.m.evenements())
    for qui, ou, acte, v in (
        (ada, "conseil", "point-budget", {"objet": "Budget", "annee": 2026.5}),
        (ada, "conseil", "point-tarifs", {"objet": "Prix", "service": "Cantine", "depuis": date(2026, 10, 1), "tranches": [{"seuil": 5, "prix": 1}]}),
        (ada, "conseil", "point-election-adjoints", {"objet": "Adjoints", "nombre": 9}),
        (bob, "comptes", "exercice", {"debut": date(2026, 12, 31), "fin": date(2026, 1, 1)}),
        (ada, "conseil", "installation", {"elus": [{"nom": f"E{i}", "naissance": date(1980, 1, 1)} for i in range(12)]}),
    ):  # fmt: skip
        with pytest.raises(Irregularite):
            g.agir_commune(qui, ou, "", acte, v)
    assert len(g.m.evenements()) == avant


def test_the_town_hall_from_the_pages(essai):  # noqa: F811
    g, (alix, _noa, sacha, lou) = essai
    page = lou.lire("/commune")
    assert "Aucun agent de mairie" in page and "Maire : <b>Noa Exemple" in page and "État civil" not in page
    assert "/commune/etat-civil" in alix.lire("/commune") and "Répondre au courrier" in alix.lire("/commune")
    for ou in ("conseil", "actes", "comptes", "biens", "personnel", "etat-civil", "services", "courrier"):
        assert alix.lire(f"/commune/{ou}").count("<h1>") == 1
    for ou in ("etat-civil", "services", "courrier", "personnel"):
        assert lou.demander("GET", f"/commune/{ou}")[0].status == 409
    x = g.guichet(next(iter(g.m.noms())), "conseil")
    for code, r in x.c.etat.reunions.items():
        page = lou.lire(f"/commune/conseil/{code}")
        assert "elu-" not in page and ("Procès-verbal" in page) == bool(r.pv)
    assert "DEL-" in lou.lire("/commune/actes") and "ARR-" not in lou.lire("/commune/actes")
    arrete = next(n for n in x.c.actes.actes() if n.startswith("ARR"))
    assert lou.demander("GET", f"/commune/actes/{arrete}")[0].status == 409
    alix.lire(f"/commune/actes/{arrete}/formalite")
    alix.faire(f"/commune/actes/{arrete}/formalite", **{"c.formalite": "publication"})
    assert "deux jours" in lou.lire(f"/commune/actes/{arrete}")
    annee = max(x.c.comptes.exercices)
    assert "Lire le livre" in lou.lire(f"/commune/comptes/{annee}") and lou.lire(f"/commune/comptes/{annee}/livre")
    assert sacha.demander("GET", f"/commune/comptes/{annee}/livre")[0].status == 403
    assert lou.demander("GET", f"/commune/comptes/{annee}/comptes.md")[0].status == 200


def test_forms_of_the_town_hall_from_the_pages(essai):  # noqa: F811
    g, (alix, _, _, lou) = essai
    acte = next(iter(g._charger_commune()[0].etat_civil.actes))
    assert "Aucun officier d'état civil" in alix.lire(f"/commune/etat-civil/{acte}")
    alix.lire(f"/commune/etat-civil/{acte}/copie")
    r, page = alix.envoyer(f"/commune/etat-civil/{acte}/copie", **{"c.forme": "Extrait, sans les parents"})
    assert r.status == 200 and "Ariel" in page and "Camille et Max" not in page and page.count("<h1>") == 1
    r, page = alix.envoyer(f"/commune/etat-civil/{acte}/copie", **{"c.forme": "Copie intégrale"})
    assert r.status == 409 and "réservée aux proches" in page
    alix.lire("/commune/conseil/point-deliberation")
    alix.faire("/commune/conseil/point-deliberation", **{"c.objet": "<i>Un arbre</i>", "c.texte": "Un arbre est planté.", "n.retraits": "1"})  # fmt: skip
    assert "&lt;i&gt;Un arbre" in alix.lire("/commune/conseil") and "Un arbre" not in lou.lire("/commune/conseil")
    assert "Famille Exemple" in alix.lire("/commune/services/famille-1")
    for chemin in ("/commune/rien", "/commune/conseil/rien", "/commune/courrier/A-2026-0001", "/commune/comptes/budget"):
        assert alix.demander("GET", chemin)[0].status == 404
