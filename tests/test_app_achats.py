import re
from datetime import timedelta

import pytest

from app.groupe import Groupe
from app.magasin import Magasin
from modules.reglement import Irregularite
from tests.test_app_groupe import REGLES, Horloge, relire
from tests.test_app_serveur import essai  # noqa: F401

BANQUE = "512 Banque"
CHARGE = "60 Achats"


def propre(texte):
    return re.sub(r"[\u202f\xa0]", " ", texte)


def fonde(tmp_path, achats):
    h = Horloge()
    g = Groupe(Magasin(tmp_path / "groupe.db", h))
    ada = g.m.creer_compte("Ada")
    g.fonder("Les voisins", REGLES | {"achats": achats, "subventions": "exemple-groupe"}, ada)
    bob = g.accueillir(g.inviter(ada, ["membre"]), "Bob")
    an = g.m.aujourdhui().replace(month=1, day=1)
    g.ecrire_comptes(ada, "exercice", {"debut": an, "fin": an.replace(month=12, day=31)})
    return g, h, ada, bob


@pytest.fixture
def groupe(tmp_path):
    return fonde(tmp_path, "exemple-association")


def besoin(**plus):
    criteres = [{"critere": "Prix", "poids": 60}, {"critere": "solidité", "poids": 40}]
    return {"objet": "Un four", "categorie": "Achat", "estimation": 1500, "criteres": criteres} | plus


def preparer(g, qui, offres=(("Durand", 1400), ("Levain", 1200), ("Chaud", 1600)), **plus):
    n, _ = g.agir_achat(qui, None, "nouveau", besoin(**plus))
    for entreprise, montant in offres:
        g.agir_achat(qui, n, "offre", {"entreprise": entreprise, "montant": montant})
    return n


def noter(g, qui, n, **notes):
    lignes = [{"entreprise": k, "critere": "solidité", "note": v} for k, v in notes.items()]
    g.agir_achat(qui, n, "notes", {"notes": lignes})


def test_from_the_need_to_the_last_payment(groupe):
    g, h, ada, bob = groupe
    n = preparer(g, ada)
    with pytest.raises(Irregularite):
        g.agir_achat(ada, n, "choix", {"entreprise": "Levain"})  # no marks yet
    noter(g, ada, n, Durand=90, Levain=80, Chaud=50)
    g.agir_achat(ada, n, "choix", {"entreprise": "Levain"})
    _, mot = g.agir_achat(ada, n, "information", {"certain": True})
    assert "Écrivez" in mot
    g.agir_achat(ada, n, "signature", {"compte": CHARGE, "tva": 20})
    assert any("a signé l'achat A1" in a.texte for a in g.avis_de(bob)[0])
    with pytest.raises(Irregularite):
        g.agir_achat(ada, n, "facture", {"jour": g.m.aujourdhui(), "montant": 100, "piece": "F1"})  # nothing delivered
    g.agir_achat(ada, n, "livraison", {"montant": 1200, "objet": "Le four"})
    signe = g.m.aujourdhui()
    h.instant += timedelta(days=3)
    for faux in (signe - timedelta(days=1), g.m.aujourdhui() + timedelta(days=1)):
        with pytest.raises(Irregularite):
            g.agir_achat(ada, n, "facture", {"jour": faux, "montant": 1200, "piece": "F1"})
    g.agir_achat(ada, n, "facture", {"jour": signe, "montant": 1200, "piece": "F1"})  # received earlier, entered today
    assert g.achat(ada, n).m._dernier("facture")["echeance"] == signe + timedelta(days=30)
    x = g.achat(ada, n)
    (due,) = x.impayees()
    assert "1 440" in propre(due)  # with VAT
    g.agir_achat(ada, n, "paiement", {"jour": g.m.aujourdhui(), "numero": due, "par": BANQUE})
    g.agir_achat(ada, n, "fin", {"certain": True})
    g2 = relire(g)
    x = g2.achat(bob, n)
    assert x.m.titulaire == "Levain" and x.m._dernier("fin") and not x.impayees() and g2.controler() == []
    assert set(g2.gestes_achat(ada, x)) == set() and g2._charger_comptes().verifier() == g._charger_comptes().verifier()


def test_what_is_refused_leaves_nothing(groupe):
    g, _, ada, bob = groupe
    n = preparer(g, ada)
    avant = len(g.m.etapes_achat(n)), g.etat.rang
    for acte, valeurs in (
        ("offre", {"entreprise": "Durand", "montant": 0}),
        ("notes", {"notes": [{"entreprise": "Durand", "critere": "solidité", "note": 101}]}),
        ("notes", {"notes": [{"entreprise": "Durand", "critere": "solidité", "note": 50.5}]}),
        ("signature", {"compte": CHARGE, "tva": 20}),
        ("abandon", {"motif": ""}),
        ("paiement", {"jour": g.m.aujourdhui(), "numero": "x", "par": BANQUE}),
    ):
        with pytest.raises(Irregularite):
            g.agir_achat(ada, n, acte, valeurs)
    with pytest.raises(Irregularite):
        g.agir_achat(bob, n, "abandon", {"motif": "Je préfère"})  # only a member
    with pytest.raises(Irregularite):
        g.agir_achat(ada, None, "nouveau", besoin(criteres=[{"critere": "prix", "poids": 90}]))
    with pytest.raises(Irregularite):
        g.agir_achat(ada, "A9", "abandon", {"motif": "x"})
    assert (len(g.m.etapes_achat(n)), g.etat.rang) == avant


def test_whoever_has_a_link_steps_back(groupe):
    g, _, ada, _ = groupe
    n = preparer(g, ada)
    g.agir_achat(ada, n, "retrait", {"motif": "Levain est à ma sœur"})
    g = relire(g)
    with pytest.raises(Irregularite):
        noter(g, ada, n, Levain=100)
    with pytest.raises(Irregularite, match="déjà"):
        g.agir_achat(ada, n, "retrait", {"motif": "Encore"})


def test_offers_stay_closed_until_the_last_day(tmp_path):
    g, h, ada, _ = fonde(tmp_path, "fr-commande-publique")
    regles = g.etat.regles_achats
    categorie = next(iter(regles.categories.values()))
    acheteur = {"acheteur": next(iter(regles.acheteurs.values()))} if regles.acheteurs else {}
    n, _ = g.agir_achat(ada, None, "nouveau", besoin(categorie=categorie, estimation=30_000_000, **acheteur))
    x = g.achat(ada, n)
    assert x.m.procedure.publicite and "offre" not in g.gestes_achat(ada, x)
    depart = g.gestes_achat(ada, x)["avis"].depart(x)
    supports = [{"support": y} for y in x.m.procedure.publicite]
    g.agir_achat(ada, n, "avis", {"supports": supports, "limite": depart["limite"]})
    for entreprise, montant in (("Durand", 28_000_000), ("Levain", 25_000_000)):
        g.agir_achat(ada, n, "offre", {"entreprise": entreprise, "montant": montant})
    x = g.achat(ada, n)
    assert x.fermees and not {"notes", "choix", "ecart"} & set(g.gestes_achat(ada, x))
    with pytest.raises(Irregularite):
        noter(g, ada, n, Levain=80)
    h.instant += depart["limite"] - g.m.aujourdhui() + timedelta(days=1)
    noter(g, ada, n, Durand=80, Levain=80)
    g.agir_achat(ada, n, "choix", {"entreprise": "Levain"})
    g.agir_achat(ada, n, "information", {"certain": True})
    x = g.achat(ada, n)
    with pytest.raises(Irregularite):
        g.agir_achat(ada, n, "signature", {"compte": CHARGE, "tva": 20})  # too early
    assert x.m.signable_apres() > x.jour and not any("Faire avancer" in t.texte for t in g.attentes(ada))
    h.instant += x.m.signable_apres() - x.jour + timedelta(days=1)
    assert any("Faire avancer" in t.texte for t in g.attentes(ada))


def test_altering_or_cutting_a_purchase_shows(groupe):
    g, _, ada, _ = groupe
    n = preparer(g, ada)
    assert g.controler() == []
    g.m.base.execute("UPDATE achats_etapes SET contenu = replace(contenu, 'Levain', 'Leveau')")
    assert g.controler() == [f"L'achat {n} a été modifié hors de l'app"]
    g.m.base.execute("DELETE FROM achats_etapes")
    assert g.controler() == [f"L'achat {n} a été modifié hors de l'app"]


def test_a_group_may_have_no_such_rules(tmp_path):
    g = Groupe(Magasin(tmp_path / "g.db", Horloge()))
    ada = g.m.creer_compte("Ada")
    g.fonder("Les voisins", REGLES | {"achats": "", "subventions": ""}, ada)
    assert not g.achats_prevus() and g.attentes(ada) is not None
    with pytest.raises(Irregularite, match="ne prévoient pas"):
        g.preparer_achat(ada)


def test_purchases_from_the_pages(essai):  # noqa: F811
    g, (alix, noa, *_) = essai
    page = noa.lire("/achats")
    assert "Un four à pain plus grand" in page and "Préparer un achat" not in page
    page = noa.lire("/achats/A1")
    assert "Trois devis" in page and "Offres reçues : 3" in page
    assert "Fours Durand" not in page and "/achats/A1/notes" not in page  # offers are for those who keep the books
    assert noa.demander("GET", "/achats/A1/notes")[0].status == 409
    assert "Fours Durand" in alix.lire("/achats/A1")
    for chemin in ("/achats/A9", "/achats/A1/paiement"):
        assert alix.demander("GET", chemin)[0].status == 409
    assert alix.demander("GET", "/achats/A1/rien")[0].status == 404
    page = alix.lire("/achats/A1/notes")
    assert page.count("consommation") >= 3
    champs = {"n.notes": "3"}
    for i, (entreprise, note) in enumerate((("Fours Durand", "90"), ("Maison Levain", "70"), ("Chaud Devant", "120"))):
        champs |= {f"c.notes.{i}.entreprise": entreprise, f"c.notes.{i}.critere": "consommation", f"c.notes.{i}.note": note}
    r, page = alix.envoyer("/achats/A1/notes", **champs)
    assert r.status == 409 and 'value="90"' in page  # refused, and given back
    alix.faire("/achats/A1/notes", **champs | {"c.notes.2.note": "20"})
    alix.lire("/achats/A1/choix")
    alix.faire("/achats/A1/choix", **{"c.entreprise": "Fours Durand"})
    alix.faire("/achats/A1/information", **{"c.certain": "oui"})
    assert "À écrire à chacune" in alix.lire("/achats/A1")
    alix.lire("/achats/A1/signature")
    alix.faire("/achats/A1/signature", **{"c.compte": CHARGE, "c.tva": "0"})
    page = noa.lire("/achats/A1")
    assert "Fours Durand" in page and "Maison Levain" not in page and "1 450" in propre(page)
    alix.lire("/achats/nouveau")
    champs = {"c.objet": "<b>Bois</b>", "c.categorie": "Achat", "c.estimation": "90", "n.criteres": "1"}
    ou = alix.faire("/achats/nouveau", **champs | {"c.criteres.0.critere": "prix", "c.criteres.0.poids": "100"})
    assert ou == "/achats/A2" and "&lt;b&gt;Bois" in alix.lire(ou)
    r, page = noa.envoyer("/achats/nouveau", **champs)
    assert r.status == 409 and len(g.etat.scelles_achats) == 2
