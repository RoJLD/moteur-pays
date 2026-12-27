import json
from datetime import timedelta

import pytest

from app.groupe import Groupe
from modules.reglement import Irregularite
from tests.test_app_groupe import CORPS, monde, seance  # noqa: F401
from tests.test_app_serveur import essai  # noqa: F401


def textes(avis):
    return [a.texte for a in avis]


def test_each_person_hears_what_concerns_them(monde):  # noqa: F811
    g, _, (ada, bob, chloe, dan) = monde
    p = g.proposer(bob, "Le repas", CORPS)
    g.amender(chloe, p, CORPS.replace("4 euros", "5 euros"))
    g.argumenter(dan, p, "1", 1, "contre", "Trop cher")
    neufs = g.avis_de(bob)[0]
    assert len(neufs) == 2 and "argument contre votre texte" in neufs[0].texte and "amendement 1" in neufs[1].texte
    assert textes(g.avis_de(dan)[0]) == [f"{bob} propose « Le repas »"]
    g.marquer_lu(bob, neufs[1].rang)  # the page was opened before the argument came
    assert textes(g.avis_de(bob)[0]) == [neufs[0].texte] and textes(g.avis_de(bob)[1]) == [neufs[1].texte]
    g.marquer_lu(bob, 10**9)
    g.proposer(chloe, "Autre", CORPS)
    assert len(g.avis_de(bob)[0]) == 1  # reading never runs ahead of what happened
    g.m.noter_lecture(bob, seulement_moi=True)
    assert g.avis_de(bob)[0] == []
    # Whoever comes later is not told the past, and nothing is lost by starting the app again.
    eve = g.accueillir(g.inviter(ada, ["membre"]), "Eve")
    assert g.avis_de(eve) == ([], [])
    assert Groupe(g.m).avis_de(dan) == g.avis_de(dan)


def test_what_waits_goes_away_once_done(monde):  # noqa: F811
    g, _, gens = monde
    ada, bob, chloe, dan = gens
    p = g.proposer(bob, "Le repas", CORPS)
    s = g.convoquer(ada, g.m.aujourdhui(), [p], True)
    assert "confier votre vote" in g.attentes(dan)[0].texte
    g.donner_pouvoir(dan, s, chloe)
    assert g.attentes(dan) == [] and "confie son vote" in g.avis_de(chloe)[0][0].texte
    g.ouvrir(ada, s)
    assert "Rejoindre" in g.attentes(bob)[0].texte
    for x in (bob, chloe):
        g.arriver(x, s)
    g.ouvrir_scrutin(ada, s, p)
    code = g.etat.seances[s].scrutin["code"]
    g.voter(chloe, s, code, "pour")
    assert "Voter" in g.attentes(chloe)[0].texte  # the vote she carries is still to cast
    g.voter(chloe, s, code, "pour", dan)
    assert g.attentes(chloe) == []
    for x in (ada, bob):
        g.voter(x, s, code, "pour")
    g.clore_scrutin(ada, s)
    g.lever(ada, s)
    assert any("est adoptée" in t for t in textes(g.avis_de(bob)[0]))
    assert [t.texte for t in g.attentes(ada)] == ["Signer la décision « Le repas »"] and g.attentes(bob) == []
    g.signer(ada, p, next(iter(g.etat.actes.types)), "Présidence")
    assert "Publier" in g.attentes(ada)[0].texte


def test_a_cancelled_sitting_leaves_no_dead_link(monde):  # noqa: F811
    g, _, (ada, bob, *_) = monde
    p = g.proposer(ada, "Le repas", CORPS)
    g.annuler_seance(ada, g.convoquer(ada, g.m.aujourdhui(), [p]))
    assert "annulée" in g.avis_de(bob)[0][0].texte and not any("est convoquée" in t for t in textes(g.avis_de(bob)[0]))


def test_letters_stay_between_two_sides(monde):  # noqa: F811
    g, _, (ada, bob, chloe, _) = monde
    code = g.ecrire(bob, "Une question", "Puis-je payer en deux fois ?")
    assert g.courrier_a_lire(ada) == 1 and g.courrier_a_lire(chloe) == 0
    for action in (
        lambda: g.fil(chloe, code),
        lambda: g.repondre_courrier(chloe, code, "Moi aussi"),
        lambda: g.fils_du_groupe(chloe),
    ):
        with pytest.raises(Irregularite):
            action()
    with pytest.raises(Irregularite, match="Votre rôle"):
        g.ecrire(chloe, "Au nom du groupe", "Faux", a=bob)
    g.ouvrir_fil(ada, code)
    assert g.courrier_a_lire(ada) == 0
    assert (g.m.acces(bob)[0]["genre"], g.m.acces(bob)[0]["par"]) == ("courrier avec le groupe ouvert", ada)
    g.repondre_courrier(ada, code, "Oui")
    assert g.courrier_a_lire(bob) == 1
    g.ouvrir_fil(bob, code)
    g.terminer_fil(bob, code)
    with pytest.raises(Irregularite, match="terminé"):
        g.repondre_courrier(ada, code, "Encore")
    assert "deux fois" not in json.dumps(g.m.evenements(), ensure_ascii=False)  # never in what cannot be erased


def test_time_erases_what_it_must(monde):  # noqa: F811
    g, h, (ada, bob, *_) = monde
    ouvert, clos = g.ecrire(bob, "Ouvert", "a"), g.ecrire(bob, "Clos", "b")
    g.terminer_fil(ada, clos)
    g.m.tracer("entrée", bob)
    h.instant += timedelta(days=365)
    g.purger()
    assert len(g.m.fils()) == 2 and g.m.acces(bob)  # the last day still counts
    g.m.tracer("entrée", ada)
    h.instant += timedelta(days=1)
    g.purger()
    assert [f["code"] for f in g.m.fils()] == [ouvert] and g.m.messages(clos) == []
    assert g.m.acces(bob) == [] and len(g.m.acces(ada)) == 1


def test_a_copy_of_one_s_data_and_closing_the_account(monde):  # noqa: F811
    g, _, gens = monde
    _, bob, chloe, _ = gens
    p = g.proposer(bob, "Le repas", CORPS)
    g.ecrire(bob, "Une question", "Entre nous")
    g.ecrire(chloe, "Autre chose", "Rien à voir")
    s = seance(g, gens, p)
    donnees = json.loads(g.mes_donnees(bob))
    assert donnees["nom"] == "Bob" and donnees["courrier"][0]["messages"][0]["texte"] == "Entre nous"
    assert {"proposition.deposee", "mandat.donne", "seance.arrivee"} <= {x["genre"] for x in donnees["evenements"]}
    assert "Chloé" not in json.dumps(donnees, ensure_ascii=False) and "Rien à voir" not in json.dumps(donnees, ensure_ascii=False)
    g.quitter(bob, s)
    g.partir(bob)
    assert g.m.fils(bob) == [] and g.m.lecture(bob) == (0, False)
    with pytest.raises(Irregularite):
        g.mes_donnees(bob)


def test_changing_one_s_name(monde):  # noqa: F811
    g, _, (_, bob, *_) = monde
    g.changer_nom(bob, "bob")  # one's own name in another case
    g.changer_nom(bob, "Robert")
    assert g.m.noms()[bob] == "Robert"
    with pytest.raises(Irregularite, match="déjà pris"):
        g.changer_nom(bob, "ada")


def test_the_box_from_the_pages(essai):  # noqa: F811
    g, (alix, noa, sacha, _) = essai
    page = noa.lire("/boite")
    assert "Ma boîte (17)" in page and "Répondre à la consultation" in page and "Courrier reçu par le groupe" not in page
    noa.faire("/boite/lu", rang=g.etat.rang)
    assert "Ma boîte (2)" in noa.lire("/boite") and "Rien de nouveau" in noa.lire("/boite")
    fil = noa.faire("/courrier", objet="<i>Clé</i>", texte="<script>x</script>")
    assert "&lt;script&gt;" in noa.lire(fil) and "<script>x" not in noa.lire(fil)
    assert sacha.demander("GET", fil)[0].status == 409
    assert "&lt;i&gt;Clé" in alix.lire("/boite")
    alix.faire(fil, texte="Voici la clé")
    assert "Voici la clé" in noa.lire(fil) and "Alix, pour le groupe" in noa.lire(fil)
    sacha_id = next(c for c, n in g.m.noms().items() if n == "Sacha")
    r, page = noa.envoyer("/courrier", personne=sacha_id, objet="Convocation", texte="Venez")
    assert r.status == 409 and "Venez" in page  # refused, and given back
    assert g.m.fils(sacha_id) == []


def test_privacy_from_the_pages(essai):  # noqa: F811
    _, (alix, noa, *_) = essai
    noa.faire("/moi/nom", nom="Noa B.")
    assert "Noa B." in alix.lire("/membres")
    r, texte = noa.demander("GET", "/moi/donnees.json")
    assert r.status == 200 and json.loads(texte)["nom"] == "Noa B." and "attachment" in r.getheader("Content-Disposition")
    assert "12 mois" in noa.lire("/vie-privee") and "Alix" in noa.lire("/vie-privee")
    noa.biscuit = None
    assert "Alix" not in noa.lire("/vie-privee") and noa.lire("/accessibilite")  # no name for people outside
    assert noa.demander("GET", "/moi/donnees.json")[0].status == 303
