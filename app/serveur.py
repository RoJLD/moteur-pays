"""Serve the pages on this machine. Standard library only, one request at a time where the group is touched.

It answers to `localhost` alone. Passkeys are tied to the address of the page, and a page from elsewhere cannot post here.
"""

import csv
import hmac
import io
import json
import re
import threading
from datetime import date, timedelta
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from app.cles import CleRefusee, b64, de_b64, verifier_connexion, verifier_creation
from app.documents import FICHIER_MAX
from app.groupe import DOSSIERS, Groupe
from app.pages import SAUTS, Pages
from modules.reglement import Irregularite

ICI = Path(__file__).parent
CORPS_MAX = 400_000
CHAMPS_MAX = 500  # a form with a list repeats its fields on every line
ENVOIS = re.compile(
    r"/documents(/verifier)?|/demarches/[a-z0-9-]+|/demandes/N\d+/pieces"
)  # where files are sent, and larger bodies accepted from people signed in
SECURITE = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
# The simulator is one page with its code and data inside.
CSP_SIMULATEUR = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"


class Refus(Exception):
    def __init__(self, code: HTTPStatus, titre: str, message: str):
        super().__init__(message)
        self.code, self.titre = code, titre


class Repondu(Exception):
    """The answer is already sent: nothing else to do for this request."""


class Formulaire:
    def __init__(self, corps: bytes, genre: str = ""):
        self.champs, self.fichiers = {}, {}
        if m := re.fullmatch(r'multipart/form-data; ?boundary="?([^"\r\n]{1,70})"?', genre):
            self._morceaux(corps, m[1].encode())
        else:
            self.champs = parse_qs(corps.decode("utf-8"), keep_blank_values=True, max_num_fields=CHAMPS_MAX)

    def _morceaux(self, corps: bytes, limite: bytes) -> None:
        """What a form with a file sends: parts between two marks, each with its own headers. Bytes are kept as they are."""
        for morceau in (b"\r\n" + corps).split(b"\r\n--" + limite)[1 : CHAMPS_MAX + 1]:
            entete, separe, contenu = morceau.partition(b"\r\n\r\n")
            m = re.search(r'form-data; name="([^"]*)"(?:; filename="([^"]*)")?', entete.decode("utf-8"))
            if not separe or not m:
                continue
            if m[2] is None:
                self.champs.setdefault(m[1], []).append(contenu.decode("utf-8"))
            else:
                self.fichiers[m[1]] = (m[2].replace("%22", '"'), contenu)

    def __getitem__(self, nom: str) -> str:
        return self.champs.get(nom, [""])[0]

    def tous(self, nom: str) -> list[str]:
        return self.champs.get(nom, [])

    def jour(self, nom: str):
        try:
            return date.fromisoformat(self[nom]) if self[nom] else None
        except ValueError as e:
            raise Irregularite("Cette date n'est pas lisible") from e


class App:
    """What the server needs besides one request."""

    def __init__(self, groupe: Groupe, port: int, fondation: str | None = None, essai: dict[str, str] | None = None):
        self.g, self.m = groupe, groupe.m
        self.pages = Pages(groupe, essai)
        self.origine, self.domaine = f"http://localhost:{port}", "localhost"
        self.hotes = {f"localhost:{port}"}
        self.fondation = fondation  # printed in the terminal: only whoever started the app can create the group
        self.essai = essai or {}
        self._simulateur: str | None = None
        self._construction = threading.Lock()

    def simulateur(self) -> str:
        """Built once. It takes several seconds, so the app starts on it before anyone asks."""
        with self._construction:
            if self._simulateur is None:
                from ecran.construire import construire_simulateur

                self._simulateur = construire_simulateur().read_text(encoding="utf-8")
            return self._simulateur


def routes(methode: str, motif: str):
    def poser(f):
        ROUTES.append((methode, re.compile(motif + r"\Z"), f))
        return f

    return poser


ROUTES: list[tuple[str, re.Pattern, object]] = []


class Requete(BaseHTTPRequestHandler):
    app: App
    server_version, sys_version = "groupe", ""
    protocol_version = "HTTP/1.1"
    timeout = 30

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        self._traiter("GET")

    def do_POST(self):
        self._traiter("POST")

    def _traiter(self, methode: str) -> None:
        a = self.app
        self.compte = self.pour = self.jeton = self.secret = None
        self.en_json = self.path.startswith("/cles/") or self.headers.get("Sec-Fetch-Mode") == "cors"
        try:
            corps = self._corps() if methode == "POST" else b""
            if self.headers.get("Host") not in a.hotes:
                raise Refus(HTTPStatus.MISDIRECTED_REQUEST, "Adresse inconnue", f"Ouvrez {a.origine}")
            if methode == "POST" and self.headers.get("Origin") != a.origine:
                raise Refus(HTTPStatus.FORBIDDEN, "Envoi refusé", "Cet envoi ne vient pas de l'app")
            chemin = urlsplit(self.path).path
            with a.m.verrou:
                self._reconnaitre()
                for m, motif, f in ROUTES:
                    if m == methode and (x := motif.match(chemin)):
                        if methode == "POST":
                            self.formulaire = self._formulaire(corps)
                        with a.g.agissant(self.compte, self.pour):
                            f(self, *x.groups())
                        return
            raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
        except Repondu:
            pass
        except Refus as e:
            self._refuser(e.code, e.titre, str(e))
        except (Irregularite, CleRefusee) as e:
            self._refuser(HTTPStatus.CONFLICT, "Ce n'est pas possible", f"{str(e)[:1].upper()}{str(e)[1:]}.".replace("..", "."))
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True

    def _formulaire(self, corps: bytes) -> Formulaire:
        try:
            return Formulaire(corps, self.headers.get("Content-Type", ""))
        except ValueError as e:  # not UTF-8, or too many fields
            raise Refus(HTTPStatus.BAD_REQUEST, "Envoi illisible", "Réessayez") from e

    def _corps(self) -> bytes:
        try:
            taille = int(self.headers.get("Content-Length", ""))
        except ValueError:
            taille = -1
        limite = CORPS_MAX
        if ENVOIS.fullmatch(self.path) and self.app.m.session(self._biscuit()):
            limite += FICHIER_MAX
        if not 0 <= taille <= limite or self.headers.get("Transfer-Encoding"):
            self.close_connection = True  # what was not read must not be taken for the next request
            raise Refus(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                "Envoi trop long",
                "Raccourcissez votre texte, ou choisissez un fichier plus léger",
            )
        return self.rfile.read(taille)

    def _biscuit(self) -> str:
        try:
            biscuit = SimpleCookie(self.headers.get("Cookie", "")).get("session")
        except CookieError:
            return ""
        return biscuit.value if biscuit else ""

    def _reconnaitre(self) -> None:
        secret = self._biscuit()
        if s := self.app.m.session(secret):
            self.compte, self.jeton, self.secret = s["compte"], s["jeton"], secret
            if s["pour"] in self.app.g.representees(self.compte):
                self.pour = s["pour"]

    # --- Checks made at the start of a page or an action

    @property
    def qui(self) -> str:
        """Whoever the action is from: the person, or the organisation they act for."""
        return self.pour or self.compte

    def lecteur(self) -> str:
        if self.compte is None:
            self.vers("/entree" if self.app.g.etat.nom else "/journal")
            raise Repondu
        if not self.app.g.peut(self.qui, "lire"):
            raise Refus(HTTPStatus.FORBIDDEN, "Accès réservé", "Vous n'avez plus de rôle dans ce groupe")
        return self.qui

    def auteur(self) -> str:
        """Whoever acts: signed in, and from a form this app gave them."""
        if self.compte is None or not hmac.compare_digest(self.formulaire["jeton"].encode(), self.jeton.encode()):
            raise Refus(HTTPStatus.FORBIDDEN, "Session terminée", "Entrez à nouveau, puis réessayez")
        return self.qui

    def personne(self) -> str:
        """The same, for what a person does in their own name whatever organisation they act for: accounts and roles."""
        self.auteur()
        return self.compte

    def question(self, nom: str) -> str:
        """What follows `?` in the address."""
        return parse_qs(urlsplit(self.path).query).get(nom, [""])[0]

    # --- Answers

    def _repondre(self, code: HTTPStatus, corps: bytes, genre: str, **entetes: str) -> None:
        self.send_response(code)
        for k, v in (SECURITE | {"Content-Security-Policy": CSP} | {k.replace("_", "-"): v for k, v in entetes.items()}).items():
            self.send_header(k, v)
        self.send_header("Content-Type", genre)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def html(self, page: str, code: HTTPStatus = HTTPStatus.OK, **entetes: str) -> None:
        self._repondre(code, page.encode(), "text/html; charset=utf-8", **entetes)

    def json(self, valeur: dict, code: HTTPStatus = HTTPStatus.OK, **entetes: str) -> None:
        self._repondre(code, json.dumps(valeur, ensure_ascii=False).encode(), "application/json; charset=utf-8", **entetes)

    def fichier(self, contenu: str, genre: str, nom: str) -> None:
        self._repondre(
            HTTPStatus.OK, contenu.encode(), f"{genre}; charset=utf-8", Content_Disposition=f'attachment; filename="{nom}"'
        )

    def vers(self, chemin: str, **entetes: str) -> None:
        self._repondre(HTTPStatus.SEE_OTHER, b"", "text/plain", Location=chemin, **entetes)

    def entrer(self, compte: str, genre: str) -> str:
        self.app.m.tracer(genre, compte)
        return f"session={self.app.m.ouvrir_session(compte)}; Path=/; HttpOnly; SameSite=Lax; Max-Age=43200"

    def _refuser(self, code: HTTPStatus, titre: str, message: str) -> None:
        if self.en_json:
            self.json({"erreur": message}, code)
        else:
            self.html(self.app.pages.refus(self.compte, titre, message), code)


# --- Files and public pages


@routes("GET", r"/(style\.css|app\.js)")
def _statique(r: Requete, nom: str) -> None:
    genre = "text/css" if nom.endswith("css") else "text/javascript"
    r._repondre(HTTPStatus.OK, (ICI / nom).read_bytes(), f"{genre}; charset=utf-8")


@routes("GET", r"/journal")
def _journal(r: Requete) -> None:
    if not r.app.g.etat.nom:
        raise Refus(HTTPStatus.NOT_FOUND, "Groupe à créer", "Ouvrez le lien affiché dans la fenêtre où l'app a été lancée")
    r.html(r.app.pages.journal(r.compte))


@routes("GET", r"/journal\.jsonl")
def _registre(r: Requete) -> None:
    lignes = [json.dumps(x, ensure_ascii=False, sort_keys=True) for x in r.app.g.etat.registre.entrees]
    r.fichier("".join(f"{x}\n" for x in lignes), "application/x-ndjson", "registre.jsonl")


@routes("GET", r"/(entree|invitation|retour|fonder)")
def _porte(r: Requete, page: str) -> None:
    if page == "fonder" and r.app.g.etat.nom:
        r.vers("/")
    else:
        r.html(getattr(r.app.pages, page)())


# --- Passkeys


@routes("POST", r"/cles/defi")
def _defi(r: Requete) -> None:
    usage = r.formulaire["usage"]
    if usage not in ("creation", "connexion"):
        raise Irregularite("Usage inconnu")
    r.json({"defi": r.app.m.nouveau_defi(usage), "nom": r.app.m.noms().get(r.compte, "")})


def _nouvelle_cle(r: Requete) -> tuple[str, bytes, int]:
    f, a = r.formulaire, r.app
    if not a.m.consommer_defi(f["defi"], "creation"):
        raise CleRefusee("cette demande a expiré, réessayez")
    publique = de_b64(f["publique"])
    cle, compteur = verifier_creation(de_b64(f["client"]), de_b64(f["donnees"]), publique, f["defi"], a.origine, a.domaine)
    return cle, publique, compteur


@routes("POST", r"/entree")
def _connexion(r: Requete) -> None:
    f, a = r.formulaire, r.app
    if not a.m.consommer_defi(f["defi"], "connexion"):
        raise CleRefusee("cette demande a expiré, réessayez")
    cle = a.m.cle(b64(de_b64(f["cle"])))
    if cle is None:
        raise CleRefusee("cette clé n'ouvre aucun compte de ce groupe")
    client, donnees, signature = (de_b64(f[x]) for x in ("client", "donnees", "signature"))
    try:
        compteur = verifier_connexion(
            client, donnees, signature, cle["publique"], cle["compteur"], f["defi"], a.origine, a.domaine
        )
    except CleRefusee:
        a.m.tracer("entrée refusée", cle["compte"])
        raise
    a.m.compter(cle["id"], compteur)
    r.json({"vers": "/"}, Set_Cookie=r.entrer(cle["compte"], "entrée"))


@routes("POST", r"/fonder")
def _fonder(r: Requete) -> None:
    f, a = r.formulaire, r.app
    if not a.fondation or not hmac.compare_digest(f["lien"].encode(), a.fondation.encode()):
        raise Irregularite("Ouvrez le lien affiché dans la fenêtre où l'app a été lancée")
    cle = _nouvelle_cle(r)
    with a.m.ecriture():
        compte = a.m.creer_compte(f["nom"])
        a.g.fonder(f["groupe"], {g: f[g] for g in DOSSIERS}, compte)
        a.m.ajouter_cle(compte, *cle)
        biscuit = r.entrer(compte, "compte ouvert")
    a.fondation = None
    r.json({"vers": "/membres"}, Set_Cookie=biscuit)


@routes("POST", r"/invitation")
def _rejoindre(r: Requete) -> None:
    f, a = r.formulaire, r.app
    cle = _nouvelle_cle(r)
    with a.m.ecriture():
        compte = a.g.accueillir(f["lien"], f["nom"])
        a.m.ajouter_cle(compte, *cle)
        biscuit = r.entrer(compte, "compte ouvert")
    r.json({"vers": "/"}, Set_Cookie=biscuit)


@routes("POST", r"/retour")
def _revenir(r: Requete) -> None:
    f, a = r.formulaire, r.app
    cle = _nouvelle_cle(r)
    with a.m.ecriture():
        x = a.m.lien(f["lien"])
        if x is None or not x["compte"]:
            raise Irregularite("Ce lien n'est plus valable. Demandez-en un autre")
        a.g.etat.mandats.exiger(x["cree_par"], "organiser", a.m.aujourdhui())
        a.m.fermer_lien(x["id"], "utilisé")
        a.m.remplacer_cles(x["compte"], *cle)
        biscuit = r.entrer(x["compte"], "clés remplacées par un lien de retour")
    r.json({"vers": "/moi"}, Set_Cookie=biscuit)


@routes("POST", r"/essai")
def _essai(r: Requete) -> None:
    if r.formulaire["compte"] not in r.app.essai:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
    r.vers("/", Set_Cookie=r.entrer(r.formulaire["compte"], "entrée"))


@routes("POST", r"/essai/avancer")
def _avancer(r: Requete) -> None:
    """In the trial only: a notice of two weeks or a year of accounts is not waited for."""
    m = r.app.m
    if not r.app.essai or r.formulaire["jours"] not in {str(n) for n in SAUTS}:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
    avant, saut = m.maintenant, timedelta(days=int(r.formulaire["jours"]))
    m.maintenant = lambda: avant() + saut
    r.vers("/entree")  # sessions are over: everyone comes in again


# --- Proposals


@routes("GET", r"/")
def _accueil(r: Requete) -> None:
    r.html(r.app.pages.accueil(r.lecteur()))


@routes("GET", r"/simulateur")
def _simulateur(r: Requete) -> None:
    r.lecteur()
    r.html(r.app.simulateur(), Content_Security_Policy=CSP_SIMULATEUR)


@routes("GET", r"/propositions/nouvelle")
def _nouvelle(r: Requete) -> None:
    compte, depuis = r.lecteur(), r.question("depuis")
    if (ia := r.question("ia")).isdecimal():
        saisie = r.app.g.brouillon_ia(compte, int(ia))
    else:
        saisie = r.app.g.brouillon(depuis) if depuis else None
    r.html(r.app.pages.nouvelle_proposition(compte, r.jeton, saisie))


def _saisie(r: Requete) -> dict:
    return {k: r.formulaire[k] for k in ("titre", "corps", "expose", "reforme")}


@routes("POST", r"/propositions")
def _proposer(r: Requete) -> None:
    compte, s = r.auteur(), _saisie(r) | {"origine": r.formulaire["origine"]}
    try:
        code = r.app.g.proposer(compte, **s)
    except Irregularite as e:  # give back what was typed
        r.html(r.app.pages.nouvelle_proposition(compte, r.jeton, s, ("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.vers(f"/propositions/{code}")


def _trouver(r: Requete, code: str):
    if (p := r.app.g.etat.propositions.get(code)) is None:
        raise Refus(HTTPStatus.NOT_FOUND, "Proposition introuvable", "Elle n'existe pas dans ce groupe")
    return p


@routes("GET", r"/propositions/(P\d+)")
def _proposition(r: Requete, code: str) -> None:
    r.html(r.app.pages.proposition(r.lecteur(), r.jeton, _trouver(r, code)))


@routes("GET", r"/propositions/(P\d+)/amender")
def _page_amender(r: Requete, code: str) -> None:
    r.html(r.app.pages.amender(r.lecteur(), r.jeton, _trouver(r, code)))


@routes("POST", r"/propositions/(P\d+)/amender")
def _amender(r: Requete, code: str) -> None:
    compte, s, p = r.auteur(), _saisie(r), _trouver(r, code)
    try:
        r.app.g.amender(compte, code, s["corps"], s["expose"], s["reforme"])
    except Irregularite as e:
        r.html(r.app.pages.amender(compte, r.jeton, p, s, ("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.vers(f"/propositions/{code}")


@routes("POST", r"/propositions/(P\d+)/amendements/(\d+)/retirer")
def _retirer_amendement(r: Requete, code: str, numero: str) -> None:
    r.app.g.retirer_amendement(r.auteur(), code, numero)
    r.vers(f"/propositions/{code}")


@routes("POST", r"/propositions/(P\d+)/retirer")
def _retirer(r: Requete, code: str) -> None:
    r.app.g.retirer(r.auteur(), code)
    r.vers("/")


@routes("POST", r"/propositions/(P\d+)/arguments")
def _argumenter(r: Requete, code: str) -> None:
    f = r.formulaire
    alinea = int(f["alinea"]) if re.fullmatch(r"[0-9]{1,5}", f["alinea"]) else 0
    r.app.g.argumenter(r.auteur(), code, f["article"], alinea, f["sens"], f["propos"])
    r.vers(f"/propositions/{code}")


@routes("POST", r"/propositions/(P\d+)/signer")
def _signer(r: Requete, code: str) -> None:
    f = r.formulaire
    r.app.g.signer(r.auteur(), code, f["type"], f["qualite"], f.tous("abroge"))
    r.vers(f"/propositions/{code}")


@routes("POST", r"/propositions/(P\d+)/regle")
def _accorder(r: Requete, code: str) -> None:
    r.app.g.accorder_regle(r.auteur(), code, r.formulaire["reforme"])
    r.vers(f"/propositions/{code}")


@routes("GET", r"/propositions/(P\d+)/regle\.toml")
def _regle(r: Requete, code: str) -> None:
    r.lecteur()
    r.fichier(r.app.g.regle_codee(code), "application/toml", f"{_trouver(r, code).numero}.toml")


@routes("POST", r"/actes/formalite")
def _formalite(r: Requete) -> None:
    f = r.formulaire
    r.app.g.accomplir(r.auteur(), f["numero"], f["formalite"])
    r.vers(f["retour"] if re.fullmatch(r"/propositions/P\d+", f["retour"]) else "/journal")


# --- Sittings


@routes("GET", r"/seances")
def _seances(r: Requete) -> None:
    r.html(r.app.pages.seances(r.lecteur(), r.jeton))


@routes("POST", r"/seances")
def _convoquer(r: Requete) -> None:
    f, compte = r.formulaire, r.auteur()
    if (jour := f.jour("jour")) is None:
        raise Irregularite("Choisissez le jour de la séance")
    r.vers(f"/seances/{r.app.g.convoquer(compte, jour, f.tous('proposition'), f['secret'] == 'oui', f['apres'] or None)}")


def _vive(r: Requete, code: str):
    if (v := r.app.g.etat.seances.get(code)) is None:
        raise Refus(HTTPStatus.NOT_FOUND, "Séance introuvable", "Elle n'existe pas, ou elle a été annulée")
    return v


@routes("GET", r"/seances/(S[0-9a-f]+)")
def _seance(r: Requete, code: str) -> None:
    r.html(r.app.pages.seance(r.lecteur(), r.jeton, _vive(r, code)))


@routes("GET", r"/seances/(S[0-9a-f]+)/rang")
def _rang(r: Requete, code: str) -> None:
    r.lecteur()
    r.json({"rang": r.app.pages.rang(_vive(r, code))})


@routes("GET", r"/seances/(S[0-9a-f]+)/proces-verbal\.json")
def _proces_verbal(r: Requete, code: str) -> None:
    r.lecteur()
    if (pv := _vive(r, code).pv) is None:
        raise Irregularite("Cette séance n'est pas terminée")
    r.fichier(json.dumps(pv, ensure_ascii=False, indent=1), "application/json", f"proces-verbal-{pv['seance']}.json")


@routes("POST", r"/seances/(S[0-9a-f]+)/([a-z-]+)")
def _agir(r: Requete, code: str, action: str) -> None:
    f, g, compte = r.formulaire, r.app.g, r.auteur()
    actions = {
        "ouvrir": lambda: g.ouvrir(compte, code),
        "annuler": lambda: g.annuler_seance(compte, code),
        "arriver": lambda: g.arriver(compte, code),
        "quitter": lambda: g.quitter(compte, code),
        "presider": lambda: g.prendre_presidence(compte, code),
        "pouvoir": lambda: g.donner_pouvoir(compte, code, f["porteur"]),
        "reprendre-pouvoir": lambda: g.reprendre_pouvoir(compte, code),
        "scrutin": lambda: g.ouvrir_scrutin(compte, code, f["point"]),
        "voter": lambda: g.voter(compte, code, f["scrutin"], f["choix"], f["pour"] or None),
        "clore": lambda: g.clore_scrutin(compte, code),
        "annuler-vote": lambda: g.annuler_scrutin(compte, code),
        "lever": lambda: g.lever(compte, code),
    }
    if action not in actions:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
    try:
        actions[action]()
    except Irregularite as e:
        if (v := g.etat.seances.get(code)) is None:
            raise
        r.html(r.app.pages.seance(compte, r.jeton, v, ("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.vers("/seances" if action == "annuler" else f"/seances/{code}")


# --- Members


@routes("GET", r"/membres")
def _membres(r: Requete) -> None:
    r.html(r.app.pages.membres(r.lecteur() and r.compte, r.jeton))


@routes("POST", r"/invitations")
def _inviter(r: Requete) -> None:
    compte = r.personne()
    lien = f"{r.app.origine}/invitation#{r.app.g.inviter(compte, r.formulaire.tous('role'))}"
    r.html(r.app.pages.membres(compte, r.jeton, lien=lien))


@routes("POST", r"/retours")
def _retour(r: Requete) -> None:
    compte = r.personne()
    lien = f"{r.app.origine}/retour#{r.app.g.rouvrir(compte, r.formulaire['personne'])}"
    r.html(r.app.pages.membres(compte, r.jeton, lien=lien))


@routes("POST", r"/liens/revoquer")
def _revoquer(r: Requete) -> None:
    r.app.g.revoquer(r.personne(), r.formulaire["id"])
    r.vers("/membres")


@routes("POST", r"/roles")
def _donner(r: Requete) -> None:
    f = r.formulaire
    r.app.g.donner_role(r.personne(), f["personne"], f["role"], f.jour("debut"), f.jour("fin"))
    r.vers("/membres")


@routes("POST", r"/roles/retirer")
def _reprendre(r: Requete) -> None:
    r.app.g.retirer_role(r.personne(), r.formulaire["code"])
    r.vers("/membres")


@routes("POST", r"/organisations")
def _organisation(r: Requete) -> None:
    f = r.formulaire
    r.app.g.creer_organisation(r.personne(), f["nom"], f["role"], f["personne"])
    r.vers("/membres")


@routes("POST", r"/representations")
def _representer(r: Requete) -> None:
    f = r.formulaire
    r.app.g.representer(r.personne(), f["organisation"], f["personne"], f.jour("debut"), f.jour("fin"))
    r.vers("/membres")


@routes("POST", r"/pouvoirs/clore")
def _cesser(r: Requete) -> None:
    r.app.g.cesser(r.personne(), r.formulaire["code"])
    r.vers("/membres" if r.formulaire["retour"] == "membres" else "/moi")


@routes("POST", r"/delegations")
def _deleguer(r: Requete) -> None:
    f = r.formulaire
    r.app.g.deleguer(r.personne(), f["personne"], f.tous("droit"), f.jour("fin"), f.jour("debut"))
    r.vers("/moi")


@routes("POST", r"/moi/agir")
def _agir_pour(r: Requete) -> None:
    compte, pour = r.personne(), r.formulaire["pour"] or None
    with r.app.g.agissant(compte, pour):
        r.app.m.agir_pour(r.secret, pour)
    r.vers("/")


@routes("GET", r"/acces\.csv")
def _acces(r: Requete) -> None:
    r.app.g.etat.mandats.exiger(r.lecteur() and r.compte, "organiser", r.app.m.aujourdhui())
    noms, sortie = r.app.m.noms(), io.StringIO()
    ecrire = csv.writer(sortie, delimiter=";", lineterminator="\n")
    ecrire.writerow(["instant", "compte", "par", "action"])
    for a in r.app.m.acces():
        # A name starting with = would be run as a formula by a spreadsheet.
        ecrire.writerow(
            [
                re.sub(r"^([=+@-])", r"'\1", str(x))
                for x in (a["instant"], *(noms.get(a[k], "") for k in ("compte", "par")), a["genre"])
            ]
        )
    r.app.m.tracer("journal des accès téléchargé", r.compte)
    r.fichier(sortie.getvalue(), "text/csv", "acces.csv")


# --- One's own account


@routes("GET", r"/moi")
def _moi(r: Requete) -> None:
    if r.compte is None:
        r.vers("/entree")
    else:
        r.html(r.app.pages.moi(r.compte, r.jeton, r.pour))


@routes("POST", r"/moi/cles")
def _ajouter_cle(r: Requete) -> None:
    compte = r.personne()
    r.app.m.ajouter_cle(compte, *_nouvelle_cle(r))
    r.app.m.tracer("clé ajoutée", compte)
    r.json({"vers": "/moi"})


@routes("POST", r"/moi/cles/retirer")
def _retirer_cle(r: Requete) -> None:
    compte = r.personne()
    r.app.m.retirer_cle(compte, r.formulaire["cle"])
    r.app.m.tracer("clé retirée", compte)
    r.vers("/moi")


@routes("POST", r"/sortie")
def _sortir(r: Requete) -> None:
    r.personne()
    r.app.m.fermer_session(r.secret)
    r.vers("/entree", Set_Cookie="session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0")


@routes("POST", r"/moi/sorties")
def _sortir_partout(r: Requete) -> None:
    r.app.m.fermer_sessions(r.personne())
    r.vers("/entree")


@routes("POST", r"/moi/fermer")
def _fermer(r: Requete) -> None:
    compte = r.personne()
    if r.formulaire["certain"] != "oui":
        raise Irregularite("Cochez la case pour confirmer")
    r.app.g.partir(compte)
    r.vers("/entree")


import app.routes_achats
import app.routes_assistants
import app.routes_association
import app.routes_boite
import app.routes_calculs
import app.routes_commune
import app.routes_comptes
import app.routes_demandes
import app.routes_documents
import app.routes_donnees
import app.routes_dotations
import app.routes_echanges
import app.routes_impots
import app.routes_institution
import app.routes_participation
import app.routes_personnel
import app.routes_registres
import app.routes_versements  # noqa: F401


def serveur(groupe: Groupe, port: int, fondation: str | None = None, essai: dict | None = None) -> ThreadingHTTPServer:
    """Ready to serve on this machine only. Port 0 takes a free one."""
    s = ThreadingHTTPServer(("127.0.0.1", port), Requete)
    s.daemon_threads = True
    s.RequestHandlerClass = type("Requete", (Requete,), {"app": App(groupe, s.server_address[1], fondation, essai)})
    return s
