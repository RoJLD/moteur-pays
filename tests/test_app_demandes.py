import re
import sqlite3
from datetime import date, timedelta
from urllib.parse import quote

import pytest

from app.demandes import Envoi
from modules.reglement import Irregularite
from tests.test_app_groupe import monde, relire  # noqa: F401
from tests.test_app_serveur import essai  # noqa: F401

SUBVENTION, PRIME, RSA = "exemple-subvention-association", "fr-prime-activite", "fr-rsa"
REPONSES = {"association": "Le Four", "montant": 1500, "objet": "projet"}
PIECES = [Envoi("statuts", "statuts.pdf", b"statuts"), Envoi("comptes", "comptes.pdf", b"comptes")]
FOYER = {
    "residence": True,
    "couple": False,
    "logement": False,
    "personnes": [{"naissance": date(1990, 5, 1), "enfant": False, "salaire": 1800}],
}


@pytest.fixture
def guichet(monde):  # noqa: F811
    g, h, gens = monde
    for x in (SUBVENTION, PRIME):
        g.ouvrir_demarche(gens[0], x)
    return g, h, gens


def test_a_request_from_form_to_decision(guichet):
    g, _, (ada, bob, chloe, _) = guichet
    n = g.deposer_demande(bob, SUBVENTION, REPONSES, PIECES[:1])
    assert g.demande(bob, n).etat(g.m.aujourdhui()).manquantes == ("comptes",)
    with pytest.raises(Irregularite, match="introuvable"):
        g.demande(chloe, n)
    with pytest.raises(Irregularite):
        g.franchir_etape(bob, n, "recevabilité", "")
    g.demander_pieces(ada, n, ["comptes"], g.m.aujourdhui() + timedelta(days=10))
    assert any("Envoyer des pièces" in t.texte for t in g.attentes(bob))
    g.fournir_pieces(bob, n, PIECES[1:])
    assert not any("Envoyer des pièces" in t.texte for t in g.attentes(bob))
    assert any("Répondre à la demande" in t.texte for t in g.attentes(ada))
    for etape in ("recevabilité", "avis de la commission"):
        g.franchir_etape(ada, n, etape, "Favorable")
    g.decider_demande(ada, n, "accord", "", 1200)
    h = relire(g)
    d = h.demande(bob, n)
    assert d.etat(g.m.aujourdhui()).statut == "accordé" and d.evenements[-1]["montant"] == 1200
    assert h.controler() == [] and not any("demande" in t.texte for t in h.attentes(ada))
    numero = g.m.pieces_de(n)[0]["numero"]
    assert h.lire_piece(ada, n, numero) == ("statuts.pdf", b"statuts")
    assert "Le Four" not in str([dict(x) for x in g.m._lire("SELECT * FROM evenements")])
    assert "Le Four" in g.mes_donnees(bob) and "Le Four" not in g.mes_donnees(ada)


def test_nobody_answers_their_own_request(guichet):
    g, _, (ada, *_) = guichet
    n = g.deposer_demande(ada, SUBVENTION, REPONSES, PIECES)
    assert g.demandes_a_instruire(ada) == {}
    with pytest.raises(Irregularite, match="sa propre demande"):
        g.franchir_etape(ada, n, "recevabilité", "")


def test_the_calculation_and_a_decision_that_departs_from_it(guichet):
    g, _, (ada, bob, *_) = guichet
    examen = g.simuler(PRIME, FOYER)
    assert examen.ouvert and examen.montant > 0 and g.etat.demandes == {}
    n = g.deposer_demande(bob, PRIME, FOYER, [Envoi("identite", "carte.png", b"x")])
    with pytest.raises(Irregularite, match="s'écarte du calcul"):
        g.decider_demande(ada, n, "accord", "", 1)
    g.decider_demande(ada, n, "accord", "", examen.montant)
    assert not relire(g).demande(bob, n).evenements[-1]["ecart"]


def test_silence_then_an_appeal(guichet):
    g, h, (ada, bob, *_) = guichet
    n = g.deposer_demande(bob, PRIME, FOYER, [Envoi("identite", "carte.png", b"x")])
    h.instant += timedelta(days=70)
    assert g.demande(bob, n).etat(g.m.aujourdhui()).implicite
    with pytest.raises(Irregularite):
        g.contester(bob, n, "contentieux", "Trop tôt")
    g.contester(bob, n, "prealable", "Personne n'a répondu")
    assert any("recours" in t.texte for t in g.attentes(ada))
    g.repondre_au_recours(ada, n, "prealable", True, "Vous avez raison")
    assert g.demande(bob, n).issue(g.m.aujourdhui()) == "refus annulé" and g.recours_en_attente(g.demande(ada, n)) == []


def test_a_finished_request_is_erased_after_its_term(guichet):
    g, h, (ada, bob, *_) = guichet
    n = g.deposer_demande(bob, PRIME, FOYER, [Envoi("identite", "carte.png", b"x")])
    ouverte = g.deposer_demande(bob, SUBVENTION, REPONSES, PIECES)
    g.decider_demande(ada, n, "refus", "Non")
    h.instant += timedelta(days=366 * 2 + 5)
    g.entretenir()
    assert g.m.demande(n) is None and g.m.pieces_de(n) == [] and g.m.etapes(n) == []
    assert g.m.demande(ouverte) is not None  # never answered: it is still owed an answer
    assert list(g.mes_demandes(bob)) == [ouverte] and relire(g).controler() == []


def test_leaving_withdraws_what_was_not_answered(guichet):
    g, _, (ada, bob, *_) = guichet
    n = g.deposer_demande(bob, SUBVENTION, REPONSES, PIECES)
    g.partir(bob)
    assert g.demande(ada, n).etat(g.m.aujourdhui()).statut == "retiré"


def test_altering_a_request_shows(guichet):
    g, _, (_, bob, *_) = guichet
    n = g.deposer_demande(bob, SUBVENTION, REPONSES, PIECES)
    g.m.base.execute("UPDATE envois SET contenu = ?", (sqlite3.Binary(b"autre"),))
    g.m.base.execute("UPDATE etapes SET contenu = replace(contenu, '1500', '9500')")
    g.m.base.commit()
    assert n in relire(g).controler()[0]
    with pytest.raises(Irregularite, match="modifié hors de l'app"):
        g.lire_piece(bob, n, g.m.pieces_de(n)[0]["numero"])


def test_a_refused_request_leaves_nothing(guichet):
    g, _, (_, bob, *_) = guichet
    with pytest.raises(Irregularite):
        g.deposer_demande(bob, SUBVENTION, {"association": "Le Four"}, PIECES)
    assert g.m._lire("SELECT * FROM demandes") == [] and g.m._lire("SELECT * FROM envois") == []


def envoyer(n, chemin, champs, fichiers=()):
    """A form with files, as a browser sends it."""
    morceaux = [(f'name="{k}"', v.encode()) for k, v in ({"jeton": n.jeton} | champs).items()]
    morceaux += [(f'name="{k}"; filename="{nom}"', x) for k, nom, x in fichiers]
    corps = b"".join(b"--LIM\r\nContent-Disposition: form-data; " + a.encode() + b"\r\n\r\n" + b + b"\r\n" for a, b in morceaux)
    return n.demander("POST", chemin, brut=corps + b"--LIM--\r\n", Content_Type="multipart/form-data; boundary=LIM")


def test_requests_from_the_pages(essai):  # noqa: F811
    g, (alix, noa, sacha, lou) = essai
    assert "Prime" in noa.lire("/demandes").title() and "À instruire" not in noa.lire("/demandes")
    assert noa.demander("GET", "/demandes/N1")[0].status == 409  # Sacha's
    assert "Le Four partagé" in sacha.lire("/demandes/N1")
    avant = len(g.etat.demandes)
    base = f"/demarches/{PRIME}"
    noa.lire(base)
    champs = {"c.residence": "oui", "c.couple": "non", "c.logement": "non", "n.personnes": "1"}
    champs |= {"c.personnes.0.naissance": "1990-05-01", "c.personnes.0.enfant": "non", "c.personnes.0.salaire": "1 800"}
    r, page = envoyer(noa, base, champs | {"ajouter": "personnes"})
    assert r.status == 200 and 'name="n.personnes" value="2"' in page and 'value="1990-05-01"' in page
    r, page = envoyer(noa, base, champs | {"n.personnes": "2", "simuler": "oui"})
    assert r.status == 200 and "€ par mois" in page and len(g.etat.demandes) == avant
    r, page = envoyer(noa, base, champs | {"c.couple": ""}, [("piece.identite", "a.png", b"x")])
    assert r.status == 409 and "Choisissez à nouveau vos fichiers" in page
    r, _ = envoyer(noa, base, champs, [("piece.identite", "carte d'été.png", b"\x89PNG"), ("piece.salaires", "", b"")])
    assert r.status == 303
    n = r.getheader("Location")
    page = noa.lire(n)
    fichier = re.search(rf"{n}/fichiers/\d+", page)[0]
    r, _ = alix.demander("GET", fichier.replace(n, "/demandes/N1"))
    assert r.status == 409
    r, _ = noa.demander("GET", fichier)
    assert r.status == 200 and quote("carte d'été.png", safe="") in r.getheader("Content-Disposition")
    page = alix.lire(n)
    assert "Ce que donne le calcul" in page and "Retirer cette demande" not in page
    assert alix.envoyer(f"{n}/decider", sens="accord", montant="beaucoup")[0].status == 409
    alix.faire(f"{n}/decider", sens="refus", motif="Justificatif illisible")
    page = noa.lire(n)
    assert "Refusée" in page and "Justificatif illisible" in page and "Former ce recours" in page
    assert "a avancé" in noa.lire("/boite")
    noa.faire(f"{n}/recours", recours="prealable", motif="Il est lisible")
    alix.lire(n)
    alix.faire(f"{n}/reponse", recours="prealable", succes="oui", motif="C'est vrai")
    assert "refus annulé" in noa.lire(n)
    sacha.lire("/demandes/N1")
    r, _ = envoyer(sacha, "/demandes/N1/pieces", {}, [("piece.comptes", "comptes.pdf", b"c")])
    assert r.status == 303
    alix.lire("/demandes/N1")
    alix.faire("/demandes/N1/demander", piece="devis", limite=str(g.m.aujourdhui() + timedelta(days=9)))
    alix.faire("/demandes/N1/etape", etape="recevabilité", avis="Complet")
    alix.faire("/demandes/N1/etape", etape="avis de la commission", avis="")
    alix.faire("/demandes/N1/decider", sens="accord", montant="1 200,50", motif="Bravo")
    assert "1\u202f200,50 €" in sacha.lire("/demandes/N1")
    alix.faire(f"/demarches/{PRIME}/fermer")
    assert lou.demander("GET", base)[0].status == 409
    assert lou.envoyer("/demarches", code=RSA)[0].status == 409
    alix.faire("/demarches", code=RSA)
    assert lou.demander("GET", f"/demarches/{RSA}")[0].status == 200
