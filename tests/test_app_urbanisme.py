from datetime import date

import pytest

from app.abonnements import services_proposes
from app.urbanisme import LIEUX
from modules.reglement import Irregularite
from tests.test_app_commune import agir, le, mairie  # noqa: F401
from tests.test_app_groupe import relire
from tests.test_app_serveur import essai  # noqa: F401

LARGE = {"x": 21, "y": 6, "largeur": 13, "profondeur": 15}
MAISON = {
    "nom": "Maison", "parcelles": [{"parcelle": "A2"}], "usage": "Habitation", "surface_creee": 110, "maison": True,
    "batiments": [{"x": 23, "y": 6, "largeur": 9, "profondeur": 13}],
    "m_hauteur": 6, "m_pleine_terre": 40, "m_places": 2, "m_logements": 1,
}  # fmt: skip
TOUTES = {f"p_{k}": True for k in ("situation", "masse", "coupe", "notice", "facades", "insertion")}


@pytest.fixture
def bourg(mairie):  # noqa: F811
    g, h, gens = mairie
    agir(g, gens[0], "conseil", "ouvrir-urbanisme", lieu=next(iter(LIEUX)))
    for nom in services_proposes().values():
        agir(g, gens[0], "conseil", "ouvrir-abonnement", service=nom)
    return g, h, gens


def test_a_house_is_permitted_then_taxed(bourg):
    g, h, (ada, bob, chloe, dan) = bourg
    assert "projet-1" in agir(g, dan, "urbanisme", "projet", **MAISON)
    d = g.guichet(dan, "urbanisme", "projet-1").terrains.demandes["projet-1"]
    assert d.avis.conforme and d.formalite.niveau == 2 and d.dossier.demarche.delai.mois == 2
    assert any("Remettre les pièces" in t.texte for t in g.attentes(dan))
    assert any("Répondre à la demande" in t.texte and t.avant == date(2026, 11, 7) for t in g.attentes(bob))
    for qui, acte, v in ((chloe, "decision", {"sens": "Accorder"}), (ada, "decision", {"sens": "Accorder"}), (ada, "retrait", {"certain": True})):  # fmt: skip
        with pytest.raises(Irregularite):
            agir(g, qui, "urbanisme", acte, "projet-1", **v)
    with pytest.raises(Irregularite, match="Introuvable"):  # neither the person nor the town hall
        g.guichet(chloe, "urbanisme", "projet-1")
    agir(g, dan, "urbanisme", "pieces", "projet-1", **TOUTES | {"p_coupe": False})
    le(h, 2026, 9, 20)
    assert "20/12/2026" in agir(g, ada, "urbanisme", "reclamation", "projet-1", p_coupe=True)
    assert any("du nouveau sur votre dossier" in a.texte for a in g.avis_de(dan)[0])
    with pytest.raises(Irregularite, match="manquantes"):
        agir(g, bob, "urbanisme", "decision", "projet-1", sens="Accorder")
    le(h, 2026, 9, 25)
    agir(g, dan, "urbanisme", "pieces", "projet-1", p_coupe=True)
    agir(g, bob, "urbanisme", "decision", "projet-1", sens="Accorder")
    taux = {"surface_taxable": 110, "surface_principale": 110, "logements_principaux": 1, "taux_commune": 5, "taux_departement": 2}  # fmt: skip
    agir(g, ada, "urbanisme", "taxe", "projet-1", **taux)
    g = relire(g)
    d = g.guichet(dan, "urbanisme", "projet-1").terrains.demandes["projet-1"]
    assert d.statut(date(2026, 9, 25)) == "accordé" and d.taxe.parts == {"communes": 2676, "departements": 1070, "regions": 0}
    assert "Maison" in g.mes_donnees(dan) and "Maison" not in g.mes_donnees(chloe) and g.controler() == []
    agir(g, ada, "urbanisme", "effacement", "projet-1", certain=True)
    g = relire(g)
    assert g.controler() == [] and not g.guichet(ada, "urbanisme").terrains.demandes
    assert agir(g, dan, "urbanisme", "projet", **MAISON).count("projet-2") == 1  # a number is never used twice


def test_a_project_against_the_plan(bourg):
    g, _, (_ada, bob, _, dan) = bourg
    agir(g, dan, "urbanisme", "projet", **MAISON | {"batiments": [LARGE]})
    agir(g, dan, "urbanisme", "pieces", "projet-1", **TOUTES)
    d = g.guichet(bob, "urbanisme", "projet-1").terrains.demandes["projet-1"]
    assert d.avis.conforme is False and d.dossier.demarche.etapes == ("Accord : architecte des monuments",)
    with pytest.raises(Irregularite, match="enfreint le plan"):
        agir(g, bob, "urbanisme", "decision", "projet-1", sens="Accorder")
    agir(g, bob, "urbanisme", "etape", "projet-1", avis="Défavorable")
    with pytest.raises(Irregularite, match="un refus dit pourquoi"):
        agir(g, bob, "urbanisme", "decision", "projet-1", sens="Refuser")
    agir(g, bob, "urbanisme", "decision", "projet-1", sens="Refuser", motif="Trop près du voisin")
    agir(g, dan, "urbanisme", "recours", "projet-1", recours="Recours gracieux, devant le maire", motif="Je recule le mur")
    agir(g, bob, "urbanisme", "reponse", "projet-1", recours="Recours gracieux, devant le maire", succes=True, motif="Accepté")
    assert g.guichet(dan, "urbanisme", "projet-1").terrains.demandes["projet-1"].statut(date(2026, 9, 7)) == "refus annulé"


def test_silence_is_an_answer_and_nobody_answers_oneself(bourg):
    g, h, (_, bob, *_) = bourg
    agir(g, bob, "urbanisme", "projet", **MAISON)
    with pytest.raises(Irregularite):
        agir(g, bob, "urbanisme", "decision", "projet-1", sens="Accorder")
    agir(g, bob, "urbanisme", "pieces", "projet-1", **TOUTES)
    le(h, 2026, 11, 8)
    d = g.guichet(bob, "urbanisme", "projet-1").terrains.demandes["projet-1"]
    assert d.dossier.etat(date(2026, 11, 8)).implicite and d.statut(date(2026, 11, 8)) == "accordé"


def test_plots_are_divided_sold_and_joined(bourg):
    g, h, (ada, bob, _, dan) = bourg
    filles = [{"code": "A4", "coins": "20 0 ; 35 0 ; 35 30 ; 20 30"}, {"code": "A5", "coins": "35 0;50 0;50 30;35 30"}]
    with pytest.raises(Irregularite):
        agir(g, dan, "urbanisme", "division", "A2", filles=filles, acte="Plan 1")
    with pytest.raises(Irregularite, match="tour"):
        agir(g, ada, "urbanisme", "division", "A2", filles=[filles[0], {"code": "A5", "coins": "35 0;50 30;50 0;35 30"}], acte="Plan 1")  # fmt: skip
    with pytest.raises(Irregularite, match="sans parcelle"):
        agir(g, ada, "urbanisme", "division", "A2", filles=[filles[0], {"code": "A5", "coins": "35 0;49 0;49 30;35 30"}], acte="Plan 1")  # fmt: skip
    agir(g, ada, "urbanisme", "division", "A2", filles=filles, acte="Plan 1")
    le(h, 2026, 9, 8)
    with pytest.raises(Irregularite, match="font un tout"):
        agir(g, ada, "urbanisme", "vente", "A4", parts=[{"qui": "P-007", "part": "1/2"}], acte="Vente 1")
    for k in ("A4", "A5"):
        agir(g, ada, "urbanisme", "vente", k, parts=[{"qui": "P-007", "part": "1/2"}, {"qui": "P-008", "part": "1/2"}], acte="Vente 1")  # fmt: skip
    agir(g, bob, "urbanisme", "reunion", parcelles=[{"parcelle": "A4"}, {"parcelle": "A5"}], code="A6", acte="Plan 2")
    c = relire(g).guichet(ada, "urbanisme").terrains.cadastre
    assert set(c.au(date(2026, 9, 8))) == {"A1", "A3", "A6", "B1"} and c.origine("A6") == ["A4", "A5", "A2"]


def test_water_from_the_meter_to_the_payment(bourg):
    g, h, (ada, bob, chloe, dan) = bourg
    ouvrir = {"nom": "Foyer Exemple", "compte": "Chloé", "depuis": date(2026, 1, 1), "index": 100, "principale": True}
    assert "abonne-1" in agir(g, ada, "abonnements", "abonnement-fr-angers-eau", **ouvrir)
    with pytest.raises(Irregularite, match="pas encore arrivée"):
        agir(g, ada, "abonnements", "releve", "abonne-1", le=date(2026, 10, 1), index=160)
    agir(g, ada, "abonnements", "releve", "abonne-1", le=date(2026, 9, 7), index=160)
    assert "fuite possible" in agir(g, ada, "abonnements", "facture", "abonne-1", certain=True, habituelle=20)
    du = g.guichet(chloe, "abonnements", "abonne-1").abonnes.abonnes["abonne-1"].a.solde(date(2026, 9, 7))
    assert any(t.avant == date(2026, 9, 21) and "Payer la facture 1" in t.texte for t in g.attentes(chloe))
    with pytest.raises(Irregularite, match="Introuvable"):
        g.guichet(bob, "abonnements", "abonne-9")
    with pytest.raises(Irregularite):  # who bills does not collect
        agir(g, ada, "abonnements", "paiement", "abonne-1", le=date(2026, 9, 7), montant=10)
    agir(g, ada, "abonnements", "fuite", "abonne-1", facture="Facture 1, du 07/09/2026")
    le(h, 2026, 9, 30)
    a = relire(g).guichet(ada, "abonnements").abonnes.abonnes["abonne-1"].a
    reste = a.solde(date(2026, 9, 30))
    assert 0 < reste < du and [n for n, _ in a.relances(1, date(2026, 9, 30))] == ["Première lettre"]
    agir(g, chloe, "abonnements", "aide", "abonne-1", certain=True)
    with pytest.raises(Irregularite, match="pas plus"):
        agir(g, dan, "abonnements", "paiement", "abonne-1", le=date(2026, 9, 30), montant=reste + 1)
    agir(g, dan, "abonnements", "paiement", "abonne-1", le=date(2026, 9, 30), montant=reste)
    assert "Foyer Exemple" in g.mes_donnees(chloe) and "Foyer Exemple" not in g.mes_donnees(dan)
    with pytest.raises(Irregularite):
        agir(g, ada, "abonnements", "effacement", "abonne-1", certain=True)
    agir(g, ada, "abonnements", "fermeture", "abonne-1", certain=True)
    agir(g, ada, "abonnements", "effacement", "abonne-1", certain=True)
    g = relire(g)
    assert g.controler() == [] and not g.guichet(ada, "abonnements").abonnes.abonnes
    assert not any("Foyer" in str(tuple(x)) for x in g.m.base.execute("SELECT * FROM journaux"))


def test_a_desk_opens_once_and_keeps_its_rules(bourg, monkeypatch):
    g, _, (ada, *_, dan) = bourg
    with pytest.raises(Irregularite):
        agir(g, ada, "conseil", "ouvrir-urbanisme", lieu=next(iter(LIEUX)))
    agir(g, dan, "urbanisme", "projet", **MAISON)
    monkeypatch.setattr("modules.urbanisme.autorisation.RACINE", None)  # nothing is read from the files any more
    monkeypatch.setattr("modules.services_publics.abonnement.RACINE", None)
    x = relire(g).guichet(ada, "abonnements")
    assert len(x.abonnes.services) == 2
    assert x.terrains.demandes["projet-1"].formalite.niveau == 2


def test_land_and_water_from_the_pages(essai):  # noqa: F811
    _, (alix, noa, sacha, lou) = essai
    page = lou.lire("/commune/urbanisme")
    assert "Aucun architecte" in page and "<svg" in page and "Maison" in page and "Maison" not in sacha.lire("/commune/urbanisme")
    assert sacha.demander("GET", "/commune/urbanisme/projet-1")[0].status == 409
    assert "Propriétaires" in alix.lire("/commune/urbanisme/A2") and "Propriétaires" not in lou.lire("/commune/urbanisme/A2")
    assert "Répondre à la demande" in noa.lire("/commune/urbanisme/projet-1")
    champs = {"c.nom": "Abri", "c.parcelles.0.parcelle": "A2", "n.parcelles": "1", "c.usage": "Habitation", "n.batiments": "1",
              "c.batiments.0.x": "46", "c.batiments.0.y": "26", "c.batiments.0.largeur": "2", "c.batiments.0.profondeur": "2,5", "c.surface_creee": "5"}  # fmt: skip
    sacha.lire("/commune/urbanisme/projet")
    r, page = sacha.envoyer("/commune/urbanisme/projet", simuler="oui", **champs)
    assert r.status == 200 and "ne respecte pas le plan" in page and "Aucune autorisation à demander" in page
    assert "Rien n'est déposé" in page
    assert sacha.envoyer("/commune/urbanisme/projet", **champs)[0].status == 409  # nothing to ask, so nothing to hand in
    lou.lire("/commune/urbanisme/estimation")
    page = lou.envoyer("/commune/urbanisme/estimation", **{"c.surface_taxable": "110", "c.taux_commune": "5", "c.taux_departement": "2"})[1]  # fmt: skip
    assert "La commune" in page or "Aucun barème connu" in page
    assert "abonne-1" in sacha.lire("/commune/abonnements") and "Relevés" in sacha.lire("/commune/abonnements/abonne-1")
    lou.lire("/commune/abonnements/estimation-fr-angers-eau")
    page = lou.envoyer("/commune/abonnements/estimation-fr-angers-eau", **{"c.debut": "2026-01-01", "c.fin": "2026-12-31", "c.quantite": "120", "c.raccorde": "oui"})[1]  # fmt: skip
    assert "Le tarif change le 01/04/2026" in page
    page = lou.lire("/commune/abonnements/comptes-reels?trouver=3&elasticite=-0,2")
    assert "Hausse du prix" in page and "TRANSPORTS-ALM" in page
    assert "pas de réponse" in lou.lire("/commune/abonnements/comptes-reels?trouver=3&elasticite=-1")
