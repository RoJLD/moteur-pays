"""No test calls a real model: scripted ones answer, and a small server stands for Ollama."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from modules.assistants.acces import EXTERIEUR, LOCAL, NATURES, PERSONNEL, PUBLIC, Lecture, Source, lire_regles_assistants
from modules.assistants.assistant import Assistant, chiffres_a_verifier, citer
from modules.assistants.commande import REGLES, lancer_assistant
from modules.assistants.modeles import Appel, Claude, Jetons, Local, Tour
from modules.assistants.offres import lire_offres, proposees, retenir
from modules.assistants.public import COMMANDES, calculer, chercher, lire, sources_publiques
from modules.demarches.dossier import lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite

R = lire_regles_assistants(REGLES)
SUBVENTION = "regles/demarches/exemple-subvention-association.toml"
DOSSIER = Source("demande", PERSONNEL, "Paul Martin demande 1 500 euros")


class Scripte:
    """A model that says what the test tells it to, and remembers what it was sent."""

    nom = "scripté"

    def __init__(self, *tours, lieu=LOCAL):
        self.tours, self.lieu, self.recus, self.fins = list(tours), lieu, [], []
        self.jetons = Jetons()

    def verifier(self, regles):
        pass

    def ouvrir(self, systeme, outils, schema):
        self.outils = outils
        return self

    def place(self):
        return 1_000_000

    def dire(self, texte):
        self.recus.append(texte)
        return self.tours.pop(0)

    def rendre(self, resultats, fin):
        self.recus += [r.texte for r in resultats]
        self.fins.append(fin)
        return self.tours.pop(0)


def cherche(outil, **valeurs):
    return Tour((Appel("1", outil, valeurs),))


def dit(**reponse):
    return Tour(reponse=reponse)


# --- Who reads what


@pytest.mark.parametrize("chemin", sorted((RACINE / "regles" / "assistants").glob("*.toml")), ids=lambda c: c.stem)
def test_every_rule_file_leaves_only_public_data_to_a_service_outside(chemin):
    assert lire_regles_assistants(chemin).exterieur == (PUBLIC,)


def test_no_rule_file_can_open_private_data_to_a_service_outside(tmp_path):
    f = tmp_path / "r.toml"
    f.write_text(REGLES.read_text(encoding="utf-8").replace('exterieur = ["public"]', 'exterieur = ["public", "etat"]'), "utf-8")
    with pytest.raises(ValueError, match="only reads public"):
        lire_regles_assistants(f)


@pytest.mark.parametrize("nature", NATURES)
def test_private_texts_reach_a_local_model_only(nature):
    source = Source("x", nature, "contenu")
    assert Lecture(R, LOCAL).ouvrir(source) == "contenu"
    if nature == PUBLIC:
        assert Lecture(R, EXTERIEUR).ouvrir(source) == "contenu"
    else:
        with pytest.raises(Irregularite, match="service extérieur"):
            Lecture(R, EXTERIEUR).ouvrir(source)


def test_nothing_is_sent_outside_when_one_text_is_private():
    regle = sources_publiques()[SUBVENTION]
    demarche = lire_demarche(RACINE / SUBVENTION)
    for action in (
        lambda a: a.repondre("Résume", [DOSSIER]),
        lambda a: a.rediger("Résume", [DOSSIER]),
        lambda a: a.preparer(regle, [DOSSIER]),
        lambda a: a.remplir(demarche, "Je m'appelle Paul"),
    ):
        m = Scripte(lieu=EXTERIEUR)
        with pytest.raises(Irregularite):
            action(Assistant(R, m))
        assert m.recus == []


@pytest.mark.parametrize(
    "texte", ["paul@exemple.fr", "06 12 34 56 78", "1 85 05 78 006 084 36", "FR76 3000 6000 0112 3456 7890 189"]
)
def test_a_message_that_names_someone_stays_inside(texte):
    m = Scripte(lieu=EXTERIEUR)
    with pytest.raises(Irregularite, match="IA locale"):
        Assistant(R, m).repondre(f"Que faire pour {texte} ?")
    assert m.recus == []
    Assistant(R, Scripte(dit(reponse="Rien", citations=[]))).repondre(f"Que faire pour {texte} ?")


def test_figures_of_a_budget_are_not_taken_for_a_person():
    Lecture(R, EXTERIEUR).message("Que donnent 1 500 000 000 euros en 2027, soit 0,05 point de PIB, et 3 200 000 emplois ?")


# --- Public data


def test_search_finds_the_rule_that_holds_the_words():
    assert chercher("subvention association recevabilité commission")[0].source == SUBVENTION
    assert chercher("???") == []


def test_only_public_folders_are_read():
    assert not [c for c in sources_publiques() if c.startswith(("donnees/", "tests/", "app/", "."))]
    for code in ("../secret.toml", "donnees/groupe.db", "/etc/passwd"):
        with pytest.raises(Irregularite, match="Aucune source"):
            lire(Lecture(R, LOCAL), code)


def test_a_long_file_is_read_in_parts():
    lecture = Lecture(R, EXTERIEUR)
    assert "[lignes 1 à" in lire(lecture, "packs/fr/regles/prestations.toml")
    with pytest.raises(Irregularite, match="lignes"):
        lire(lecture, SUBVENTION, 10_000)


def test_the_engine_calculates_and_refuses_what_is_not_an_option():
    lecture = Lecture(R, EXTERIEUR)
    assert "PIB" in calculer(lecture, "circuit", ["tva=-0.5"]) and "calcul circuit tva=-0.5" in lecture.lus
    for commande, options in (("ecran", []), ("reforme", ["../x.toml"]), ("reforme", ["/etc/passwd"]), ("menages", ["--help"])):
        with pytest.raises(Irregularite):
            calculer(lecture, commande, options)


def test_every_calculation_offered_exists():
    code = (RACINE / "lancer.py").read_text(encoding="utf-8")
    assert [c for c in COMMANDES if f'"{c}"' not in code] == []


# --- What is checked without a model


def test_a_quote_must_be_in_what_was_read():
    lecture = Lecture(R, LOCAL)
    lecture.noter("a", "Le délai est de\n  3 mois, sauf l’urgence")
    assert citer(lecture, "a", "délai est de 3 mois, sauf l'urgence").retrouvee
    assert citer(lecture, "a, ligne 4", "Le délai").retrouvee
    assert not citer(lecture, "a", "le délai est de 2 mois").retrouvee
    assert not citer(lecture, "b", "Le délai est de 3 mois").retrouvee
    assert not citer(lecture, "a", "").retrouvee


def test_a_figure_that_nothing_read_holds_is_pointed_out():
    lecture = Lecture(R, LOCAL)
    lecture.noter("a", "taux = 0.055\nmontant = 1_801.8\nplafond 12 500 euros")
    texte = "Le taux est de 5,5 %, pour 1802 euros et 12 500 de plafond, en 3 étapes. Cela coûte 47 millions"
    assert chiffres_a_verifier(texte, lecture) == ("47",)


# --- What the assistant does


def test_an_answer_searches_then_cites():
    m = Scripte(
        cherche("chercher", mots="subvention commission"),
        cherche("lire", source=SUBVENTION, ligne=1),
        dit(
            reponse="Le délai est de 3 mois.",
            citations=[{"source": SUBVENTION, "extrait": "delai = { mois = 3 }"}, {"source": SUBVENTION, "extrait": "delai = 4"}],
        ),
    )
    r = Assistant(R, m).repondre("Quel délai pour une subvention ?")
    assert [c.retrouvee for c in r.citations] == [True, False] and "scripté" in r.mention
    assert SUBVENTION in m.recus[1]


def test_a_wrong_call_is_said_to_the_model_and_the_search_ends():
    m = Scripte(cherche("lire", source="nulle/part"), cherche("effacer"), cherche("lire"), *[cherche("chercher", mots="tva")] * 6)
    with pytest.raises(Irregularite, match="sans conclure"):
        Assistant(R, m).repondre("Quoi ?")
    assert "Aucune source" in m.recus[1] and "Aucun outil" in m.recus[2] and "mal écrit" in m.recus[3]
    assert m.fins == [False] * (R.tours - 1) + [True]


def test_a_draft_reads_as_a_proposal():
    articles = [
        {"numero": "Article 1", "alineas": ["Les bus sont gratuits\nle dimanche."]},
        {"numero": "2", "alineas": ["Dès 2027."]},
    ]
    p = Assistant(R, Scripte(dit(titre="Bus gratuits", articles=articles, expose="Coût : 300 euros.", citations=[]))).rediger(
        "Des bus"
    )
    assert p.texte.articles == {"1": ("Les bus sont gratuits le dimanche.",), "2": ("Dès 2027.",)}
    assert p.chiffres_a_verifier == ("2027", "300")
    with pytest.raises(Irregularite, match="articles"):
        Assistant(R, Scripte(dit(titre="Vide", articles=[], expose="", citations=[]))).rediger("Des bus")


def test_a_form_only_keeps_what_the_person_said():
    def x(champ, valeur, extrait):
        return {"champ": champ, "valeur": valeur, "extrait": extrait}

    champs = [
        x("association", "Les Jardins", "l'association Les Jardins"),
        x("montant", "1 500,50", "1 500,50 euros"),
        x("objet", "voyage", "un projet"),
        x("debut", "2027-03-01", "le 2 avril"),
        x("inconnu", "1", "un projet"),
    ]
    m = Scripte(dit(champs=champs))
    r = Assistant(R, m).remplir(
        lire_demarche(RACINE / SUBVENTION), "Pour l'association Les Jardins, 1 500,50 euros pour un projet"
    )
    assert r.valeurs == {"association": "Les Jardins", "montant": 1500.5}
    assert set(r.ecartees) == {"objet", "debut"} and r.a_remplir == ("Objet", "Début du projet")
    assert m.outils == []


def test_preparing_a_request_gives_points_and_no_decision():
    point = {"constat": "Les comptes manquent", "source": SUBVENTION, "extrait": 'nom = "Comptes du dernier exercice"'}
    m = Scripte(dit(resume="Paul demande 1500 euros", points=[point], questions=["Où sont les comptes ?"]))
    p = Assistant(R, m).preparer(sources_publiques()[SUBVENTION], [DOSSIER])
    assert p.points[0].citation.retrouvee and p.chiffres_a_verifier == () and p.questions
    assert not {"decision", "sens", "avis"} & set(vars(p)) and m.outils == []


# --- The local model


@pytest.fixture
def ollama():
    """What Ollama answers, as documented, with one of its cloud models listed."""
    recus, reponses = [], []

    class Porte(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _rendre(self, x, code=200):
            corps = json.dumps(x).encode()
            self.send_response(code)
            if code == 302:
                self.send_header("Location", "http://127.0.0.1:1/")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def do_GET(self):
            self._rendre({"models": [{"name": "petit:latest"}, {"name": "gros", "remote_host": "https://ollama.com"}]})

        def do_POST(self):
            recus.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            x = reponses.pop(0)
            self._rendre(*x) if isinstance(x, tuple) else self._rendre(
                {"message": {"role": "assistant"} | x, "done_reason": "stop", "prompt_eval_count": 10, "eval_count": 2}
            )

    s = HTTPServer(("127.0.0.1", 0), Porte)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield SimpleNamespace(adresse=f"http://127.0.0.1:{s.server_port}", recus=recus, reponses=reponses)
    s.shutdown()
    s.server_close()


def test_a_local_model_searches_then_answers_in_the_format(ollama, monkeypatch):
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")  # a proxy would take the text elsewhere
    ollama.reponses += [
        {"content": "", "tool_calls": [{"function": {"name": "chercher", "arguments": {"mots": "tva"}}}]},
        {"content": "C'est bon"},
        {"content": json.dumps({"reponse": "Oui", "citations": []})},
    ]
    r = Assistant(R, Local("petit", ollama.adresse)).repondre("La TVA ?")
    assert r.texte == "Oui" and r.lieu == LOCAL and r.jetons == Jetons(30, 6)
    assert ["tools" in x for x in ollama.recus] == [True, True, False] and "format" in ollama.recus[2]
    assert ollama.recus[1]["messages"][-1]["role"] == "tool"


def test_a_local_model_must_really_be_local(ollama):
    for modele, adresse, dit_ in (
        ("gros", ollama.adresse, "tourne chez Ollama"),
        ("absent", ollama.adresse, "pas installé"),
        ("petit", "http://ia.exemple.fr:11434", "pas une machine"),
        ("petit", "http://127.0.0.1@ia.exemple.fr", "pas une machine"),
        ("petit", "http://127.0.0.1:1", "Aucun modèle local"),
    ):
        with pytest.raises(Irregularite, match=dit_):
            Assistant(R, Local(modele, adresse))


def test_a_local_model_that_redirects_or_overflows_is_refused(ollama):
    a = Assistant(R, Local("petit", ollama.adresse, contexte=8_000))
    ollama.reponses.append(({}, 302))
    with pytest.raises(Irregularite, match="pas pu répondre"):
        a.repondre("La TVA ?")
    with pytest.raises(Irregularite, match="trop long"):
        a.preparer(sources_publiques()[SUBVENTION], [Source("demande", PERSONNEL, "mot " * 5_000)])
    assert len(ollama.recus) == 1


# --- The AIs a group offers

IA_LOCALE = {"code": "maison", "nom": "IA locale", "lieu": LOCAL, "modele": "petit"}
IA_CLAUDE = {"code": "claude", "nom": "Claude", "lieu": EXTERIEUR}


def test_each_person_picks_among_what_the_group_offers():
    offres = lire_offres([IA_CLAUDE, IA_LOCALE])
    assert [x.code for x in proposees(R, offres)] == ["claude", "maison"]
    assert retenir(R, offres, preference="claude").code == "claude"
    assert retenir(R, offres, preference="maison").code == "maison"
    assert retenir(R, offres).code == retenir(R, offres, preference="retirée").code == "maison"


@pytest.mark.parametrize("nature", sorted(set(NATURES) - {PUBLIC}))
def test_a_private_task_never_goes_outside_whatever_the_preference(nature):
    offres = lire_offres([IA_CLAUDE, IA_LOCALE])
    assert [x.code for x in proposees(R, offres, [PUBLIC, nature])] == ["maison"]
    assert retenir(R, offres, [PUBLIC, nature], "claude").code == "maison"
    with pytest.raises(Irregularite, match="aucune IA locale"):
        retenir(R, offres[:1], [PUBLIC, nature], "claude")


def test_nothing_goes_outside_without_a_choice():
    with pytest.raises(Irregularite, match="Choisissez"):
        retenir(R, lire_offres([IA_CLAUDE]), preference="maison")
    with pytest.raises(Irregularite, match="ne propose aucune IA"):
        retenir(R, ())


def test_an_offer_opens_its_model(ollama):
    offre = lire_offres([IA_LOCALE | {"adresse": ollama.adresse}])[0]
    assert offre.ouvrir(R).nom == "petit"
    with pytest.raises(Irregularite, match="tourne chez Ollama"):
        lire_offres([IA_LOCALE | {"adresse": ollama.adresse, "modele": "gros"}])[0].ouvrir(R)


@pytest.mark.parametrize(
    "faute", [{"lieu": "ailleurs"}, {"modele": ""}, {"nom": " "}, {"cle": "secret"}, {"lieu": EXTERIEUR, "adresse": "http://x"}]
)
def test_a_wrong_setting_is_refused(faute):
    with pytest.raises(ValueError):
        lire_offres([IA_LOCALE | faute])


# --- Claude


class FauxClient:
    def __init__(self, *reponses):
        self.reponses, self.recus = list(reponses), []
        self.beta = SimpleNamespace(messages=self)

    def create(self, **k):
        self.recus.append(k | {"messages": list(k["messages"])})
        arret, *blocs = self.reponses.pop(0)
        usage = SimpleNamespace(input_tokens=5, output_tokens=1, cache_read_input_tokens=None, cache_creation_input_tokens=None)
        return SimpleNamespace(stop_reason=arret, content=blocs, usage=usage)


def test_claude_searches_then_answers():
    pytest.importorskip("anthropic")
    appel = SimpleNamespace(type="tool_use", id="t1", name="chercher", input={"mots": "tva"})
    texte = SimpleNamespace(type="text", text=json.dumps({"reponse": "Oui", "citations": []}))
    client = FauxClient(("tool_use", appel), ("end_turn", texte))
    r = Assistant(R, Claude(client=client)).repondre("La TVA ?")
    assert r.texte == "Oui" and r.lieu == EXTERIEUR and r.jetons == Jetons(10, 2)
    assert client.recus[1]["messages"][2]["content"][0]["tool_use_id"] == "t1"
    for arret, dit_ in (("refusal", "refuse"), ("max_tokens", "trop longue"), ("schema_enforcement_failed", "pas terminé")):
        with pytest.raises(Irregularite, match=dit_):
            Assistant(R, Claude(client=FauxClient((arret,)))).repondre("La TVA ?")


def test_the_command_searches_without_any_model(capsys):
    assert lancer_assistant(["chercher", "subvention", "recevabilité"]) == 0 and SUBVENTION in capsys.readouterr().out
    assert lancer_assistant([]) == 2
