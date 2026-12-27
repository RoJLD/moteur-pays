"""The addresses of purchases and grants."""

from http import HTTPStatus

from app.achats import GESTES_ACHATS, NOUVEAU, OUVRIR
from app.gestes import Geste, lire_geste
from app.serveur import Refus, Requete, routes
from app.subventions import GESTES_SUBVENTIONS
from modules.reglement import Irregularite

ACHAT, SUBVENTION = r"/achats/(A\d+)", r"/subventions/(N\d+)"
IMPOSSIBLE = "Votre rôle ne le permet pas, ou il n'y a rien à faire ici pour l'instant"


def _prevus(r: Requete) -> str:
    compte = r.lecteur()
    if not r.app.g.achats_prevus():
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Les règles de ce groupe ne prévoient ni achats ni subventions")
    return compte


@routes("GET", r"/achats")
def _achats(r: Requete) -> None:
    r.html(r.app.pages.page_achats(_prevus(r)))


@routes("GET", ACHAT)
def _achat(r: Requete, numero: str) -> None:
    r.html(r.app.pages.achat(_prevus(r), numero))


@routes("GET", SUBVENTION)
def _subvention(r: Requete, numero: str) -> None:
    r.html(r.app.pages.subvention(_prevus(r), numero))


def _permis(gestes: dict[str, Geste], code: str, connus: dict) -> Geste:
    if code not in connus:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
    if code not in gestes:
        raise Irregularite(IMPOSSIBLE)
    return gestes[code]


def _montrer(r: Requete, compte: str, geste: Geste, x, base: str, code: str, **plus) -> str:
    retour = ("/achats", "Tous les achats") if code == NOUVEAU else (base, "Revenir sans rien faire")
    return r.app.pages.page_geste(compte, r.jeton, geste, x, f"{base}/{code}", retour, "/achats", **plus)


def _traiter(r: Requete, compte: str, geste: Geste, x, base: str, code: str, faire) -> None:
    """`faire` takes the answers, and returns where to go and what to say there."""
    s, lignes, ajoute = lire_geste(geste.champs(x), r.formulaire)
    if ajoute:
        r.html(_montrer(r, compte, geste, x, base, code, saisie=s, lignes=lignes, message=("bon", "Une ligne est ajoutée.")))
        return
    try:
        ou, mot = faire(s)
    except Irregularite as e:
        page = _montrer(r, compte, geste, x, base, code, saisie=s, lignes=lignes, message=("", f"{e}."))
        r.html(page, HTTPStatus.CONFLICT)
    else:
        r.app.pages.mots[compte] = mot or "C'est enregistré"
        r.vers(ou)


@routes("GET", rf"/achats/{NOUVEAU}")
def _nouveau(r: Requete) -> None:
    compte = _prevus(r)
    r.html(_montrer(r, compte, OUVRIR, r.app.g.preparer_achat(compte), "/achats", NOUVEAU))


@routes("POST", rf"/achats/{NOUVEAU}")
def _preparer(r: Requete) -> None:
    compte, g = r.auteur(), r.app.g
    _prevus(r)

    def faire(s: dict) -> tuple[str, str | None]:
        numero, mot = g.agir_achat(compte, None, NOUVEAU, s)
        return f"/achats/{numero}", mot

    _traiter(r, compte, OUVRIR, g.preparer_achat(compte), "/achats", NOUVEAU, faire)


@routes("GET", ACHAT + r"/([a-z-]+)")
def _geste_achat(r: Requete, numero: str, code: str) -> None:
    compte, g = _prevus(r), r.app.g
    x = g.achat(compte, numero)
    r.html(_montrer(r, compte, _permis(g.gestes_achat(compte, x), code, GESTES_ACHATS), x, f"/achats/{numero}", code))


@routes("POST", ACHAT + r"/([a-z-]+)")
def _agir_achat(r: Requete, numero: str, code: str) -> None:
    compte, g, base = r.auteur(), r.app.g, f"/achats/{numero}"
    _prevus(r)
    x = g.achat(compte, numero)
    geste = _permis(g.gestes_achat(compte, x), code, GESTES_ACHATS)
    _traiter(r, compte, geste, x, base, code, lambda s: (base, g.agir_achat(compte, numero, code, s)[1]))


@routes("GET", SUBVENTION + r"/([a-z-]+)")
def _geste_subvention(r: Requete, numero: str, code: str) -> None:
    compte, g = _prevus(r), r.app.g
    x = g.subvention(compte, numero)
    geste = _permis(g.gestes_subvention(compte, x), code, GESTES_SUBVENTIONS)
    r.html(_montrer(r, compte, geste, x, f"/subventions/{numero}", code))


@routes("POST", SUBVENTION + r"/([a-z-]+)")
def _agir_subvention(r: Requete, numero: str, code: str) -> None:
    compte, g, base = r.auteur(), r.app.g, f"/subventions/{numero}"
    _prevus(r)
    x = g.subvention(compte, numero)
    geste = _permis(g.gestes_subvention(compte, x), code, GESTES_SUBVENTIONS)
    _traiter(r, compte, geste, x, base, code, lambda s: (base, g.agir_subvention(compte, numero, code, s)))
