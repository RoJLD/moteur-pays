import re
from datetime import UTC, date, datetime, timedelta

import pytest

from app.impots import GESTES_IMPOTS, nommer_periode, periodes, taxer
from modules.fiscalite.impots import IMPOTS, lire_impot
from modules.reglement import Irregularite
from tests.test_app_achats import propre
from tests.test_app_groupe import monde, relire  # noqa: F401
from tests.test_app_serveur import essai  # noqa: F401

JANVIER = "fr-tva.2027-01"
VENTES = {"ventes_20": 40000, "tva_payee": 3000}


@pytest.fixture
def perception(monde):  # noqa: F811
    """Ada collects, Bob owes. January 2027 can be declared until 24 February."""
    g, h, gens = monde
    g.ouvrir_impot(gens[0], "fr-tva")
    le(h, 2027, 2, 10)
    return g, h, gens


def le(h, *jour):
    h.instant = datetime(*jour, 12, tzinfo=UTC)


def rectifier(g, qui, **plus):
    v = {"ventes_20": 45000, "tva_payee": 3000, "texte": "Ventes oubliées", "manquement": "bonne foi", "garantie": False}
    return g.agir_impot(qui, "I1", JANVIER, "rectification", v | plus)


def reste(g, qui):
    v = g.compte_fiscal(qui, "moi")
    return v.compte.reste(v.jour)


def test_a_return_a_correction_and_a_claim(perception):
    g, h, (ada, bob, *_) = perception
    assert "5\u202f000,00 €" in g.agir_impot(bob, "moi", JANVIER, "declaration", VENTES)
    assert any("Payer" in t.texte and t.avant == date(2027, 2, 24) for t in g.attentes(bob))
    g.agir_impot(ada, "I1", JANVIER, "paiement", {"jour": g.m.aujourdhui(), "montant": 5000, "principal": False})
    assert reste(g, bob) == 0
    le(h, 2028, 3, 1)
    assert "Rien n'est dû" in rectifier(g, ada)
    assert reste(g, bob) == 0
    with pytest.raises(Irregularite):
        g.agir_impot(ada, "I1", "R-1", "recouvrement", {"certain": True})  # Bob can still answer
    assert any("Répondre à la rectification R-1" in t.texte for t in g.attentes(bob))
    g.agir_impot(bob, "moi", "R-1", "observations", {"texte": "2 000 € ont été remboursés"})
    assert any("Répondre aux observations" in t.texte for t in g.attentes(ada))
    with pytest.raises(Irregularite, match="nouvelle proposition"):
        g.agir_impot(ada, "I1", "R-1", "reponse", {"ventes_20": 50000, "tva_payee": 3000, "texte": "Plus"})
    g.agir_impot(ada, "I1", "R-1", "reponse", {"ventes_20": 43000, "tva_payee": 3000, "texte": "Prouvé"})
    le(h, 2028, 4, 5)
    g.agir_impot(ada, "I1", "R-1", "recouvrement", {"certain": True})
    assert reste(g, bob) > 600  # with interest
    g.agir_impot(bob, "moi", "C-2", "reclamation", {"montant": 600, "texte": "Déjà payé", "sursis": True})
    assert any("réclamation L-1" in t.texte for t in g.attentes(ada))
    g.agir_impot(ada, "I1", "L-1", "decision", {"montant": 600, "texte": "Exact"})
    g2 = relire(g)
    assert reste(g2, bob) == 0 and g2.controler() == [] and "Déjà payé" in g2.mes_donnees(bob)


def test_what_is_refused_leaves_nothing(perception):
    g, _, (ada, bob, chloe, _) = perception
    for qui, numero, objet, acte, v in (
        (bob, "moi", JANVIER, "declaration", {"ventes_20": "beaucoup"}),
        (bob, "moi", "fr-tva.2027-02", "declaration", VENTES),  # not over
        (bob, "moi", "fr-tva.2027", "declaration", VENTES),
        (bob, "moi", "fr-impot-revenu.2026", "declaration", {}),  # not collected here
        (bob, "I1", JANVIER, "declaration", VENTES),
        (bob, "moi", "C-1", "reclamation", {}),
        (ada, "moi", JANVIER, "paiement", {"montant": 5}),
    ):
        with pytest.raises(Irregularite):
            g.agir_impot(qui, numero, objet, acte, v)
    assert g.m.comptes_fiscaux() == {}
    g.agir_impot(bob, "moi", JANVIER, "declaration", VENTES)
    with pytest.raises(Irregularite, match="introuvable"):
        g.compte_fiscal(chloe, "I1")
    with pytest.raises(Irregularite, match="rôle"):
        rectifier(g, bob)
    with pytest.raises(Irregularite, match="réclamation"):
        g.agir_impot(bob, "moi", JANVIER, "declaration", {"ventes_20": 10})  # less is a claim
    with pytest.raises(Irregularite, match="pas encore arrivé"):
        demain = g.m.aujourdhui() + timedelta(days=1)
        g.agir_impot(ada, "I1", JANVIER, "paiement", {"jour": demain, "montant": 5, "principal": False})


def test_nobody_handles_their_own_account(perception):
    g, _, (ada, bob, *_) = perception
    g.agir_impot(ada, "moi", JANVIER, "declaration", VENTES)
    vue = g.compte_fiscal(ada, "I1")
    assert vue.droits == {"redevable"} and "I1" not in g.comptes_fiscaux(ada)
    for role in ("secretariat", "tresorerie"):
        g.donner_role(ada, bob, role)
    assert "I1" in g.comptes_fiscaux(bob)


def test_a_missing_return_is_asked_for_then_set(perception):
    g, h, (ada, bob, *_) = perception
    le(h, 2027, 3, 1)
    x = g.appel_fiscal(ada)
    nom = g.m.noms()[bob]
    assert nom in x.redevables and g.m.noms()[ada] not in x.redevables
    declaration = next(k for k, cle in x.declarations.items() if cle == ("fr-tva", "2027-01"))
    numero, _ = g.appeler_declaration(ada, {"redevable": nom, "declaration": declaration})
    assert numero == "I1" and any(t.texte.startswith("Déclarer") for t in g.attentes(bob))
    le(h, 2027, 4, 2)
    rectifier(g, ada)
    le(h, 2027, 5, 10)
    assert any("Demander l'impôt" in t.texte for t in g.attentes(ada))
    g.agir_impot(ada, "I1", "R-1", "recouvrement", {"certain": True})
    assert reste(g, bob) == 8400  # 40 % more, and no interest before January
    g.agir_impot(ada, "I1", "C-1", "remise", {"quoi": "Les majorations et les intérêts", "montant": 100, "texte": "Difficultés"})
    vue = g.compte_fiscal(ada, "I1")
    remise = GESTES_IMPOTS["C"]["remise"].champs(g.dossier_fiscal(vue, "C-1"))
    assert remise[0].choix == ("Les majorations et les intérêts",)  # VAT itself is never waived


def test_who_has_an_account_is_not_in_the_chain(perception):
    g, _, (ada, bob, *_) = perception
    g.agir_impot(bob, "moi", JANVIER, "declaration", VENTES)
    rectifier(g, ada)
    dernier = g.m.evenements()[-1]
    assert dernier["genre"] == "impot.ecrit" and set(dernier["contenu"]) == {"compte", "scelle"} and dernier["auteur"] == ada
    g.m.base.execute("UPDATE impots_etapes SET contenu = replace(contenu, '40000', '10000')")
    assert g.controler() == ["Le compte fiscal I1 a été modifié hors de l'app"]


def test_a_tax_no_longer_collected_keeps_its_accounts(perception):
    g, _, (ada, bob, chloe, _) = perception
    g.agir_impot(bob, "moi", JANVIER, "declaration", VENTES)
    g.fermer_impot(ada, "fr-tva")
    with pytest.raises(Irregularite):
        g.agir_impot(chloe, "moi", JANVIER, "declaration", VENTES)
    g.agir_impot(bob, "moi", JANVIER, "declaration", VENTES | {"ventes_20": 41000})
    with pytest.raises(Irregularite):
        g.ouvrir_impot(bob, "fr-tva")
    g.ouvrir_impot(ada, "fr-tva")
    assert relire(g).etat.impots["fr-tva"].ouvert


def test_every_period_offered_is_over():
    jour = date(2027, 1, 5)
    for f in IMPOTS.glob("*.toml"):
        impot = lire_impot(f)
        lues = periodes(impot, jour)
        assert all(impot.fin(p) < jour for p in lues) and impot.fin(lues[0]) == date(2026, 12, 31)
    assert nommer_periode("2026-T1") == "1er trimestre 2026" and nommer_periode("2026-08") == "août 2026"


def test_goods_that_enter(monde):  # noqa: F811
    g, *_ = monde
    r = g.douanes()["fr"]
    colis = {"position": "T-shirts en coton", "origine": "Chine", "valeur": 40, "quantite": 2}
    v = {"jour": date(2026, 12, 1), "genre": "vente à distance", "marchandises": [colis], "assujetti": False}
    x = taxer(r, v)
    assert x.droits == 3 and x.forfaits == {"Frais de traitement": 2} and x.a_payer == 14
    with pytest.raises(Irregularite, match="entier"):
        taxer(r, v | {"marchandises": [colis | {"quantite": 1.5}]})
    with pytest.raises(Irregularite):
        taxer(r, v | {"marchandises": []})


def test_taxes_from_the_pages(essai):  # noqa: F811
    g, (alix, noa, sacha, lou) = essai
    page = propre(sacha.lire("/impots/moi"))
    assert "Rectification R-1" in page and "9 800" in page and "Enregistrer un paiement" not in page
    assert "Comptes à suivre" in alix.lire("/impots") and "Comptes à suivre" not in noa.lire("/impots")
    assert noa.demander("GET", "/impots/I1")[0].status == 409 and "rien passé" in noa.lire("/impots/moi")
    assert alix.demander("GET", "/impots/I1/R-1/rien")[0].status == 404
    assert "compte fiscal I1 ouvert" not in sacha.lire("/moi")
    alix.lire("/impots/I1")
    assert "compte fiscal I1 ouvert" in sacha.lire("/moi")
    sacha.lire("/impots/moi/R-1/observations")
    assert sacha.envoyer("/impots/moi/R-1/observations", **{"c.texte": ""})[0].status == 409
    sacha.faire("/impots/moi/R-1/observations", **{"c.texte": "<b>Non</b>"})
    assert "&lt;b&gt;Non" in alix.lire("/impots/I1")
    lien = re.search(r"/impots/moi/fr-tva\.[0-9-]+/declaration", lou.lire("/impots"))[0]
    lou.lire(lien)
    r, page = lou.envoyer(lien, **{"c.ventes_20": "1 000", "simuler": "oui"})
    assert r.status == 200 and "200 €" in propre(page) and 'value="1000"' in page and "I2" not in g.etat.scelles_impots
    lou.faire(lien, **{"c.ventes_20": "1 000"})
    assert "I2" in g.etat.scelles_impots
    lou.lire("/impots/douane")
    champs = {"c.jour": "2026-12-01", "c.genre": "cadeau", "c.assujetti": "non", "n.marchandises": "1"}
    ligne = {"position": "Montres", "origine": "Suisse", "valeur": "30", "quantite": "1"}
    r, page = lou.envoyer("/impots/douane/fr", **champs | {f"c.marchandises.0.{k}": v for k, v in ligne.items()})
    assert r.status == 200 and "rien à payer" in page
    assert lou.envoyer("/impots/douane/fr", **champs)[0].status == 409
    assert "Demander une déclaration" in alix.lire("/impots/demande") and lou.demander("GET", "/impots/demande")[0].status in (
        403,
        409,
    )
