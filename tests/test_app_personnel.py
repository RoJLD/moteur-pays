from datetime import UTC, date, datetime, timedelta

import pytest

from app.groupe import Groupe
from app.magasin import Magasin
from app.personnel import donnees_de, mois_a_payer
from modules.agents.paie import lire_regles_paie
from modules.reglement import Irregularite
from tests.test_app_achats import propre
from tests.test_app_groupe import REGLES, Horloge, relire
from tests.test_app_serveur import essai  # noqa: F401

ASSO = "fr-association-non-cadre"
EMPLOYEUR = {"identite": "Les voisins, 1 rue d'Essai", "effectif_50": False, "taux_accidents": 0.0151}
SEPTEMBRE = date(2026, 9, 1)


def le(h, *jour):
    h.instant = datetime(*jour, 12, tzinfo=UTC)


@pytest.fixture
def equipe(tmp_path):
    """Ada organises and hires. Bob pays. Chloé is hired in September 2026. Dan is only a member."""
    h = Horloge()
    le(h, 2026, 9, 1)
    g = Groupe(Magasin(tmp_path / "groupe.db", h))
    ada = g.m.creer_compte("Ada")
    g.fonder("Les voisins", REGLES | {"comptabilite": "fr-association"}, ada)
    bob, chloe, dan = (g.accueillir(g.inviter(ada, ["membre"]), nom) for nom in ("Bob", "Chloé", "Dan"))
    g.donner_role(ada, bob, "tresorerie")
    g.ecrire_comptes(ada, "exercice", {"debut": date(2026, 1, 1), "fin": date(2026, 12, 31)})
    g.ouvrir_paie(ada, ASSO)
    g.regler_paie(ada, EMPLOYEUR)
    g.agir_personnel(ada, ASSO, "embauche", contrat())
    return g, h, (ada, bob, chloe, dan)


def contrat(**plus):
    v = {"nom": "Exemple Chloé", "compte": "Chloé", "emploi": "Animation", "debut": SEPTEMBRE, "jours": "lundi, mardi"}
    return v | {"salaire_base": 1000, "temps": 0.5} | plus


def bulletins(g, qui, code="contrat-1"):
    return g.personnel(qui, code).p.dossiers[code].bulletins


def test_from_hiring_to_the_books(equipe):
    g, h, (_, bob, chloe, _) = equipe
    le(h, 2026, 9, 30)
    assert any("Établir 1 paie" in t.texte for t in g.attentes(bob))
    mois, essais = g.essayer_la_paie(bob, {"variables": [{"contrat": "Exemple Chloé (contrat-1)", "primes": 100}]})
    assert mois == SEPTEMBRE and essais["contrat-1"]["brut"] == 110000 and bulletins(g, bob) == {}
    g.agir_personnel(bob, "", "paie", {"variables": [{"contrat": "Exemple Chloé (contrat-1)", "primes": 100, "taux": 2.5}]})
    b = bulletins(relire(g), chloe)[SEPTEMBRE]
    assert b["brut"] == 110000 and b["taux_personnel"] and b["net"] < 110000
    with pytest.raises(Irregularite, match="rien à faire"):
        g.agir_personnel(bob, "", "paie", {})
    mot = g.agir_personnel(bob, "", "comptes", {"certain": True})
    assert "attendent d'être payées" in mot and g.controler() == []
    du = sum(f.reste for f in g._charger_comptes().factures.values())
    assert du == b["cout"]
    with pytest.raises(Irregularite):
        g.agir_personnel(bob, "", "comptes", {"certain": True})  # only once
    assert not any("Chloé" in str(x) for x in g._charger_comptes().entrees)


def test_who_sees_a_contract(equipe):
    g, _, (ada, bob, chloe, dan) = equipe
    for qui in (ada, bob, chloe):
        assert g.personnel(qui, "contrat-1").contrat.emploi == "Animation"
    for objet in ("", "contrat-1", ASSO):
        with pytest.raises(Irregularite, match="Introuvable"):
            g.personnel(dan, objet)
    with pytest.raises(Irregularite):
        g.personnel(chloe, "contrat-2")
    assert "1000" in g.mes_donnees(chloe) and "Animation" not in g.mes_donnees(dan)
    assert "1000" not in str([x["contenu"] for x in g.m.evenements() if x["genre"] == "journal.ecrit"])


def test_nobody_changes_their_own_contract(equipe):
    g, _, (ada, _, chloe, _) = equipe
    g.donner_role(ada, chloe, "tresorerie")
    assert set(g.gestes_personnel(chloe, g.personnel(chloe, "contrat-1"))) == {"conge"}
    with pytest.raises(Irregularite):
        g.agir_personnel(chloe, "contrat-1", "changement", {"mois": SEPTEMBRE, "salaire_base": 5000})
    with pytest.raises(Irregularite, match="propres primes"):
        g.agir_personnel(chloe, "", "paie", {"variables": [{"contrat": "Exemple Chloé (contrat-1)", "primes": 900}]})
    assert "Ada" not in g.personnel(ada, ASSO).noms.values()  # nor hires themselves


def test_leave_is_earned_asked_for_and_granted_by_someone_else(equipe):
    g, h, (ada, _, chloe, _) = equipe
    demande = {"debut": date(2026, 11, 2), "fin": date(2026, 11, 3)}
    with pytest.raises(Irregularite, match="disponibles"):
        g.agir_personnel(chloe, "contrat-1", "conge", {"debut": date(2026, 9, 7), "fin": date(2026, 9, 8)})
    le(h, 2026, 11, 1)
    assert "2 jours" in g.agir_personnel(chloe, "contrat-1", "conge", demande)
    assert any("demande(s) de congé" in t.texte for t in g.attentes(ada))
    with pytest.raises(Irregularite):
        g.agir_personnel(chloe, "conge-1", "reponse", {"accorde": True})
    with pytest.raises(Irregularite, match="pourquoi"):
        g.agir_personnel(ada, "conge-1", "reponse", {"accorde": False})
    g.agir_personnel(ada, "conge-1", "reponse", {"accorde": True})
    assert any("Votre congé est accordé" in t.texte for t in g.attentes(chloe))


def test_a_file_is_erased_once_its_time_has_passed(equipe):
    g, h, (ada, *_) = equipe
    g.agir_personnel(ada, "contrat-1", "depart", {"fin": date(2026, 9, 15), "motif": "Fin de mission"})
    with pytest.raises(Irregularite):
        g.agir_personnel(ada, "contrat-1", "effacement", {"certain": True})
    le(h, 2031, 10, 1)
    assert any("Effacer 1 dossier" in t.texte for t in g.attentes(ada))
    g.agir_personnel(ada, "contrat-1", "effacement", {"certain": True})
    g = relire(g)
    assert g.controler() == [] and not g._personnel().contrats
    assert "Exemple Chloé" not in str([tuple(x) for x in g.m.base.execute("SELECT * FROM journaux")])


def test_altering_or_cutting_the_journal_shows(equipe):
    g, _, (ada, *_) = equipe
    g.m.base.execute("UPDATE journaux SET contenu = replace(contenu, '1000', '9000')")
    assert len(g.controler()) == 1
    with pytest.raises(Irregularite, match="hors de l'app"):
        g.personnel(ada)
    g.m.base.execute("DELETE FROM journaux")
    assert len(g.controler()) == 1


def test_what_is_refused_leaves_nothing(equipe):
    g, h, (ada, _, _, dan) = equipe
    avant = len(g.m.evenements())
    for qui, objet, acte, v in (
        (ada, ASSO, "embauche", contrat(jours="lundi et toujours")),
        (ada, ASSO, "embauche", contrat(salaire_base=100)),  # under the lowest wage
        (ada, ASSO, "embauche", contrat(cadre=True)),
        (ada, "contrat-1", "changement", {"mois": SEPTEMBRE, "salaire_base": 1000}),
        (ada, "contrat-1", "absence", {"debut": date(2026, 9, 9), "fin": date(2026, 9, 8)}),
        (dan, ASSO, "embauche", contrat()),
        (ada, "", "comptes", {"certain": True}),
    ):
        with pytest.raises(Irregularite):
            g.agir_personnel(qui, objet, acte, v)
    assert len(g.m.evenements()) == avant
    le(h, 2027, 1, 31)
    x = g.personnel(ada)
    assert mois_a_payer(x.p) == SEPTEMBRE


def test_only_pay_that_goes_with_the_group_is_offered(equipe):
    g, _, (ada, _, _, dan) = equipe
    assert g.paies_possibles() == {}  # a municipality says other things of itself as an employer
    with pytest.raises(Irregularite):
        g.ouvrir_paie(ada, "fr-commune-titulaire")
    with pytest.raises(Irregularite):
        g.ouvrir_biens(dan, "fr-association")
    assert set(g.biens_possibles()) == {"fr-association"}


def test_a_form_asks_what_the_rules_read_and_nothing_else():
    lues = donnees_de(lire_regles_paie(ASSO))
    assert {"salaire_base", "temps", "taux_accidents", "complementaire_agent"} <= set(lues)
    assert not {"pension", "enfant", "salaire_brut", "presence", "brut_salaire"} & set(lues)
    assert "enfants_a_charge" in donnees_de(lire_regles_paie("fr-commune-titulaire"))


def test_goods_from_the_first_day_to_the_last(equipe):
    g, h, (ada, bob, _, dan) = equipe
    g.ouvrir_biens(ada, "fr-association")
    entree = {
        "nom": "Ordinateur",
        "categorie": "Matériel informatique",
        "lieu": "Local",
        "valeur": 900,
        "depuis": date(2026, 9, 1),
    }
    g.agir_biens(ada, "", "entree", entree)
    g.agir_biens(
        ada, "", "entree", entree | {"nom": "Extincteur", "categorie": "Extincteurs", "valeur": 0, "depuis": date(2025, 10, 1)}
    )
    assert any("Vérification annuelle" in t.texte for t in g.attentes(ada)) and g.biens(dan).p.biens
    with pytest.raises(Irregularite):
        g.agir_biens(dan, "", "entree", entree)
    with pytest.raises(Irregularite, match="une fois en service"):
        g.agir_biens(ada, "", "entree", entree | {"depuis": date(2027, 1, 1)})
    g.agir_biens(ada, "bien-0002", "controle", {"controle": "Vérification annuelle", "resultat": "Bon"})
    assert not any("Vérification annuelle" in t.texte for t in g.attentes(ada))
    h.instant += timedelta(days=1)
    assert "Introuvables : Ordinateur" in g.agir_biens(ada, "", "inventaire", {"bien-0001": False, "bien-0002": True})
    assert "écriture" in g.agir_biens(bob, "", "amortissement", {"certain": True})
    with pytest.raises(Irregularite):
        g.agir_biens(bob, "", "amortissement", {"certain": True})  # nothing more to enter
    g.agir_biens(bob, "bien-0001", "sortie", {"motif": "Volé"})
    g = relire(g)
    assert g.controler() == [] and [b.code for b in g.biens(dan).p.presents(g.m.aujourdhui())] == ["bien-0002"]


def test_staff_and_goods_from_the_pages(essai):  # noqa: F811
    g, (alix, noa, sacha, lou) = essai
    assert "/personnel" in lou.lire("/") and 'href="/personnel"' not in sacha.lire("/")
    assert sacha.demander("GET", "/personnel/contrat-1")[0].status == 409
    page = lou.lire("/personnel/contrat-1")
    assert "1 560" in propre(page) and "Aucun gestionnaire de paie" in page and "Changer le contrat" not in page
    lien = f"/personnel/contrat-1/bulletins/{next(iter(bulletins(g, next(iter(g.m.noms()))))):%Y-%m}"
    page = lou.lire(lien)
    assert "Bulletin de paie" in page and "Net à payer" in page and page.count("<h1>") == 1
    assert lou.demander("GET", "/personnel/contrat-1/bulletins/2020-01")[0].status == 409
    assert "contrat-1 ouvert" not in lou.lire("/moi")
    alix.lire("/personnel/contrat-1")
    assert "contrat-1 ouvert" in lou.lire("/moi")
    alix.lire(f"/personnel/{ASSO}/embauche")
    champs = {
        "c.nom": "Exemple <i>Max</i>",
        "c.emploi": "Ménage",
        "c.debut": "2026-11-01",
        "c.jours": "samedi",
        "c.salaire_base": "500",
        "c.temps": "0,2",
    }
    assert alix.envoyer(f"/personnel/{ASSO}/embauche", **champs | {"c.jours": "noël"})[0].status == 409
    alix.faire(f"/personnel/{ASSO}/embauche", **champs)
    assert "&lt;i&gt;Max" in alix.lire("/personnel")
    alix.lire("/personnel/paie")
    r, page = alix.envoyer("/personnel/paie", simuler="oui", **{"n.variables": "1"})
    assert (
        r.status == 200
        and "Ce que seraient les bulletins" in page
        and "contrat-2" in g._personnel().a_payer(mois_a_payer(g._personnel()))[-1]
    )
    assert alix.demander("GET", "/personnel/rien")[0].status == 404
    assert "Four à pain" in noa.lire("/biens") and "Inscrire un bien" not in noa.lire("/biens")
    alix.lire("/biens/bien-0001/lieu")
    assert alix.faire("/biens/bien-0001/lieu", **{"c.lieu": "Cave"}) == "/biens/bien-0001" and "Cave" in noa.lire(
        "/biens/bien-0001"
    )
    assert "Payer des salariés" in alix.lire("/activites") and noa.demander("GET", "/activites")[0].status in (403, 409)
