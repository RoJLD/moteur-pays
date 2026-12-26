from datetime import timedelta

import pytest

from modules.comptabilite.livre import GESTES
from modules.droits.mandats import DROITS, PERSONNELS
from modules.reglement import Irregularite
from tests.test_app_groupe import REGLES, Horloge, monde, relire  # noqa: F401
from tests.test_app_serveur import essai  # noqa: F401

BANQUE = "512 Banque"


@pytest.fixture
def livre(monde):  # noqa: F811
    g, h, gens = monde
    an = g.m.aujourdhui().replace(month=1, day=1)
    g.ecrire_comptes(gens[0], "exercice", {"debut": an, "fin": an.replace(month=12, day=31)})
    return g, h, gens


def facture(g, **plus):
    jour = g.m.aujourdhui()
    v = {
        "jour": jour,
        "compte": "61 Services extérieurs",
        "montant": 462.4,
        "tiers": "Assureur",
        "libelle": "Assurance",
        "piece": "A-88",
    }
    return v | plus


def test_every_right_of_the_books_exists():
    assert set(GESTES) <= set(DROITS) and set(GESTES) <= PERSONNELS


def test_a_bill_is_entered_paid_and_read_again(livre):
    g, _, (ada, bob, *_) = livre
    with pytest.raises(Irregularite):
        g.ecrire_comptes(bob, "facture", facture(g))
    g.ecrire_comptes(ada, "facture", facture(g))
    (numero,) = g.comptes(ada).factures
    dues = next(x for x in g.formes(ada)["reglement"].champs(g.comptes(ada)) if x.code == "numero").choix
    paye = {"numero": dues[0], "jour": g.m.aujourdhui(), "par": BANQUE, "piece": "Relevé", "montant": 62.4}
    g.ecrire_comptes(ada, "reglement", paye)
    c = relire(g).comptes(bob)
    assert c.factures[numero].reste == 40000 and c.solde("512") == -6240 and relire(g).controler() == []
    assert not g.tient_les_comptes(bob) and g.formes(bob) == {}


def test_what_is_refused_leaves_nothing(livre):
    g, _, (ada, *_) = livre
    avant = g.comptes(ada).tete
    for v in ({"montant": 0.001}, {"montant": 0}, {"jour": g.m.aujourdhui() + timedelta(days=3)}, {"compte": "99 Rien"}):
        with pytest.raises(Irregularite):
            g.ecrire_comptes(ada, "facture", facture(g, **v))
    assert g.comptes(ada).tete == avant and relire(g).controler() == []


def test_altering_or_cutting_the_books_shows(livre):
    g, _, (ada, *_) = livre
    g.ecrire_comptes(ada, "facture", facture(g))
    g.m.base.execute("DELETE FROM comptes_journal WHERE rang = 2")
    g.m.base.commit()
    assert "la fin du livre manque" in relire(g).controler()[0]
    g.m.base.execute("UPDATE comptes_journal SET ecriture = replace(ecriture, 'ouverture', 'cloture')")
    g.m.base.commit()
    with pytest.raises(Irregularite, match="modifiés hors de l'app"):
        relire(g).comptes(ada)


def test_a_late_bill_waits_for_whoever_pays(livre):
    g, h, (ada, bob, *_) = livre
    g.ecrire_comptes(ada, "facture", facture(g))
    h.instant += timedelta(days=60)
    assert any("Payer : Assurance" in t.texte for t in g.attentes(ada))
    assert not any("Assurance" in t.texte for t in g.attentes(bob))


def test_a_year_from_the_budget_to_the_result(livre):
    g, h, (ada, *_) = livre
    jour, nom = g.m.aujourdhui(), next(iter(g.comptes(ada).exercices.values())).nom
    un = lambda compte, montant: [{"compte": compte, "montant": montant}]
    g.ecrire_comptes(
        ada, "soldes", {"jour": jour, "avoirs": un(BANQUE, 100), "dettes": un("106 Réserves", 100), "piece": "Avant"}
    )
    budget = {
        "exercice": nom,
        "jour": jour,
        "acte": "R1",
        "recettes": un("756 Cotisations", 500),
        "depenses": un("60 Achats", 400),
    }
    g.ecrire_comptes(ada, "budget", budget)
    g.ecrire_comptes(ada, "modification", {"exercice": nom, "jour": jour, "acte": "R2", "depenses": un("60 Achats", -50)})
    recu = {"jour": jour, "compte": "756 Cotisations", "montant": 480, "libelle": "Cotisations", "piece": "R", "par": BANQUE}
    g.ecrire_comptes(ada, "recette", recu)
    g.ecrire_comptes(ada, "ecriture", {"jour": jour, "libelle": "Bénévoles", "piece": "Cahier", "lignes": [
        {"compte": "864 Personnel bénévole", "debit": 12}, {"compte": "875 Bénévolat", "credit": 12}]})  # fmt: skip
    assert "cloture" not in g.formes(ada)  # the next year is not open
    h.instant += timedelta(days=365)
    an = jour.replace(year=jour.year + 1, month=1, day=1)
    g.ecrire_comptes(ada, "exercice", {"debut": an, "fin": an.replace(month=12, day=31)})
    g.ecrire_comptes(ada, "cloture", {"exercice": nom, "acte": "R3"})
    fin = {"exercice": nom, "jour": g.m.aujourdhui(), "acte": "R4", "parts": un("110 Report à nouveau excédentaire", 480)}
    g.ecrire_comptes(ada, "affectation", fin)
    c = relire(g).comptes(ada)
    assert c.solde("110") == -48000 and c.solde("120") == 0 and "affectation" not in g.formes(ada)


def test_whoever_orders_does_not_pay_where_the_rules_say_so(tmp_path):
    from app.groupe import Groupe
    from app.magasin import Magasin

    g = Groupe(Magasin(tmp_path / "c.db", Horloge()))
    ada = g.m.creer_compte("Ada")
    g.fonder("La commune", REGLES | {"comptabilite": "fr-commune-m57"}, ada)
    jour = g.m.aujourdhui()
    g.ecrire_comptes(ada, "exercice", {"debut": jour.replace(day=1), "fin": jour.replace(month=12, day=31)})
    formes = g.formes(ada)
    assert "depense" not in formes and "facture" in formes  # nothing is paid without an order
    creance = {"jour": jour, "compte": formes["somme-attendue"].champs(g.comptes(ada))[1].choix[0], "montant": 10}
    g.ecrire_comptes(ada, "somme-attendue", creance | {"tiers": "État", "libelle": "Dotation", "piece": "1"})
    c = g.comptes(ada)
    v = {"jour": jour, "par": "515 " + c.regles.comptes["515"], "piece": "1"}
    v["numero"] = g.formes(ada)["reglement"].champs(c)[0].choix[0]
    with pytest.raises(Irregularite, match="ne la règle pas"):
        g.ecrire_comptes(ada, "reglement", v)


def test_the_books_from_the_pages(essai):  # noqa: F811
    g, (alix, noa, *_) = essai
    page = noa.lire("/comptes")
    assert "Cotisations" in page and "Assureur" not in page and "/comptes/facture" not in page
    annee = g.m.aujourdhui().year
    assert noa.demander("GET", f"/comptes/{annee}/livre")[0].status == 403
    assert noa.demander("GET", "/comptes/facture")[0].status == 409
    assert "# Comptes" in noa.lire(f"/comptes/{annee}/comptes.md")
    page = alix.lire("/comptes")
    assert "Assureur" in page and "Régler" in page
    numero = next(n for n, f in g.comptes(next(iter(g.m.noms()))).factures.items() if f.tiers == "Assureur")
    page = alix.lire(f"/comptes/reglement?sur={numero}")
    assert f'value="{numero} ' in page and page.count(" selected") >= 1
    jour = str(g.m.aujourdhui())
    champs = {
        "c.jour": jour,
        "c.compte": "60 Achats",
        "c.montant": "1 234,567",
        "c.libelle": "<Four>",
        "c.piece": "D1",
        "c.par": BANQUE,
    }
    r, page = alix.envoyer("/comptes/depense", **champs)
    assert r.status == 409 and "trop de décimales" in page and 'value="&lt;Four&gt;"' in page
    alix.faire("/comptes/depense", **champs | {"c.montant": "1 234,56"})
    livre = alix.lire(f"/comptes/{annee}/livre")
    assert "1 234,56 €" in livre and "&lt;Four&gt;" in livre and 'href="/documents/D1"' in livre
    r, page = alix.envoyer("/comptes/ecriture", ajouter="lignes", **{"n.lignes": "1", "c.libelle": "Essai"})
    assert r.status == 200 and 'name="n.lignes" value="2"' in page and 'value="Essai"' in page
    for code in g.formes(next(iter(g.m.noms()))):
        alix.lire(f"/comptes/{code}")
    assert alix.demander("GET", "/comptes/rien")[0].status == 404
    assert alix.demander("GET", "/comptes/1900")[0].status == 409
