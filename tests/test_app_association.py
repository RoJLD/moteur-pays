import json
from datetime import date, timedelta

import pytest

from app.association import ACTES, tarifs
from app.groupe import Groupe
from app.magasin import Magasin
from modules.institution.fabrique import PIECES
from modules.reglement import Irregularite
from tests.test_app_groupe import REGLES, Horloge, relire
from tests.test_app_serveur import essai  # noqa: F401

BANQUE = "512 Banque"
PLEIN = "Plein tarif"


def plein(g, qui):
    return next(x for x in tarifs(g.atelier(qui)) if x.startswith(PLEIN))


def personne(prenom, **plus):
    return {"nom": "Exemple", "prenom": prenom, "naissance": date(1985, 5, 2)} | plus


@pytest.fixture
def asso(tmp_path):
    """Ada presides, Bob keeps the money, Chloé the members; Dan only has an account."""
    h = Horloge()
    g = Groupe(Magasin(tmp_path / "groupe.db", h))
    ada = g.m.creer_compte("Ada")
    g.fonder("Les voisins", REGLES | {"registres": "fr-association", "association": "exemple-fr-statuts"}, ada)
    bob, chloe, dan = (g.accueillir(g.inviter(ada, ["membre"]), n) for n in ("Bob", "Chloé", "Dan"))
    postes = (("Présidence", "Ada"), ("Trésorerie", "Bob"), ("Secrétariat", "Chloé"))
    bureau = [{"b_fonction": f, "a_tarif": plein(g, ada), "a_compte": p} | personne(p) for f, p in postes]
    an = g.m.aujourdhui().replace(month=1, day=1)
    debut = {"nom": "Les voisins", "a_debut": an, "a_fin": an.replace(month=12, day=31), "bureau": bureau}
    with pytest.raises(Irregularite):
        g.agir(dan, "fondation", debut)
    g.agir(ada, "fondation", debut)
    return g, h, (ada, bob, chloe, dan)


def test_statutes_go_with_their_registers_and_most_groups_have_none(tmp_path):
    g = Groupe(Magasin(tmp_path / "g.db", Horloge()))
    ada = g.m.creer_compte("Ada")
    with pytest.raises(Irregularite, match="autre choix"):
        g.fonder("Les voisins", REGLES | {"association": "exemple-fr-statuts"}, ada)
    g.fonder("Les voisins", REGLES | {"association": ""}, ada)
    with pytest.raises(Irregularite, match="pas été créé comme une association"):
        g.association(ada)
    assert g.controler() == []


def test_every_act_is_one_that_some_statutes_give():
    assert {f.droit for f in ACTES.values()} - {None} <= {x for statuts, _ in PIECES.values() for x in statuts.GESTES}


def test_an_office_gives_the_right_and_a_role_in_the_group_does_not(asso):
    g, _, (ada, bob, chloe, dan) = asso
    assert "encaissement" in g.actes_possibles(bob) and "encaissement" not in g.actes_possibles(ada)
    assert g.actes_possibles(dan) == {} and not g.tient_l_association(dan)
    lou = personne("Lou", a_tarif=plein(g, chloe), a_compte="Dan")
    with pytest.raises(Irregularite, match="ne permet pas de tenir la liste"):
        g.agir(bob, "adhesion", lou)
    g.agir(chloe, "adhesion", lou)
    assert g.membre_de(dan) in g.association(dan).membres(g.m.aujourdhui())
    due = next(x for x in g.atelier(bob).dues() if "Lou" in x)
    g.agir(bob, "encaissement", {"appel": due, "jour": g.m.aujourdhui(), "par": BANQUE, "piece": "Remise 1"})
    h = relire(g)
    assert h.association(dan).a_jour(h.membre_de(dan), h.m.aujourdhui()) and h.controler() == []
    assert h.comptes(ada).solde("512") == 4000  # the same books as those of the group
    texte = str([dict(x) for x in g.m._lire("SELECT * FROM evenements")])
    assert "Lou" not in texte and "Exemple Bob" not in texte and "1985-05-02" not in texte


def test_nobody_ties_their_own_account(asso):
    g, _, (_, bob, chloe, _) = asso
    g.agir(chloe, "lien", {"membre": "Exemple Bob"})
    assert g.membre_de(bob) is None and g.actes_possibles(bob) == {}
    assert "Dan" in g.atelier(chloe).comptes() and "Chloé" not in g.atelier(chloe).comptes()
    with pytest.raises(Irregularite, match="votre propre compte"):
        g.agir(chloe, "lien", {"membre": "Exemple Chloé"})
    with pytest.raises(Irregularite, match="Son compte"):
        g.agir(chloe, "lien", {"membre": "Exemple Bob", "a_compte": "Ada"})
    assert g.controler() == []


def test_a_payment_of_december_written_in_january_stays_in_december(asso):
    g, h, (_, bob, chloe, _) = asso
    h.instant += timedelta(days=360)
    g.agir(chloe, "adhesion", personne("Lou", a_tarif=plein(g, chloe)))
    don = {"montant": 12.5, "donateur": "Exemple Lou", "par": BANQUE, "piece": "Virement"}
    g.agir(bob, "don", don | {"jour": date(2027, 12, 31)})
    with pytest.raises(Irregularite):
        g.agir(bob, "don", don | {"jour": g.m.aujourdhui() + timedelta(days=1)})
    c = relire(g).comptes(bob)
    assert g.m.aujourdhui().year == 2028 and c.resultat(2027) == 1250


def test_what_is_refused_leaves_nothing(asso):
    g, _, (_, bob, chloe, _) = asso
    avant = g._tetes()
    due = g.atelier(bob).dues()[0]
    with pytest.raises(Irregularite, match="Il reste"):
        g.agir(bob, "encaissement", {"appel": due, "jour": g.m.aujourdhui(), "montant": 500, "par": BANQUE, "piece": "R"})
    with pytest.raises(Irregularite, match="Peut-être déjà inscrit : Exemple Bob"):
        g.agir(chloe, "adhesion", personne("Bob", a_tarif=plein(g, chloe)))
    assert g._tetes() == avant and g.controler() == []


def test_leaving_ends_the_office_and_goes_through_the_association(asso):
    g, h, (ada, bob, chloe, _) = asso
    membre = g.membre_de(bob)
    with pytest.raises(Irregularite, match="depuis l'association"):
        g.ecrire_registre(ada, lambda r, jour, par: r.clore(jour, membre, par, "Parti"))
    g.agir(chloe, "depart", {"membre": "Exemple Bob", "motif": "Déménage"})
    assert g.membre_de(bob) is None and g.actes_possibles(bob) == {}
    assert any("vacante : Trésorerie" in t.texte for t in g.attentes(ada))
    h.instant += timedelta(days=1)
    g.agir(chloe, "effacement", {"fiche": "Exemple Bob", "demande": True})
    assert g.nom_membre(g.association(ada), membre) == "Fiche effacée" and relire(g).controler() == []
    assert json.loads(g.mes_donnees(bob))["association"]["fiche"] == []


def test_altering_or_cutting_the_journal_shows(asso):
    g, _, (ada, *_) = asso
    g.m.base.execute("DELETE FROM association_journal WHERE rang = (SELECT max(rang) FROM association_journal)")
    g.m.base.commit()
    h = relire(g)
    assert any("L'association a été modifiée" in x for x in h.controler())
    with pytest.raises(Irregularite, match="modifiée hors de l'app"):
        h.association(ada)
    g.m.base.execute("DELETE FROM association_journal")
    g.m.base.commit()
    assert relire(g).controler() == ["Le journal de l'association manque"]


def test_the_meeting_decides_and_what_it_decides_applies(essai):  # noqa: F811
    g, (alix, noa, _, lou) = essai
    comptes = list(g.etat.relies)
    (code,) = g.association(comptes[0]).reunions
    base = f"/association/assemblees/{code}"
    assert "Four partagé" in lou.lire(base) and '/seance"' not in lou.lire(base)
    assert "Convocation à l'assemblée" in lou.lire(base + "/convocation.md")
    assert alix.demander("GET", base + "/seance")[0].status == 409  # not yet
    due = next(x for x in g.atelier(comptes[1]).dues() if "Sacha" in x)
    g.agir(comptes[1], "encaissement", {"appel": due, "jour": g.m.aujourdhui(), "par": BANQUE, "piece": "Remise 9"})
    jour = g.m.aujourdhui() + timedelta(days=22)
    g.m.aujourdhui = lambda: jour
    a = g.association(comptes[0])
    pa, pn, ps, pl = (g.membre_de(c) for c in comptes)
    assert noa.demander("GET", base + "/seance")[0].status == 409
    assert "Exemple Lou" not in alix.lire(base + "/seance").split("Personnes présentes")[1].split("Pouvoir")[0]  # has not paid

    presences = {"present": [pa, pn], "president": pa, "secretaire": ps}
    pouvoir = {"n.pouvoirs": "1", "c.pouvoirs.0.absent": "Exemple Sacha", "c.pouvoirs.0.porteur": "Exemple Noa"}
    assert "doit être présente" in alix.envoyer(base + "/seance", **presences | {"president": ps}, vers="votes")[1]
    page = alix.envoyer(base + "/seance", **presences | pouvoir, vers="votes")[1]
    assert "3 membres présents ou représentés" in page
    p = {x["genre"]: x["code"] for x in a.reunions[code].points}
    r, v = p["resolution"], p["election"]
    votes = presences | pouvoir | {
        f"r.{p['tarifs']}": "pour", f"r.{r}": "pour", f"n.x-{r}": "1", f"c.x-{r}.0.membre": "Exemple Sacha", f"c.x-{r}.0.vote": "contre",
        f"v.{v}.1.{pl}": "1", f"v.{v}.1.{ps}": "1", f"v.{v}.1.blancs": "1",
    }  # fmt: skip
    trop = votes | {f"v.{v}.1.blancs": "9"}
    assert "plus de bulletins que de votants" in alix.envoyer(base + "/seance", **trop, vers="relire")[1]
    page = alix.envoyer(base + "/seance", **votes, vers="relire")[1]
    assert "Indiquez les voix du tour suivant" in page and "Voix, tour 2" in page
    votes |= {f"v.{v}.2.{pl}": "1", f"v.{v}.2.{ps}": "1", f"v.{v}.2.blancs": ""}
    page = alix.envoyer(base + "/seance", **votes, vers="relire")[1]
    assert "l&#x27;emporte selon" in page and f'name="d.{v}"' in page
    votes |= {f"d.{v}": pl}
    page = alix.envoyer(base + "/seance", **votes, vers="relire")[1]
    assert "Enregistrer et appliquer" in page and "Exemple Alix" in page and pa not in page.split("<main")[1].split("<form")[0]
    assert a.reunions[code].pv is None  # nothing is kept before the last page
    assert alix.envoyer(base + "/seance", **votes, vers="enregistrer")[0].status == 303
    assert "Cotisations fixées" in alix.lire("/association")
    a = g.association(comptes[0])
    assert a.tarif("plein", date(jour.year + 1, 9, 1)) == 4500 and {m.personne for m in a.bureau(jour)} == {pa, pn, ps, pl}
    assert "adhesion" in g.actes_possibles(comptes[3]) and g.controler() == []
    assert "Procès-verbal" in lou.lire(base) and "Exemple Sacha à Exemple Noa" in lou.lire(base + "/proces-verbal.md")
    assert any("procès-verbal" in x.texte for x in g.avis_de(comptes[3])[0])


def test_without_a_quorum_a_second_meeting_can_decide(asso):
    from app.serveur import Formulaire

    g, h, (ada, bob, _, _) = asso
    for due in g.atelier(bob).dues():
        g.agir(bob, "encaissement", {"appel": due, "jour": g.m.aujourdhui(), "par": BANQUE, "piece": due[:7]})
    resolution = {
        "objet": "Un banc",
        "texte": "Un banc est posé.",
        "vote": next(iter(ACTES["assemblee"].champs(g.atelier(ada))[-2].champs[-1].choix)),
    }
    jour = g.m.aujourdhui() + timedelta(days=16)
    with pytest.raises(Irregularite, match="trop tard"):
        g.agir(ada, "assemblee", {"seance": g.m.aujourdhui() + timedelta(days=2), "resolutions": [resolution]})
    with pytest.raises(Irregularite, match="au moins un point"):
        g.agir(ada, "assemblee", {"seance": jour})
    g.agir(ada, "assemblee", {"seance": jour, "resolutions": [resolution]})
    h.instant += timedelta(days=16)
    f = Formulaire(b"")
    f.champs = {"present": [g.membre_de(ada)], "president": [g.membre_de(ada)]}
    code = f"AG-{jour}"
    assert g.conclure_assemblee(ada, g.tenue(ada, code, f)) == []
    seconde = jour + timedelta(days=16)
    g.agir(ada, "assemblee", {"seance": seconde, "apres": f"{jour:%d/%m/%Y}", "resolutions": [resolution]})
    h.instant += timedelta(days=16)
    f.champs |= {"r.p1": ["pour"]}
    assert g.conclure_assemblee(ada, g.tenue(ada, f"AG-{seconde}", f)) == ["Résolution adoptée"]
    assert relire(g).controler() == []


def test_the_pages_show_each_person_what_is_theirs(essai):  # noqa: F811
    _, (alix, noa, sacha, lou) = essai
    page = lou.lire("/association")
    assert "Votre adhésion" in page and "Il reste 40,00" in page and "À faire" not in page
    assert lou.demander("GET", "/association/membres")[0].status == 403
    page = noa.lire("/association/membres")
    assert "Exemple Lou" in page and "4 membres" in page
    fiche = noa.lire("/association/membres/" + page.split("/association/membres/")[1][:22])
    assert "Cotisations" in fiche
    for x in ACTES:
        for n in (alix, noa, sacha):
            assert n.demander("GET", f"/association/{x}")[0].status in (200, 409)
    champs = {"c.jour": "2020-01-01", "c.montant": "abc", "c.par": BANQUE, "c.piece": "V"}
    r, page = noa.envoyer("/association/don", **champs)
    assert r.status == 409 and "abc" in page
    assert "Une ligne est ajoutée" in alix.envoyer("/association/assemblee", ajouter="resolutions")[1]
    assert lou.envoyer("/association/adhesion")[0].status == 409
