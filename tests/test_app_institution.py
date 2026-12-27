import re
from datetime import date, timedelta
from html import unescape

import pytest

from app.association import a_piece
from app.exemple import REGLES, groupe_a_composer
from app.groupe import Groupe
from app.institution import (
    AUSSITOT,
    FORMALITES,
    PARTAGE,
    PIECES_AU_DEPART,
    PUBLIEE,
    REPORT,
    TRANSMISE,
    reglages_au_depart,
)
from app.magasin import Magasin
from app.serveur import Formulaire
from modules.institution.fabrique import lire_statuts
from modules.reglement import Irregularite
from tests.test_app_groupe import Horloge, relire
from tests.test_app_serveur import Navigateur, lancer

BANQUE = "512 Banque"
TOUT = {"cotisations": True, "dons": True, "parts": True, "ventes": True, "resultat": PARTAGE, "effet": TRANSMISE}


def groupe(chemin, **plus):
    h = Horloge()
    g = Groupe(Magasin(chemin / "groupe.db", h))
    ada = g.m.creer_compte("Ada")
    g.fonder("Les voisins", REGLES | {"registres": "exemple-petite-institution", "association": ""} | plus, ada)
    return g, h, ada, g.accueillir(g.inviter(ada, ["membre"]), "Bob")


def fonder(g, ada, **plus):
    x = g.atelier(ada)
    champs = {c.code: c for c in g.actes_possibles(ada)["fondation"].champs(x)}
    siens = {c.code: c.choix[0] for c in champs["bureau"].champs if c.code == "a_tarif"}
    siens |= {c.code: c.minimum for c in champs["bureau"].champs if c.code == "a_parts"}
    gens = zip(x.s.fonctions.values(), ("Ada", "Bob"), strict=True)
    bureau = [{"b_fonction": f.nom, "nom": "Exemple", "prenom": p, "a_compte": p} | siens for f, p in gens]
    an = g.m.aujourdhui().replace(month=1, day=1)
    annee = {"a_debut": an, "a_fin": an.replace(month=12, day=31)}
    return g.agir(ada, "fondation", {"nom": "La remise", "bureau": bureau} | annee | plus)


def composer(g, qui, choix, **plus):
    g.composer_institution(qui, choix, reglages_au_depart(choix) | {"convocation": 0} | plus)


def premier(g, qui, acte, champ):
    x = g.atelier(qui)
    return next(c for c in g.actes_possibles(qui)[acte].champs(x) if c.code == champ).choix[0]


def tenir(g, ada, bob, **points):
    """Call a meeting for the same day, where both vote for everything."""
    jour = g.m.aujourdhui()
    g.agir(ada, "assemblee", {"seance": jour} | points)
    f, codes = Formulaire(b""), [g.membre_de(x) for x in (ada, bob)]
    votes = {f"r.{p['code']}": ["pour"] for p in g.association(ada).reunions[f"AG-{jour}"].points}
    f.champs = {"present": codes, "president": codes[:1]} | votes
    return g.conclure_assemblee(ada, g.tenue(ada, f"AG-{jour}", f))


def test_every_mix_of_pieces_makes_an_institution_that_can_be_founded(tmp_path):
    for n in range(16):
        for resultat in (REPORT, PARTAGE):
            choix = {p: bool(n >> i & 1) for i, p in enumerate(("cotisations", "dons", "parts", "ventes"))}
            choix |= {"resultat": resultat, "effet": (AUSSITOT, *FORMALITES)[n % 3]}
            dossier = tmp_path / f"{n}{resultat[0]}"
            dossier.mkdir()
            g, _, ada, bob = groupe(dossier)
            if resultat == PARTAGE and not (choix["parts"] and choix["ventes"]):
                with pytest.raises(Irregularite, match="des parts et des ventes"):
                    composer(g, ada, choix)
                continue
            composer(g, ada, choix)
            assert fonder(g, ada) == "L'institution est créée"
            a = g.association(ada)
            assert a_piece(a, "partage") == (resultat == PARTAGE) and a_piece(a, "ventes") == choix["ventes"]
            assert ("don" in g.actes_possibles(bob), "vente" in g.actes_possibles(bob)) == (choix["dons"], choix["ventes"])
            assert "assemblee" in g.actes_possibles(ada) and g.attentes(ada) is not None
            assert relire(g).controler() == []


def test_a_year_in_a_composed_cooperative(tmp_path):
    g, h, ada, bob = groupe(tmp_path)
    composer(g, ada, TOUT, interet_max=2)
    fonder(g, ada)
    jour = {"jour": g.m.aujourdhui(), "par": BANQUE, "piece": "Remise"}
    while dues := g.atelier(bob).dues():
        g.agir(bob, "encaissement", jour | {"appel": dues[0]})
    lou = {"nom": "Exemple", "prenom": "Lou", "a_tarif": premier(g, bob, "adhesion", "a_tarif"), "a_parts": 3}
    assert g.agir(bob, "adhesion", lou) == "Exemple Lou est membre, et sa cotisation est appelée, et ses parts sont inscrites"
    with pytest.raises(Irregularite, match="nombre entier"):
        g.agir(bob, "souscription", {"membre": "Exemple Lou", "parts": 1.5})
    g.agir(bob, "souscription", {"membre": "Exemple Lou", "parts": 2})
    vente = {"montant": 100, "par": BANQUE, "piece": "Ticket"}
    g.agir(bob, "vente", vente | {"acheteur": "Exemple Lou"})
    g.agir(bob, "vente", vente)
    g.agir(bob, "vente", vente)
    g.agir(bob, "annulation-vente", {"vente": premier(g, bob, "annulation-vente", "vente"), "motif": "Rendue"})
    a = g.association(ada)
    lou = next(m for m in a.membres(g.m.aujourdhui()) if g.nom_membre(a, m) == "Exemple Lou")
    assert a.parts(lou) == 5 and a.montant_capital() == 14000 and sum(a.achats(h().year).values()) == 20000
    with pytest.raises(Irregularite, match="ne permet pas d'enregistrer les ventes"):
        g.agir(ada, "vente", vente)
    with pytest.raises(Irregularite, match="comptes de l'année"):
        g.agir(ada, "assemblee", {"seance": g.m.aujourdhui(), "ristournes": 5, "discussions": [{"objet": "Rien"}]})

    assert "annee" not in g.actes_possibles(bob)
    h.instant += timedelta(days=366)
    g.agir(bob, "annee", g.gestes_association()["annee"].depart(g.atelier(bob)))
    assert g.agir(bob, "renouvellement", {"horizon": 0}).startswith("Cotisations appelées : 3")
    for due in g.atelier(bob).dues():
        g.agir(bob, "encaissement", jour | {"appel": due, "jour": g.m.aujourdhui()})
    comptes = next(c for c in g.actes_possibles(ada)["assemblee"].champs(g.atelier(ada)) if c.code == "comptes").choix[0]
    with pytest.raises(Irregularite, match="ne dépasse pas 2 %"):
        g.agir(ada, "assemblee", {"seance": g.m.aujourdhui(), "comptes": comptes, "interet": 2.5})
    faits = tenir(g, ada, bob, comptes=comptes, interet=1.5, ristournes=40)
    numero = f"RES-{g.m.aujourdhui().year}-001"
    assert faits == [f"{numero}, {g.association(ada).effets[numero].point['objet']} : publication, transmission à faire"]
    assert "execution" not in g.actes_possibles(ada) and "versement" not in g.actes_possibles(bob)

    # Voted, then published, then sent, then carried out: only then is anything owed.
    for reste in ("Transmission à faire", "compte à partir du"):
        assert reste in g.agir(ada, "publication", {"decision": premier(g, ada, "publication", "decision")})
    assert any("est publiée" in x.texte for x in g.avis_de(bob)[0])
    assert relire(g).controler() == []
    assert g.agir(ada, "execution", {"decision": premier(g, ada, "execution", "decision")}).endswith("approuvés")
    a = g.association(ada)
    assert a.a_verser[lou] == 4000 + 150 * 355 // 365  # shares paid on 11 January
    g.agir(bob, "versement", {"membre": "Exemple Lou", "piece": "Virement"})
    g.agir(bob, "depart", {"membre": "Exemple Lou", "motif": "Déménage"})
    assert g.agir(bob, "remboursement", {"membre": "Exemple Lou", "piece": "Virement"}).startswith("Versé : 100,00")
    h.instant += timedelta(days=1)
    g.agir(bob, "effacement", {"fiche": "Exemple Lou", "demande": True})
    assert g.association(ada).montant_capital() == 4000 and relire(g).controler() == []


def test_a_decision_cancelled_or_cut_from_its_journal(tmp_path):
    g, _, ada, bob = groupe(tmp_path)
    composer(g, ada, PIECES_AU_DEPART | {"cotisations": False, "effet": PUBLIEE})
    fonder(g, ada)
    vote = premier_vote(g, ada)
    faits = tenir(g, ada, bob, resolutions=[{"objet": "Un banc", "texte": "Un banc est posé.", "vote": vote}])
    assert "publication à faire" in faits[0]
    choix = premier(g, ada, "annulation-decision", "decision")
    g.agir(ada, "annulation-decision", {"decision": choix, "motif": "Erreur de l'assemblée"})
    assert "publication" not in g.actes_possibles(ada) and g.controler() == []
    g.m.base.execute("DELETE FROM journaux WHERE nom = 'association.actes' AND rang = 2")
    g.m.base.commit()
    assert any("décisions" in x for x in relire(g).controler())


def premier_vote(g, qui):
    champs = {c.code: c for c in g.actes_possibles(qui)["assemblee"].champs(g.atelier(qui))}
    return champs["resolutions"].champs[-1].choix[0]


def test_what_was_composed_can_change_until_it_is_founded(tmp_path):
    g, _, ada, bob = groupe(tmp_path)
    assert g.peut_composer(ada) and not g.peut_composer(bob)
    with pytest.raises(Irregularite, match="votre rôle"):
        composer(g, bob, PIECES_AU_DEPART)
    composer(g, ada, TOUT)
    composer(g, ada, PIECES_AU_DEPART)
    assert "parts" not in g.etat.composition["texte"].split("[tarifs]")[0]
    fonder(g, ada)
    assert not g.peut_composer(ada)
    with pytest.raises(Irregularite, match="existe déjà"):
        composer(g, ada, TOUT)


def test_books_and_registers_already_begun_are_not_replaced(tmp_path):
    g, _, ada, _ = groupe(tmp_path, registres="fr-association")
    g.ecrire_comptes(ada, "exercice", {"debut": date(2027, 1, 1), "fin": date(2027, 12, 31)})
    with pytest.raises(Irregularite, match="comptes du groupe sont déjà commencés"):
        composer(g, ada, TOUT)
    composer(g, ada, PIECES_AU_DEPART | {"ventes": True})
    assert g.etat.composition["regles"] == {}
    autre = tmp_path / "autre"
    autre.mkdir()
    g, _, ada, _ = groupe(autre)
    champs = {"nom": "Exemple", "prenom": "Zoé"}
    g.ecrire_registre(ada, lambda r, jour, par: r.inscrire(jour, "personnes", champs, par))
    with pytest.raises(Irregularite, match="registres du groupe sont déjà commencés"):
        composer(g, ada, PIECES_AU_DEPART)


def test_statutes_picked_with_the_group_are_not_replaced(tmp_path):
    g, _, ada, _ = groupe(tmp_path, registres="fr-association", association="exemple-fr-statuts")
    assert not g.peut_composer(ada)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"tarifs": [{"t_nom": "Un", "t_montant": 5}, {"t_nom": "un", "t_montant": 6}]}, "Deux tarifs ont le même nom"),
        ({"tarifs": [{"t_nom": "Un", "t_montant": 5.123}]}, "deux chiffres après la virgule"),
        ({"tarifs": [{"t_nom": "Un", "t_montant": 5, "t_organisation": True}]}, "un tarif pour les personnes"),
        ({"fonctions": [{"f_nom": "Présidence", "f_nombre": 1, "f_membres": True, "f_argent": True}]}, "Convoque les assemblées"),
        ({"mandat": 1.5}, "nombre entier"),
        ({"quorum": 120}, "100 % au plus"),
        ({"pouvoirs": 10**9}, "trop grand"),
        ({"majorite": "La mienne"}, "Pour adopter"),
    ],
)
def test_settings_that_do_not_hold_are_refused_in_plain_words(tmp_path, change, message):
    g, _, ada, _ = groupe(tmp_path)
    with pytest.raises(Irregularite, match=message):
        composer(g, ada, PIECES_AU_DEPART, **change)
    assert g.etat.statuts is None and g.controler() == []


def test_a_name_cannot_write_a_rule_of_its_own(tmp_path):
    g, _, ada, _ = groupe(tmp_path)
    ruse = 'Un"\nmontant = 0\n[vote]\\ \x7f\u2028é'
    composer(
        g,
        ada,
        PIECES_AU_DEPART,
        tarifs=[{"t_nom": ruse, "t_montant": 5}, {"t_nom": "Ün", "t_montant": 1}, {"t_nom": "🙂", "t_montant": 2}],
    )
    tarifs = g.etat.statuts.tarifs
    assert [t.nom for t in tarifs.values()] == ['Un" montant = 0 [vote]\\ é', "Ün", "🙂"] and len(tarifs) == 3
    assert next(iter(tarifs.values())).montant == 5 and re.fullmatch(r"[a-z0-9_ ]+", " ".join(tarifs))


def test_the_files_written_are_those_of_the_factory(tmp_path):
    g, _, ada, _ = groupe(tmp_path)
    composer(g, ada, PIECES_AU_DEPART | {"ventes": True}, clients_max=33.5)
    fichier = tmp_path / "statuts.toml"
    fichier.write_text(
        g.etat.composition["texte"].replace('assemblee = "institution"', 'assemblee = "exemple-association"'), "utf-8"
    )
    statuts, _ = lire_statuts(fichier)
    assert float(statuts.clients.part_max) == 0.335 and statuts.tarifs == g.etat.statuts.tarifs


@pytest.fixture
def atelier():
    g, gens = groupe_a_composer()
    s = lancer(g, essai=gens)
    n = Navigateur(s.server_address[1])
    alix, noa, *_ = gens
    n.faire("/essai", compte=alix)
    n.lire("/moi")
    yield g, n, alix, noa
    s.shutdown()
    s.server_close()


def champs_de(page):
    """What a browser would send back from the form of this page."""
    champs = {}
    for nom, reste in re.findall(r'<input type="(?:text|hidden|date)" name="([^"]+)"([^>]*)>', page):
        champs[nom] = m[1] if (m := re.search(r'value="([^"]*)"', reste)) else ""
    for nom, corps in re.findall(r'<select name="([^"]+)".*?>(.*?)</select>', page):
        champs[nom] = m[1] if (m := re.search(r'value="([^"]*)" selected', corps)) else ""
    champs.pop("jeton", None)
    return {unescape(k): unescape(v) for k, v in champs.items()}


def test_composing_page_after_page_then_trying_it(atelier):
    g, n, alix, noa = atelier
    assert 'href="/institution"' in n.lire("/")
    page = n.lire("/institution")
    assert "pas que la loi les permet" in page
    choix = champs_de(page) | {"c.parts": "oui", "c.effet": PUBLIEE}
    assert n.envoyer("/institution", **choix | {"c.resultat": PARTAGE}, vers="reglages")[0].status == 409
    page = n.envoyer("/institution", **choix, vers="reglages")[1]
    assert "Prix d&#x27;une part" in page and "pas que la loi les permet" in page
    reglages = champs_de(page) | {"c.convocation": "0", "c.fonctions.0.f_nom": "Porte-parole"}
    page = n.envoyer("/institution", **reglages, ajouter="fonctions")[1]
    assert "Fonction, 3" in page and "Porte-parole" in page
    r, page = n.envoyer("/institution", **reglages | {"c.fonctions.0.f_nom": ""}, vers="relire")
    assert r.status == 409 and "Nom de la fonction" in page
    page = n.envoyer("/institution", **reglages, vers="relire")[1]
    assert "Porte-parole" in page and "convoque les assemblées" in page and "pas que la loi les permet" in page
    assert g.etat.statuts is None  # nothing is kept before the last button
    retour = n.envoyer("/institution", **champs_de(page), vers="reglages")[1]
    assert 'value="Porte-parole"' in retour
    assert n.faire("/institution", **champs_de(page), vers="creer") == "/association"
    page = n.lire("/association")
    assert "Les règles sont gardées" in page and "Changer ces règles" in page and "Créer l&#x27;institution" in page
    assert 'value="Porte-parole"' in n.envoyer("/institution", **champs_de(n.lire("/institution")), vers="reglages")[1]
    assert 'nom = "Porte-parole"' in n.lire("/institution/statuts.toml") and "publication" in n.lire(
        "/institution/decisions.toml"
    )

    page = n.lire("/association/fondation")
    bureau = champs_de(page) | {"c.nom": "La remise"}
    tarif = re.search(r'value="(Plein tarif[^"]*)"', page)[1]
    for i, p in enumerate(("Alix", "Noa")):
        bureau |= {f"c.bureau.{i}.{k}": v for k, v in {"nom": "Exemple", "prenom": p, "a_tarif": tarif, "a_compte": p}.items()}
    n.faire("/association/fondation", **bureau)
    page = n.lire("/association")
    assert "La remise" in page and "Vous avez 1 part" in page and "pas que la loi les permet" in page
    assert "<td>1</td>" in n.lire("/association/membres")
    assert n.demander("GET", "/institution")[0].status == 409
    assert n.demander("GET", "/association/decisions")[0].status == 404
    jour = {"jour": g.m.aujourdhui(), "par": BANQUE, "piece": "R"}
    for due in g.atelier(noa).dues():
        g.agir(noa, "encaissement", jour | {"appel": due})
    banc = {"objet": "Un banc", "texte": "Un banc est posé.", "vote": premier_vote(g, alix)}
    tenir(g, alix, noa, resolutions=[banc])
    page = n.lire("/association/decisions")
    numero = re.search(r'id="(RES-[^"]+)"', page)[1]
    assert "publication à faire" in page and "Exemple Alix, Porte-parole" in page
    assert "Un banc est posé." in n.lire(f"/association/decisions/{numero}.md")
    assert "Un banc" in n.lire(f"/association/publication?sur={numero}")

    avant = g.m.aujourdhui()
    assert n.envoyer("/essai/avancer", jours="3")[0].status == 404
    assert n.faire("/essai/avancer", jours="16") == "/entree"
    assert g.m.aujourdhui() == avant + timedelta(days=16)
    n.biscuit = None
    n.faire("/essai", compte=noa)
    n.lire("/moi")
    assert "Enregistrer une vente" not in n.lire("/association")
    assert n.demander("GET", "/institution")[0].status == 409 and g.controler() == []
