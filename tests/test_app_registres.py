import html
import re
from datetime import date, timedelta

import pytest

from app.groupe import Groupe
from app.magasin import Magasin
from app.sauvegarde import Sauvegardes
from modules.reglement import Irregularite
from tests.test_app_groupe import monde, relire  # noqa: F401
from tests.test_app_serveur import essai  # noqa: F401

CAMILLE = {"nom": "Exemple", "prenom": "Camille"}


def inscrire(g, qui, registre="personnes", valeurs=CAMILLE, **plus):
    return g.ecrire_registre(qui, lambda r, jour, par: r.inscrire(jour, registre, valeurs, par, **plus))


def test_records_survive_a_restart_and_stay_out_of_the_chain(monde):  # noqa: F811
    g, _, (ada, bob, *_) = monde
    with pytest.raises(Irregularite):
        g.registres(bob)
    f = inscrire(g, ada)
    h = relire(g)
    assert h.nom_fiche(h.registres(ada), f) == "Exemple Camille" and h.controler() == []
    assert "Camille" not in str([dict(x) for x in g.m._lire("SELECT * FROM evenements")])


def test_a_refused_writing_leaves_nothing(monde):  # noqa: F811
    g, _, (ada, *_) = monde
    f = inscrire(g, ada)

    def deux(r, jour, par):
        r.changer(jour, f, {"prenom": "Dominique"}, par, "Erreur")
        r.inscrire(jour, "personnes", {"nom": "Sans prénom"}, par)

    with pytest.raises(Irregularite):
        g.ecrire_registre(ada, deux)
    assert g.nom_fiche(g.registres(ada), f) == "Exemple Camille" and g.controler() == []


def test_altering_or_cutting_the_registers_shows(monde):  # noqa: F811
    g, _, (ada, *_) = monde
    inscrire(g, ada)
    inscrire(g, ada, "organisations", {"nom": "Le Four"})
    g.m.base.execute("DELETE FROM registre_journal WHERE rang = (SELECT max(rang) FROM registre_journal)")
    g.m.base.execute("DELETE FROM registre_contenus WHERE rang = (SELECT max(rang) FROM registre_contenus)")
    g.m.base.commit()
    h = relire(g)
    assert h.controler()
    with pytest.raises(Irregularite, match="modifiés hors de l'app"):
        h.registres(ada)


def test_a_record_is_erased_at_its_term_and_is_awaited_before(monde):  # noqa: F811
    g, h, (ada, *_) = monde
    f = inscrire(g, ada)
    g.ecrire_registre(ada, lambda r, jour, par: r.clore(jour, f, par, "Partie"))
    with pytest.raises(Irregularite):
        g.effacer_fiche(ada, f, False)
    h.instant += timedelta(days=3 * 366 + 5)
    assert any(t.lien == "/registres" for t in g.attentes(ada))
    g.effacer_fiche(ada, f, False)
    assert g.registres(ada)._connues("personnes") == [] and not any(t.lien == "/registres" for t in g.attentes(ada))
    assert "Camille" not in str(g.m.registres()) and relire(g).controler() == []


def test_an_erased_record_does_not_come_back_with_a_copy(monde, tmp_path):  # noqa: F811
    g, h, (ada, *_) = monde
    g.copies = Sauvegardes(tmp_path / "groupe.db", tmp_path / "sauvegardes", maintenant=h)
    f = inscrire(g, ada)
    g.entretenir()
    g.ecrire_registre(ada, lambda r, jour, par: r.clore(jour, f, par, "Demande"))
    g.effacer_fiche(ada, f, True)
    g.m.base.close()
    g.copies.restaurer(g.copies.liste()[0])
    apres = Groupe(Magasin(g.copies.base, h))
    assert (
        apres.registres(ada)._connues("personnes") == [] and "Camille" not in str(apres.m.registres()) and apres.controler() == []
    )


def test_the_registers_from_the_pages(essai):  # noqa: F811
    g, (alix, noa, *_) = essai
    assert "/registres" in alix.lire("/") and 'href="/registres"' not in noa.lire("/")
    assert noa.demander("GET", "/registres")[0].status == 409
    assert "Camille" in alix.lire("/registres/personnes")
    assert "Aucune fiche" in alix.lire("/registres/personnes?q=introuvable")
    alix.lire("/registres/personnes/nouvelle")
    saisie = {"c.nom": "Exemple", "c.prenom": "Camille", "depuis": str(g.m.aujourdhui())}
    r, page = alix.envoyer("/registres/personnes", **saisie | {"c.naissance": "hier"})
    assert r.status == 409 and "Date de naissance" in page and 'value="Camille"' in page
    r, page = alix.envoyer("/registres/personnes", **saisie)
    assert r.status == 409 and "Peut-être déjà inscrit" in page
    fiche = alix.faire("/registres/personnes", distincte="oui", **saisie)
    page = alix.lire(fiche)
    assert "habite" in page and "Clore cette fiche" in page
    assert g.m._lire("SELECT * FROM acces WHERE genre LIKE 'fiche %'")
    hier = str(g.m.aujourdhui() - timedelta(days=1))
    alix.faire(f"{fiche}/changer", **{"c.nom": "Exemple", "c.prenom": "<Cam>", "le": str(g.m.aujourdhui()), "motif": "Usage"})
    page = alix.lire(fiche)
    assert "&lt;Cam&gt;" in page and "Historique" in page and "<Cam>" not in page
    r, avant = alix.demander("GET", f"{fiche}?au={hier}")
    assert r.status == 409 and "fiche" in avant  # it was not there yet
    assert "Revenir à aujourd" in alix.lire(f"{fiche}?au={g.m.aujourdhui()}")
    adresse = re.search(r'value="(adresses-[0-9a-f]{12})"', page)[1]
    alix.faire(f"{fiche}/lier", type="habite", vers=adresse, le=str(g.m.aujourdhui()))
    page = alix.lire(fiche)
    assert "3 rue des Essais" in page and "Habite" in page
    assert "&lt;Cam&gt;" in alix.lire(f"/fiches/{adresse}")
    lien = re.search(r'name="lien" value="([^"]+)"', page)[1]
    alix.faire(f"{fiche}/delier", lien=lien, le=str(g.m.aujourdhui()), motif="Déménagement")
    alix.faire(f"{fiche}/clore", le=str(g.m.aujourdhui()), motif="Départ")
    assert "close" in alix.lire(fiche)
    assert alix.envoyer(f"{fiche}/effacer", certain="oui")[0].status == 409  # too early, and nobody asked
    alix.faire(f"{fiche}/effacer", certain="oui", demande="oui")
    assert alix.demander("GET", fiche)[0].status == 409
    assert alix.demander("GET", "/fiches/personnes-000000000000")[0].status == 409
    assert alix.demander("GET", "/registres/chats")[0].status == 404
    assert "Rien n'a été modifié" in html.unescape(alix.lire("/journal"))


def test_a_number_and_a_list_are_read_as_typed():
    from app.saisie import champs_html, lire_saisie
    from app.serveur import Formulaire
    from modules.registres.champs import Champ, erreurs

    champs = (
        Champ("prix", "Prix", "nombre"),
        Champ("ok", "D'accord", "oui_non"),
        Champ("gens", "Gens", "liste", champs=({"code": "ne", "nom": "Né le", "type": "date"},)),
    )
    f = Formulaire(b"")
    f.champs = {"c.prix": ["1 234,50 €"], "c.ok": ["non"], "n.gens": ["3"], "c.gens.0.ne": ["2001-02-03"], "c.gens.2.ne": ["zut"]}
    s = lire_saisie(champs, f)
    assert s == {"prix": 1234.5, "ok": False, "gens": [{"ne": date(2001, 2, 3)}, {"ne": "zut"}]} and erreurs(champs, s)
    page = champs_html(champs, s)
    assert 'value="1234,5"' in page and page.count("<fieldset") == 2 and 'value="non" selected' in page
