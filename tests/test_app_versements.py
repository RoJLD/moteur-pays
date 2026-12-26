import copy
from datetime import UTC, date, datetime, timedelta

import pytest

from app.demandes import Envoi
from modules.reglement import Irregularite
from modules.versements.exemple import foyer
from tests.test_app_demandes import PIECES, PRIME, SUBVENTION
from tests.test_app_groupe import monde, relire  # noqa: F401
from tests.test_app_serveur import essai  # noqa: F401


@pytest.fixture
def accord(monde):  # noqa: F811
    g, h, gens = monde
    ada, bob, *_ = gens
    g.ouvrir_demarche(ada, PRIME)
    n = g.deposer_demande(bob, PRIME, foyer(1900), [Envoi("identite", "carte.png", b"x")])
    assert g.suivi(n, g.demande(bob, n)) is None  # nothing before the decision
    g.decider_demande(ada, n, "accord", "")
    return g, h, gens, n


def le(h, an, mois, jour):
    h.instant = datetime(an, mois, jour, 12, tzinfo=UTC)


def suivi(g, qui, n):
    return g.suivi(n, g.demande(qui, n))


def test_a_benefit_is_paid_then_waits_for_a_declaration(accord):
    g, h, (ada, bob, *_), n = accord  # asked in January 2027
    le(h, 2027, 2, 6)
    assert any("Verser" in t.texte for t in g.attentes(ada))
    g.noter_versements(ada, n)
    with pytest.raises(Irregularite, match="Aucun versement"):
        g.noter_versements(ada, n)
    le(h, 2027, 5, 6)
    g.noter_versements(ada, n)
    h2 = relire(g)
    s = suivi(h2, bob, n)
    assert [next(iter(e["mois"])) for e in s._tous("versement")] == [date(2027, m, 1) for m in (1, 2, 3)]
    assert s.attendue(date(2027, 5, 6)) == date(2027, 4, 1) and h2.controler() == []
    assert any("Déclarer votre situation" in t.texte for t in h2.attentes(bob))
    h2.declarer_changement(bob, n, foyer(1900), date(2027, 4, 1))
    h2.noter_versements(ada, n)
    assert len(suivi(h2, bob, n)._tous("versement")) == 4 and '"2027-01-01"' in h2.mes_donnees(bob)


def test_a_late_raise_must_be_given_back_unless_contested(accord):
    g, h, (ada, bob, chloe, _), n = accord
    le(h, 2027, 3, 6)
    g.noter_versements(ada, n)
    with pytest.raises(Irregularite, match="une fois arrivé"):
        g.declarer_changement(bob, n, foyer(2300), date(2027, 4, 1))
    g.declarer_changement(bob, n, foyer(2300), date(2027, 1, 1))
    (dette, du), *_ = g.dettes(suivi(g, bob, n)).items()
    with pytest.raises(Irregularite):
        g.contester_trop_percu(chloe, n, dette, "Pas à moi")
    g.contester_trop_percu(bob, n, dette, "Le mois de janvier est faux")
    assert any("contestation" in t.texte for t in g.attentes(ada))
    g.traiter_trop_percu(ada, n, dette, "repondre", 10, "Dix euros en moins")
    g.traiter_trop_percu(ada, n, dette, "rembourser", round(du - 10, 2), "")
    assert g.dettes(suivi(relire(g), bob, n)) == {} and relire(g).controler() == []


def test_a_request_is_kept_while_it_is_paid(accord):
    g, h, (ada, *_), n = accord
    h.instant += timedelta(days=3 * 366)
    g.purger()
    assert g.m.demande(n) is not None
    g.arreter_versements(ada, n, date(2027, 1, 1), "Départ")
    h.instant += timedelta(days=2 * 366 + 5)
    g.purger()
    assert g.m.demande(n) is None and relire(g).controler() == []


def test_a_grant_that_is_not_a_benefit_has_no_payments(monde):  # noqa: F811
    g, _, (ada, bob, *_) = monde
    g.ouvrir_demarche(ada, SUBVENTION)
    n = g.deposer_demande(bob, SUBVENTION, {"association": "Le Four", "montant": 10, "objet": "projet"}, PIECES)
    for etape in ("recevabilité", "avis de la commission"):
        g.franchir_etape(ada, n, etape, "")
    g.decider_demande(ada, n, "accord", "", 10)
    assert suivi(g, bob, n) is None
    with pytest.raises(Irregularite, match="aucun versement"):
        g.noter_versements(ada, n)


def test_payments_from_the_pages(essai):  # noqa: F811
    g, (alix, noa, *_) = essai
    g.m.aujourdhui = lambda: date(2027, 1, 11)
    ids = {nom: c for c, nom in g.m.noms().items()}
    n = g.deposer_demande(ids["Noa"], PRIME, copy.deepcopy(foyer(1900)), [Envoi("identite", "a.png", b"x")])
    g.decider_demande(ids["Alix"], n, "accord", "")
    page = noa.lire(f"/demandes/{n}")
    assert "Prochain versement" in page and ">C&#x27;est versé<" not in page
    g.m.aujourdhui = lambda: date(2027, 2, 6)
    assert ">C&#x27;est versé<" in alix.lire(f"/demandes/{n}")
    alix.faire(f"/demandes/{n}/versements")
    assert "Versé pour 01/2027" in noa.lire(f"/demandes/{n}")
    page = noa.lire(f"/demandes/{n}/declaration")
    assert 'value="1900"' in page
    champs = {"c.residence": "oui", "c.couple": "non", "c.logement": "oui", "n.personnes": "2", "depuis": "2027-01-01"}
    champs |= {"c.personnes.0.naissance": "1990-04-12", "c.personnes.0.enfant": "non", "c.personnes.0.salaire": "2300"}
    champs |= {"c.personnes.1.naissance": "2021-02-03", "c.personnes.1.enfant": "oui"}
    r, page = noa.envoyer(f"/demandes/{n}/declaration", **champs | {"c.couple": ""})
    assert r.status == 409 and 'value="2300"' in page
    noa.faire(f"/demandes/{n}/declaration", **champs)
    page = noa.lire(f"/demandes/{n}")
    assert "Trop-perçu TP-1" in page and "Contester" in page
    noa.faire(f"/demandes/{n}/contestation", dette="TP-1", motif="<Non>")
    page = alix.lire(f"/demandes/{n}")
    assert "&lt;Non&gt;" in page and "Répondre à la contestation" in page
    assert alix.envoyer(f"/demandes/{n}/trop-percu", dette="TP-1", geste="remettre", montant="99999", motif="x")[0].status == 409
    alix.faire(f"/demandes/{n}/trop-percu", dette="TP-1", geste="repondre", montant="0", motif="Le calcul est juste")
    alix.faire(f"/demandes/{n}/trop-percu", dette="TP-1", geste="remettre", montant="1,50", motif="Un geste")
    alix.faire(f"/demandes/{n}/arret", mois="2027-03-01", motif="Déménagement")
    assert "Arrêt à partir de 03/2027" in noa.lire(f"/demandes/{n}")
    assert noa.envoyer(f"/demandes/{n}/versements")[0].status == 409
