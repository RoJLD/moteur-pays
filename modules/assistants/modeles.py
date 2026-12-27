"""The models an assistant can talk to: Claude, a service outside, or any model that Ollama runs on the institution's machines.

A conversation only grows: what the person and the tools say goes in, calls to tools or a final JSON answer come out.
"""

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from modules.assistants.acces import EXTERIEUR, LOCAL, ReglesAssistants
from modules.reglement import Irregularite

CLAUDE = "claude-opus-5-6"
OLLAMA = "http://127.0.0.1:11434"
REPONSE_MAX = 16_000  # tokens
FIN = "Donne maintenant ta réponse finale, au format demandé et sans autre recherche."


@dataclass(frozen=True)
class Appel:
    code: str
    outil: str
    valeurs: dict


@dataclass(frozen=True)
class Resultat:
    appel: Appel
    texte: str
    echec: bool = False


@dataclass(frozen=True)
class Tour:
    """Tools to run, or an answer."""

    appels: tuple[Appel, ...] = ()
    reponse: dict | None = None


@dataclass
class Jetons:
    lus: int = 0
    ecrits: int = 0


def _reponse(texte: str) -> dict:
    try:
        lue = json.loads(texte)
    except json.JSONDecodeError as e:
        raise Irregularite("L'IA a rendu une réponse illisible. Réessayez") from e
    if not isinstance(lue, dict):
        raise Irregularite("L'IA a rendu une réponse illisible. Réessayez")
    return lue


# --- Claude, outside


class Claude:
    """Needs `pip install anthropic`, and an account: each call is billed."""

    lieu = EXTERIEUR

    def __init__(self, modele: str = CLAUDE, effort: str = "medium", client=None):
        self.nom, self.effort = modele, effort
        if client is None:
            try:
                import anthropic
            except ImportError as e:
                raise Irregularite("Pour utiliser Claude, installez d'abord son module : pip install anthropic") from e
            client = anthropic.Anthropic()
        self.client = client

    def verifier(self, regles: ReglesAssistants) -> None:
        """Nothing to check: it is outside, and only gets what the rules leave to a service outside."""

    def ouvrir(self, systeme: str, outils: list[dict], schema: dict) -> "ConversationClaude":
        return ConversationClaude(self, systeme, outils, schema)


@dataclass
class ConversationClaude:
    modele: Claude
    systeme: str
    outils: list[dict]
    schema: dict
    messages: list[dict] = field(default_factory=list)
    jetons: Jetons = field(default_factory=Jetons)

    def place(self) -> int:
        """Characters that may still be added."""
        return 1_000_000 - 3 * self.jetons.lus

    def dire(self, texte: str) -> Tour:
        return self._envoyer(texte, False)

    def rendre(self, resultats: list[Resultat], fin: bool) -> Tour:
        blocs = [{"type": "tool_result", "tool_use_id": r.appel.code, "content": r.texte, "is_error": r.echec} for r in resultats]
        return self._envoyer(blocs + ([{"type": "text", "text": FIN}] if fin else []), fin)

    def _envoyer(self, contenu, fin: bool) -> Tour:
        import anthropic

        self.messages.append({"role": "user", "content": contenu})
        options = {}
        if self.outils:
            options["tools"] = [
                {"name": o["nom"], "description": o["description"], "input_schema": o["schema"], "strict": True}
                for o in self.outils
            ]
            options["tool_choice"] = {"type": "none" if fin else "auto"}
        try:
            r = self.modele.client.beta.messages.create(
                model=self.modele.nom,
                max_tokens=REPONSE_MAX,
                system=self.systeme,
                messages=self.messages,
                output_config={"effort": self.modele.effort, "format": {"type": "json_schema", "schema": self.schema}},
                cache_control={"type": "ephemeral"},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",  # another Claude model answers when this one declines
                **options,
            )
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
            raise Irregularite("Claude refuse la clé de ce compte. Vérifiez ANTHROPIC_API_KEY") from e
        except anthropic.RateLimitError as e:
            raise Irregularite("Claude reçoit trop de demandes de ce compte. Réessayez plus tard") from e
        except anthropic.APIStatusError as e:
            raise Irregularite(f"Claude n'a pas pu répondre : {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise Irregularite("Claude ne répond pas. Vérifiez la connexion à internet") from e
        except TypeError as e:  # the client found neither a key nor a sign-in
            raise Irregularite("Aucun compte Claude n'est relié. Donnez une clé dans ANTHROPIC_API_KEY") from e
        u = r.usage
        entree = u.input_tokens + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0)
        self.jetons = Jetons(self.jetons.lus + entree, self.jetons.ecrits + u.output_tokens)
        self.messages.append({"role": "assistant", "content": r.content})
        if r.stop_reason == "tool_use":
            return Tour(tuple(Appel(b.id, b.name, b.input) for b in r.content if b.type == "tool_use"))
        if r.stop_reason != "end_turn":
            raisons = {"refusal": "Claude refuse de répondre à cette demande", "max_tokens": "La réponse est trop longue"}
            raise Irregularite(raisons.get(r.stop_reason, "Claude n'a pas terminé sa réponse. Réessayez"))
        return Tour(reponse=_reponse(next((b.text for b in reversed(r.content) if b.type == "text"), "")))


# --- A model on the institution's machines


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class Local:
    """A model that Ollama serves. Neither a proxy nor a redirection can take the text elsewhere."""

    lieu = LOCAL

    def __init__(self, modele: str, adresse: str = OLLAMA, contexte: int = 32_768, patience: int = 1_800, reflexion=False):
        self.nom, self.adresse, self.contexte, self.patience = modele, adresse.rstrip("/"), contexte, patience
        self.reflexion = reflexion  # thinking first is better and several times slower
        self._porte = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SansRedirection)

    def verifier(self, regles: ReglesAssistants) -> None:
        """Refuse a machine that the rules do not name, and the models that Ollama passes on to its own cloud."""
        x = urlsplit(self.adresse)
        if x.scheme not in ("http", "https") or x.hostname not in regles.adresses:
            raise Irregularite(f"{x.hostname or self.adresse} n'est pas une machine de l'institution selon ses règles")
        modeles = {m["name"]: m for m in self.demander("/api/tags", patience=10)["models"]}
        m = modeles.get(self.nom) or modeles.get(f"{self.nom}:latest")
        if m is None:
            raise Irregularite(f"Le modèle {self.nom} n'est pas installé. Installés : {', '.join(modeles) or 'aucun'}")
        if m.get("remote_host") or m.get("remote_model") or self.nom.endswith("cloud"):
            raise Irregularite(f"Le modèle {self.nom} tourne chez Ollama, pas sur votre machine")

    def demander(self, chemin: str, contenu: dict | None = None, patience: int | None = None) -> dict:
        demande = urllib.request.Request(
            self.adresse + chemin,
            None if contenu is None else json.dumps(contenu).encode(),
            {"Content-Type": "application/json"},
        )
        try:
            with self._porte.open(demande, timeout=patience or self.patience) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            raise Irregularite(f"Le modèle local n'a pas pu répondre : {e.read(300).decode(errors='replace')}") from e
        except TimeoutError as e:
            raise Irregularite("Le modèle local est trop lent pour cette demande") from e
        except (OSError, json.JSONDecodeError) as e:
            raise Irregularite(f"Aucun modèle local ne répond à {self.adresse}. Lancez Ollama") from e

    def ouvrir(self, systeme: str, outils: list[dict], schema: dict) -> "ConversationLocale":
        return ConversationLocale(self, outils, schema, [{"role": "system", "content": systeme}])


@dataclass
class ConversationLocale:
    modele: Local
    outils: list[dict]
    schema: dict
    messages: list[dict]
    jetons: Jetons = field(default_factory=Jetons)

    def place(self) -> int:
        """Ollama silently cuts what goes beyond its context: count three characters a token, and leave room to answer."""
        return 3 * (self.modele.contexte - 6_000) - len(json.dumps(self.messages, ensure_ascii=False))

    def dire(self, texte: str) -> Tour:
        self.messages.append({"role": "user", "content": texte})
        return self._chercher() if self.outils else self._conclure()

    def rendre(self, resultats: list[Resultat], fin: bool) -> Tour:
        self.messages += [{"role": "tool", "tool_name": r.appel.outil, "content": r.texte} for r in resultats]
        if fin:
            self.messages.append({"role": "user", "content": FIN})
        return self._conclure() if fin else self._chercher()

    def _envoyer(self, **options) -> dict:
        if self.place() < 0:
            raise Irregularite("Ce texte est trop long pour ce modèle local")
        reglages = {"num_ctx": self.modele.contexte, "num_predict": 6_000, "temperature": 0}
        r = self.modele.demander(
            "/api/chat",
            {"model": self.modele.nom, "messages": self.messages, "stream": False, "think": self.modele.reflexion}
            | {"options": reglages}
            | options,
        )
        self.jetons = Jetons(self.jetons.lus + r.get("prompt_eval_count", 0), self.jetons.ecrits + r.get("eval_count", 0))
        if r.get("done_reason") == "length":
            raise Irregularite("La réponse est trop longue pour ce modèle local")
        self.messages.append(r["message"])
        return r["message"]

    def _chercher(self) -> Tour:
        fonctions = [
            {
                "type": "function",
                "function": {"name": o["nom"], "description": o["description"], "parameters": o["schema"]},
            }
            for o in self.outils
        ]
        m = self._envoyer(tools=fonctions)
        if appels := m.get("tool_calls"):
            lus = [(x["function"]["name"], x["function"].get("arguments") or {}) for x in appels]
            return Tour(tuple(Appel(str(i), nom, valeurs) for i, (nom, valeurs) in enumerate(lus)))
        # A format would keep it from calling tools: it is only asked for at the end.
        self.messages.append({"role": "user", "content": FIN})
        return self._conclure()

    def _conclure(self) -> Tour:
        return Tour(reponse=_reponse(self._envoyer(format=self.schema)["content"]))


def choisir(regles: ReglesAssistants, local: str | None = None, adresse: str = OLLAMA):
    """The model named, checked. Without a name, Claude."""
    m = Local(local, adresse) if local else Claude()
    m.verifier(regles)
    return m
