from datetime import timedelta

import pytest

from app.demandes import Envoi
from modules.reglement import Irregularite
from modules.versements.exemple import foyer
from tests.test_app_achats import BANQUE, fonde, propre
from tests.test_app_demandes import PIECES, PRIME, SUBVENTION
from tests.test_app_groupe import relire
from tests.test_app_serveur import essai  # noqa: F401

COMPTE = "65 Autres charges de gestion courante"


def demander(g, ada, qui, montant):
    n = g.deposer_demande(qui, SUBVENTION, {"association": "Le Four", "montant": montant, "objet": "projet"}, PIECES)
    for etape in ("recevabilité", "avis de la commission"):
        g.franchir_etape(ada, n, etape, "")
    g.decider_demande(ada, n, "accord", "", montant)
    return n


@pytest.fixture
def groupe(tmp_path):
    g, h, ada, bob = fonde(tmp_path, "")
    g.ouvrir_demarche(ada, SUBVENTION)
    chloe = g.accueillir(g.inviter(ada, ["membre"]), "Chloé")
    return g, h, (ada, bob, chloe)


def suivre(g, ada, n, **plus):
    fin = g.m.aujourdhui().replace(month=12, day=31)
    g.agir_subvention(ada, n, "suivi", {"objet": "Un four", "fin": fin} | plus)


def verser(g, ada, n, montant):
    g.agir_subvention(ada, n, "ordre", {"montant": montant})
    (due,) = g.subvention(ada, n).a_payer()
    g.agir_subvention(ada, n, "versement", {"jour": g.m.aujourdhui(), "numero": due, "par": BANQUE})


def test_from_the_decision_to_what_must_be_given_back(groupe):
    g, h, (ada, bob, chloe) = groupe
    n = demander(g, ada, bob, 800)
    assert any("Suivre le versement" in t.texte for t in g.attentes(ada))
    suivre(g, ada, n, cout=1000)
    with pytest.raises(Irregularite):
        g.agir_subvention(ada, n, "ordre", {"montant": 100})  # nothing is set aside
    g.agir_subvention(ada, n, "engagement", {"compte": COMPTE})
    verser(g, ada, n, 800)
    assert any("à quoi votre subvention a servi" in t.texte for t in g.attentes(bob))
    assert set(g.gestes_subvention(bob, g.subvention(bob, n))) == {"compte-rendu"}
    h.instant += timedelta(days=5)
    g.agir_subvention(bob, n, "compte-rendu", {"depenses": 600, "autres": 0})
    with pytest.raises(Irregularite):
        g.agir_subvention(ada, n, "fin", {"certain": True})  # 200 to give back first
    assert not g.subvention_finie(n)
    g.agir_subvention(ada, n, "reversement", {"compte": "75 Autres produits de gestion courante", "motif": "Moins cher"})
    g.agir_subvention(ada, n, "fin", {"certain": True})
    g2 = relire(g)
    assert g2.subvention_finie(n) and g2.controler() == [] and "600" in g2.mes_donnees(bob)
    with pytest.raises(Irregularite, match="introuvable"):
        g2.subvention(chloe, n)
    assert n in g2.subventions(ada) and n not in g2.subventions(chloe)


def test_a_large_grant_needs_an_agreement(groupe):
    g, _, (ada, bob, _) = groupe
    n = demander(g, ada, bob, 6000)
    suivre(g, ada, n)
    with pytest.raises(Irregularite):
        g.agir_subvention(ada, n, "engagement", {"compte": COMPTE})
    jour = g.m.aujourdhui()
    ligne = [{"jour": jour, "montant": 4000}, {"jour": jour + timedelta(days=60), "montant": 1000}]
    accord = {"objet": "Un four", "versements": ligne, "proportionnelle": False}
    with pytest.raises(Irregularite, match="doivent faire"):
        g.agir_subvention(ada, n, "convention", accord)
    ligne[1]["montant"] = 2000
    g.agir_subvention(ada, n, "convention", accord)
    g.agir_subvention(ada, n, "engagement", {"compte": COMPTE})
    with pytest.raises(Irregularite, match="La convention prévoit"):
        g.agir_subvention(ada, n, "ordre", {"montant": 5000})
    verser(g, ada, n, 4000)
    assert relire(g).subvention(bob, n).s.verse == 4000


def test_nobody_handles_their_own_grant(groupe):
    g, _, (ada, bob, _) = groupe
    n = demander(g, ada, bob, 100)
    g.donner_role(ada, bob, "tresorerie")
    g.donner_role(ada, bob, "secretariat")
    with pytest.raises(Irregularite, match="rôle"):
        suivre(g, bob, n)
    suivre(g, ada, n)
    autre = demander(g, bob, ada, 100)
    suivre(g, bob, autre)


def test_the_request_is_kept_while_the_grant_runs(groupe):
    g, h, (ada, bob, _) = groupe
    n = demander(g, ada, bob, 100)
    suivre(g, ada, n)
    h.instant += timedelta(days=6 * 366)
    g.purger()
    assert g.m.demande(n) is not None and g.controler() == []


def test_a_benefit_is_not_a_grant(groupe):
    g, _, (ada, bob, _) = groupe
    g.ouvrir_demarche(ada, PRIME)
    n = g.deposer_demande(bob, PRIME, foyer(1900), [Envoi("identite", "carte.png", b"x")])
    g.decider_demande(ada, n, "accord", "")
    with pytest.raises(Irregularite, match="introuvable"):
        g.subvention(ada, n)


def test_grants_from_the_pages(essai):  # noqa: F811
    g, (alix, noa, sacha, _) = essai
    assert "/subventions/N3" in noa.lire("/demandes/N3") and "/subventions/N3" in noa.lire("/achats")
    assert "/subventions/N3" not in sacha.lire("/achats") and sacha.demander("GET", "/subventions/N3")[0].status == 409
    alix.lire("/subventions/N3/suivi")
    fin = str(g.m.aujourdhui().replace(month=12, day=31))
    alix.faire("/subventions/N3/suivi", **{"c.objet": "Four", "c.fin": fin, "c.cout": "500"})
    alix.lire("/subventions/N3/engagement")
    alix.faire("/subventions/N3/engagement", **{"c.compte": COMPTE})
    alix.faire("/subventions/N3/ordre", **{"c.montant": "300"})
    due = next(iter(g.subvention(next(iter(g.m.noms())), "N3").a_payer()))
    alix.faire("/subventions/N3/versement", **{"c.jour": str(g.m.aujourdhui()), "c.numero": due, "c.par": BANQUE})
    page = noa.lire("/subventions/N3")
    assert "300 €" in propre(page) and "Rendre compte" in page and "Compte rendu attendu" in page
    noa.lire("/subventions/N3/compte-rendu")
    noa.faire("/subventions/N3/compte-rendu", **{"c.depenses": "100", "c.autres": "0"})
    assert "sont à rendre" in noa.lire("/subventions/N3") and "Réclamer" in alix.lire("/subventions/N3")
