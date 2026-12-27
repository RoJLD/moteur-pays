from datetime import timedelta

import pytest

from app.demandes import INSTRUIRE
from app.sante import CONSULTER, DEPOSER, PATIENT
from modules.reglement import Irregularite
from tests.test_app_groupe import monde  # noqa: F401
from tests.test_app_serveur import essai  # noqa: F401

CARTE = "exemple-carte-de-transport"


@pytest.fixture
def cas(essai):  # noqa: F811
    g, gens = essai
    ids = {nom: k for k, nom in g.m.noms().items()}
    carte = next(k for k, x in g.etat.demandes.items() if g._dossier(k).demarche.nom.startswith("Carte"))
    return g, dict(zip(("Alix", "Noa", "Sacha", "Lou"), gens, strict=True)), ids, carte


# --- Requests that read the registers


def test_a_member_has_the_form_filled_in_from_their_own_record(cas):
    g, gens, ids, _ = cas
    gens["Lou"].lire(f"/demarches/{CARTE}")
    reponse, page = gens["Lou"].envoyer(f"/demarches/{CARTE}/remplir")
    assert reponse.status == 200 and 'value="8 quai des Essais"' in page and 'value="Ville-Modèle"' in page
    # Sacha has no address in the registers: nothing is invented. An account tied to no record gets nothing at all.
    assert "voie" not in g.remplir_demande(ids["Sacha"], CARTE)
    inconnu = g.accueillir(g.inviter(ids["Alix"], ["membre"]), "Exemple Lou")
    with pytest.raises(Irregularite, match="ne sait rien"):
        g.remplir_demande(inconnu, CARTE)


def test_whoever_examines_reads_what_the_rule_says_and_the_person_sees_it(cas):
    g, gens, ids, carte = cas
    assert "Lire dans les registres" in gens["Alix"].lire(f"/demandes/{carte}")
    page = gens["Alix"].envoyer(f"/demandes/{carte}/registres", lecture="domicile")[1]
    assert page.count("8 quai des Essais") == 2 and "n'est gardée nulle part" in page
    page = gens["Alix"].envoyer(f"/demandes/{carte}/registres", lecture="soixante_ans")[1]
    assert "<b>Non.</b>" in page and "1988" not in page
    page = gens["Lou"].lire("/echanges")
    assert "Numéro et voie, Ville" in page and "Vous-même" in page and "1988" not in page
    assert any("registres lus" in x["genre"] for x in g.m.acces(ids["Lou"]))
    assert "8 quai" not in str(g.m.journal("echanges.registres")) + str([x["contenu"] for x in g.m.evenements()])
    assert "Rien pour l" in gens["Noa"].lire("/echanges")


def test_no_right_no_rule_no_reading_and_the_refusal_stays(cas):
    g, gens, ids, carte = cas
    avant = len(g.m.journal("echanges.registres")[0])
    with pytest.raises(Irregularite):
        g.lire_registres(ids["Noa"], carte, "domicile")
    with pytest.raises(Irregularite, match="Aucune règle"):
        g.lire_registres(ids["Alix"], carte, "tout")
    autre = next(k for k, x in g.etat.demandes.items() if x == ids["Sacha"])
    assert "Lire dans les registres" not in gens["Alix"].lire(f"/demandes/{autre}")
    with pytest.raises(Irregularite, match="ne donne pas droit"):
        g.lire_registres(ids["Alix"], autre, "domicile")
    assert g.m.journal("echanges.registres")[0][-1]["genre"] == "refus" and len(g.m.journal("echanges.registres")[0]) == avant + 1
    assert g.controler() == []


def test_a_reported_reading_is_answered_by_someone_else(cas):
    g, gens, ids, _ = cas
    code = g.lectures_sur(ids["Lou"])[0]["code"]
    gens["Lou"].lire("/echanges")
    gens["Lou"].faire("/echanges/signaler", code=code, motif="Pourquoi mon âge ?")
    with pytest.raises(Irregularite, match="ne vous concerne pas"):
        g.signaler_lecture(ids["Noa"], code, "Et moi ?")
    assert "c&#x27;est votre lecture" in gens["Alix"].lire("/echanges") or "c'est votre lecture" in gens["Alix"].lire("/echanges")
    with pytest.raises(Irregularite, match="autre que son auteur"):
        g.repondre_lecture(ids["Alix"], code, "Tout va bien")
    role = next(k for k, x in g.etat.droits.roles.items() if INSTRUIRE in x["droits"])
    eve = g.accueillir(g.inviter(ids["Alix"], [role]), "Eve")
    assert any("Examiner 1 lecture" in x.texte for x in g.attentes(eve))
    g.repondre_lecture(eve, code, "Le tarif dépend de l'âge")
    assert "Le tarif dépend" in gens["Lou"].lire("/echanges") and not g.lectures_a_examiner(eve) and not g.ecarts_echanges()
    assert g.controler() == []


def test_lines_go_after_their_time_and_a_changed_log_shows(cas):
    g, _, ids, _ = cas
    maintenant = g.m.maintenant
    g.m.maintenant = lambda: maintenant() + timedelta(days=400)
    g.purger_echanges()
    assert g.lectures_sur(ids["Lou"]) == [] and g.controler() == []
    g.m.base.execute("DELETE FROM journaux WHERE nom = 'echanges.registres' AND rang > 1")
    assert any("journal des lectures" in x for x in g.controler())


def test_a_group_ties_them_only_with_rules_that_fit_its_registers(monde):  # noqa: F811
    g, _, (ada, bob, *_) = monde
    if not g.echanges_possibles():
        with pytest.raises(Irregularite):
            g.ouvrir_echanges(ada, "exemple-demandes-association")
        return
    [code] = g.echanges_possibles()
    with pytest.raises(Irregularite):
        g.ouvrir_echanges(bob, code)
    g.ouvrir_echanges(ada, code)
    assert g.etat.echanges and g.controler() == []


# --- The health record of the trial


def test_the_patient_decides_and_sees_every_reading(cas):
    g, gens, ids, _ = cas
    lou, sacha, noa = ids["Lou"], ids["Sacha"], ids["Noa"]
    page = gens["Lou"].lire("/sante")
    assert "inventée" in page and "Ne tapez aucune vraie information" in page and "En urgence : Personne inconsciente" in page
    # The doctor treats Lou, and reads all. The pharmacist needs a yes, and never gets the results of tests.
    assert len(g.agir_sante(sacha, CONSULTER, lou, {})) == 2
    with pytest.raises(Irregularite, match="accord"):
        g.agir_sante(noa, CONSULTER, lou, {})
    assert [x.type for x in g.agir_sante(noa, CONSULTER, lou, {"accord": True})] == ["ordonnance"]
    g.agir_sante(lou, PATIENT["masquer"], None, {"document": next(iter(g.chevet(lou).documents(False)))})
    assert g.agir_sante(noa, CONSULTER, lou, {"accord": True}) == []
    g.agir_sante(lou, PATIENT["bloquer"], None, {"pro": "Noa"})
    with pytest.raises(Irregularite, match="bloqué"):
        g.agir_sante(noa, CONSULTER, lou, {"accord": True})
    g.agir_sante(lou, PATIENT["debloquer"], None, {"pro": "Noa"})
    g.agir_sante(lou, PATIENT["urgence"], None, {"permise": False})
    with pytest.raises(Irregularite, match="refusé"):
        g.agir_sante(noa, CONSULTER, lou, {"urgence": "Vite"})
    assert len(gens["Lou"].lire("/sante").split("Qui a lu")[1].split("<li>")) > 4


def test_the_pages_of_a_professional(cas):
    _, gens, ids, _ = cas
    lien = f"/sante/{ids['Lou']}"
    assert "Tout va bien" not in gens["Sacha"].lire(lien)
    gens["Sacha"].lire(f"{lien}/lire")
    page = gens["Sacha"].envoyer(f"{lien}/lire")[1]
    assert "Tout va bien" in page and "Documents que vous pouvez lire" in page
    gens["Sacha"].faire(f"{lien}/ajouter", **{"c.type": "Vaccination", "c.texte": "Vaccin inventé"})
    assert "Vaccin inventé" in gens["Lou"].lire("/sante")
    assert gens["Lou"].demander("GET", lien)[0].status == 409 and gens["Alix"].demander("GET", lien)[0].status == 409
    assert gens["Lou"].demander("GET", "/sante/moi/rien")[0].status == 409
    gens["Lou"].lire("/sante/moi/masquer")
    assert gens["Lou"].envoyer("/sante/moi/masquer", **{"c.document": ""})[0].status == 409


def test_an_urgent_reading_is_looked_into_without_what_was_read(cas):
    g, gens, ids, _ = cas
    page = gens["Alix"].lire("/sante")
    assert "Lue en urgence" in page and "Sirop" not in page
    [x] = g.sante_a_examiner(ids["Alix"])
    assert g.sante_a_examiner(ids["Noa"]) == []
    gens["Alix"].faire("/sante/repondre", code=x["code"], motif="La pharmacie a confirmé")
    assert g.sante_a_examiner(ids["Alix"]) == []


def test_no_real_group_can_hold_health_records(monde):  # noqa: F811
    g, _, (ada, *_) = monde
    with pytest.raises(Irregularite, match="que dans l'essai"):
        g.chevet(ada)
    assert g.sante is None and g.mon_dossier_sante(ada) is None and DEPOSER.champs
