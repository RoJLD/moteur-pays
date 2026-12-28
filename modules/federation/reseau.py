"""The federation over the web: each institution serves one address, and calls those of the others.

A signature proves who wrote a message, and hides nothing. So an address starts with https, unless it is this very machine.
"""

import ipaddress
import ssl
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from modules.federation.noeud import Noeud
from modules.reglement import Irregularite

DELAI = 10  # seconds
REPONSE_MAX = 5_000_000


class _SansDetour(HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None  # a member answers at its own address


def _local(hote: str) -> bool:
    try:
        return ipaddress.ip_address(hote).is_loopback
    except ValueError:
        return hote == "localhost"


def envoyer(adresse: str, message: bytes) -> bytes:
    u = urlsplit(adresse)
    if u.scheme != "https" and not (u.scheme == "http" and _local(u.hostname or "")):
        raise Irregularite(f"L'adresse d'un membre commence par https : {adresse}")
    ouvreur = build_opener(_SansDetour, *([ProxyHandler({})] if _local(u.hostname or "") else []))
    try:
        with ouvreur.open(Request(adresse, message, {"Content-Type": "application/json"}), timeout=DELAI) as r:
            recu = r.read(REPONSE_MAX + 1)
    except HTTPError as e:
        raise OSError(f"HTTP {e.code}") from e
    except HTTPException as e:
        raise OSError("the answer stopped halfway") from e
    if len(recu) > REPONSE_MAX:
        raise OSError("answer too long")
    return recu


def servir(
    noeud: Noeud, hote: str = "127.0.0.1", port: int = 0, certificat: tuple[str, str] | None = None
) -> ThreadingHTTPServer:
    """A server to start with `serve_forever`. `certificat`: files of the certificate and its key, unless a web server in front has them."""
    if certificat is None and not _local(hote):
        raise ValueError("without a certificate, only this machine can be served: put a web server with https in front")

    class Guichet(BaseHTTPRequestHandler):
        timeout = DELAI

        def do_POST(self):
            taille = self.headers.get("Content-Length", "")
            if not taille.isdigit() or int(taille) > noeud.regles.taille_max:
                return self._rendre(413, b"")
            reponse = noeud.recevoir(self.rfile.read(int(taille)))
            return self._rendre(403, b"") if reponse is None else self._rendre(200, reponse)

        def _rendre(self, statut: int, corps: bytes) -> None:
            self.send_response(statut)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def log_message(self, *_):
            pass  # addresses of callers are not kept

    serveur = ThreadingHTTPServer((hote, port), Guichet)
    if certificat:
        contexte = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        contexte.load_cert_chain(*certificat)
        # The handshake waits for the thread of the call, or one silent caller would block all the others.
        serveur.socket = contexte.wrap_socket(serveur.socket, server_side=True, do_handshake_on_connect=False)
    return serveur
