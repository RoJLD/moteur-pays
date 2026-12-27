import re
import time
from types import SimpleNamespace

import pytest

from app.assistants import ECHOUE, FINI
from modules.assistants.acces import EXTERIEUR, LOCAL
from modules.assistants.modeles import Tour
from modules.reglement import Irregularite
from tests.test_app_serveur import essai  # noqa: F401
from tests.test_assistants import Scripte


@pytest.fixture
def ia(essai):  # noqa: F811
    """A trial group with a scripted model of this machine, and Claude. `dits` is what they will answer."""
    g, gens = essai
    x = SimpleNamespace(g=g, dits=[], recus=[], lieux=[])

    def choisir(regles, local=None):
        m = Scripte(lieu=LOCAL if local else EXTERIEUR)
        m.nom, m.tours, m.recus = local or "claude", x.dits, x.recus
        x.lieux.append(m.lieu)
        return m

    g.choisir_ia = choisir
    x.alix, x.noa, x.sacha, x.lou = gens
    x.ids = {nom: k for k, nom in g.m.noms().items()}
    x.alix.lire("/activites")
    x.alix.faire("/assistant/regles", local="petit", claude="oui")
    return x


def attendre(g, qui, numero):
    for _ in range(200):
        if (t := g.atelier_ia.lire(qui, numero)).finie:
            return t
        time.sleep(0.01)
    raise AssertionError("no answer")


def dit(x, **reponse):
    x.dits.append(Tour(reponse=reponse))


def test_a_question_goes_to_the_model_chosen_and_the_answer_to_one_person(ia):
    page = ia.noa.lire("/assistant")
    assert "part chez Anthropic" in page and "Une IA peut se tromper" in page and "petit, sur cet ordinateur" in page
    dit(
        ia, reponse="Il y a <b>12 345</b> communes.\n\n# Suite\n\n- un", citations=[{"source": "message", "extrait": "jamais lu"}]
    )
    lien = ia.noa.faire("/assistant", lieu="exterieur", question="Combien ?")
    t = attendre(ia.g, ia.ids["Noa"], int(lien.rsplit("/", 1)[1]))
    assert t.etat == FINI and ia.lieux[-1] == EXTERIEUR
    page = ia.noa.lire(lien)
    assert "&lt;b&gt;12 345" in page and "Chiffres à vérifier" in page and "Ces mots ne sont pas dans ce que l'IA a lu" in page
    assert "Écrit par une IA (claude" in page and page.count("<h1>") == 1
    assert ia.sacha.demander("GET", lien)[0].status == 409 and "Combien ?" not in ia.sacha.lire("/assistant")
    assert "Combien ?" not in str([e["contenu"] for e in ia.g.m.evenements()]) and "12 345" in ia.g.mes_donnees(ia.ids["Noa"])
    ia.noa.lire(lien)
    ia.noa.faire(f"{lien}/effacer")
    assert ia.noa.demander("GET", lien)[0].status == 409


def test_each_person_keeps_a_usual_one_that_opens_nothing_more(ia):
    g, noa = ia.g, ia.ids["Noa"]
    ia.noa.lire("/assistant")
    ia.noa.faire("/assistant/preference", lieu="exterieur")
    assert ia.noa.lire("/assistant").count('<option value="exterieur" selected>') == 3
    assert '<option value="exterieur" selected>' not in ia.sacha.lire("/assistant")
    code = next(k for k, p in g.etat.propositions.items() if not p.publiee)
    assert list(g.lieux_pour(code)) == [LOCAL]
    assert '"ia_habituelle": "exterieur"' in g.mes_donnees(noa)
    assert ia.noa.envoyer("/assistant/preference", lieu="ailleurs")[0].status == 409
    ia.alix.lire("/activites")
    ia.alix.faire("/assistant/regles", local="petit", claude="non")
    assert "Mon IA habituelle" not in ia.noa.lire("/assistant")
    g.m.effacer_compte(noa)
    assert g.m.ia_preferee(noa) == ""


def test_debates_and_names_never_go_outside(ia):
    g, noa = ia.g, ia.ids["Noa"]
    code = next(k for k, p in g.etat.propositions.items() if not p.publiee)
    assert list(g.lieux_pour(code)) == [LOCAL] and "Claude" not in ia.noa.lire(f"/assistant?sur={code}").split("Poser une question")[1].split("Faire rédiger")[0]  # fmt: skip
    avant = len(ia.recus)
    t = attendre(g, noa, g.interroger_ia(noa, EXTERIEUR, "Qu'en penser ?", code))
    assert t.etat == ECHOUE and "ne lit pas" in t.faute
    t = attendre(g, noa, g.interroger_ia(noa, EXTERIEUR, "Que faire pour lea@exemple.fr ?"))
    assert t.etat == ECHOUE and "adresse e-mail" in t.faute and len(ia.recus) == avant
    dit(ia, reponse="Oui", citations=[])
    assert attendre(g, noa, g.interroger_ia(noa, LOCAL, "Qu'en penser ?", code)).etat == FINI
    assert g.etat.propositions[code].texte.titre in ia.recus[-1]


def test_a_draft_is_taken_up_in_a_proposal(ia):
    dit(ia, titre="Bancs", articles=[{"numero": "1", "alineas": ["Un banc est posé."]}, {"numero": "2", "alineas": ["Il est en bois."]}], expose="Pour se reposer", citations=[])  # fmt: skip
    ia.noa.lire("/assistant")
    lien = ia.noa.faire("/assistant/projet", lieu="local", idee="Des bancs")
    numero = lien.rsplit("/", 1)[1]
    attendre(ia.g, ia.ids["Noa"], int(numero))
    assert "Reprendre dans une proposition" in ia.noa.lire(lien) and "ne cite aucune source" in ia.noa.lire(lien)
    page = ia.noa.lire(f"/propositions/nouvelle?ia={numero}")
    assert 'value="Bancs"' in page and "## Article 2" in page and "Préparé avec une IA (petit)" in page
    assert ia.sacha.demander("GET", f"/propositions/nouvelle?ia={numero}")[0].status == 409


def test_a_story_fills_in_a_form_that_the_person_sends(ia):
    g, lou = ia.g, ia.ids["Lou"]
    d = next((k for k, x in g.etat.demarches.items() if x.ouverte and any(c.type == "nombre" for c in x.demarche.champs)), None)
    champ = next(c for c in g.demarche(d).demarche.champs if c.type == "nombre")
    dit(ia, champs=[{"champ": champ.code, "extrait": "1 200 euros", "valeur": "1200"}])
    avant = len(g.mes_demandes(lou))
    ia.lou.lire(f"/assistant/demarches/{d}")
    lien = ia.lou.faire(f"/assistant/demarches/{d}", recit="Il nous faut 1 200 euros")
    numero = int(lien.rsplit("/", 1)[1])
    assert attendre(g, lou, numero).etat == FINI and ia.lieux[-1] == LOCAL
    page = ia.lou.lire(lien)
    assert "« 1 200 euros »" in page and "À remplir par vous" in page
    page = ia.lou.lire(f"/demarches/{d}?ia={numero}")
    assert 'value="1200"' in page and "Vérifiez-les une par une" in page and len(g.mes_demandes(lou)) == avant
    with pytest.raises(Irregularite, match="autre formulaire"):
        g.reponses_ia(lou, numero, "autre")


def test_whoever_examines_a_request_gets_points_and_leaves_a_trace(ia):
    g = ia.g
    code, demandeur = next((k, x) for k, x in g.etat.demandes.items() if x != ia.ids["Alix"])
    point = {"constat": "Une pièce manque", "source": "demande", "extrait": "Pièce manquante"}
    dit(ia, resume="Une demande", points=[point], questions=["Pour quand ?"])
    ia.alix.lire(f"/demandes/{code}")
    lien = ia.alix.faire(f"/assistant/demandes/{code}", question="")
    assert attendre(g, ia.ids["Alix"], int(lien.rsplit("/", 1)[1])).etat == FINI
    assert "La décision est la vôtre" in ia.alix.lire(lien)
    assert any("lue par une IA (petit)" in x["genre"] for x in g.m.acces(demandeur))
    assert not any(nom in ia.recus[-1] for nom in ("Noa", "Sacha", "Lou"))
    with pytest.raises(Irregularite):
        g.preparer_ia(demandeur, code)


def test_one_at_a_time_and_a_failure_stops_nothing(ia):
    g, noa = ia.g, ia.ids["Noa"]
    g.atelier_ia.fil = object()  # nobody works: everything waits
    n = g.interroger_ia(noa, LOCAL, "Un ?")
    with pytest.raises(Irregularite, match="déjà"):
        g.interroger_ia(noa, LOCAL, "Deux ?")
    page = ia.noa.lire(f"/assistant/{n}")
    assert f'data-suivre="/assistant/{n}/etat"' in page and "attend son tour" in ia.noa.lire(f"/assistant/{n}/etat")
    g.atelier_ia.oublier(noa)
    g.atelier_ia.fil = None
    t = attendre(g, noa, g.interroger_ia(noa, LOCAL, "Trois ?"))  # the script is empty: the model breaks
    assert t.etat == ECHOUE and "imprévu" in t.faute
    dit(ia, reponse="Oui", citations=[])
    assert attendre(g, noa, g.interroger_ia(noa, LOCAL, "Quatre ?")).etat == FINI


def test_only_organisers_settle_it_and_the_privacy_page_follows(ia):
    page = ia.noa.lire("/vie-privee")
    assert "partent chez Anthropic" in page and "Rien n'est envoyé ailleurs" not in page
    assert ia.noa.envoyer("/assistant/regles", local="", claude="non")[0].status == 409
    ia.alix.lire("/activites")
    ia.alix.faire("/assistant/regles", local="petit", claude="non")
    assert "Rien n'est envoyé ailleurs" in ia.noa.lire("/vie-privee") and "Anthropic" not in ia.noa.lire("/assistant")
    assert ia.noa.envoyer("/assistant", lieu="exterieur", question="Quoi ?")[0].status == 409
    ia.alix.lire("/activites")
    ia.alix.faire("/assistant/regles", local="", claude="non")
    assert ia.g.etat.ia is None and not re.search(r'href="/assistant"', ia.noa.lire("/"))
    assert "assistants.regles" in {e["genre"] for e in ia.g.m.evenements()}


def test_the_public_data_is_searched_without_an_ai(ia):
    page = ia.noa.lire("/assistant?mots=pension+de+r%C3%A9version")
    assert "ligne" in page and "réversion" in page and not ia.recus
