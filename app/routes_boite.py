"""The addresses of the box and of letters."""

import re
from http import HTTPStatus

from app.serveur import Requete, routes
from modules.reglement import Irregularite


@routes("GET", r"/boite")
def _boite(r: Requete) -> None:
    r.html(r.app.pages.boite(r.lecteur(), r.jeton))


@routes("POST", r"/boite/lu")
def _lu(r: Requete) -> None:
    compte, rang = r.auteur(), r.formulaire["rang"]
    r.app.g.marquer_lu(compte, int(rang) if re.fullmatch(r"[0-9]{1,12}", rang) else 0)
    r.vers("/boite")


@routes("POST", r"/boite/reglage")
def _reglage(r: Requete) -> None:
    r.app.m.noter_lecture(r.auteur(), seulement_moi=r.formulaire["moi"] == "oui")
    r.vers("/boite")


@routes("GET", r"/courrier/nouveau")
def _nouveau(r: Requete) -> None:
    r.html(r.app.pages.nouveau_courrier(r.lecteur(), r.jeton, r.question("a") == "membre"))


@routes("POST", r"/courrier")
def _ecrire(r: Requete) -> None:
    compte, f = r.auteur(), r.formulaire
    s = {k: f[k] for k in ("personne", "objet", "texte")}
    try:
        code = r.app.g.ecrire(compte, s["objet"], s["texte"], s["personne"] or None)
    except Irregularite as e:
        page = r.app.pages.nouveau_courrier(compte, r.jeton, bool(s["personne"]), s, ("", f"{e}."))
        r.html(page, HTTPStatus.CONFLICT)
    else:
        r.vers(f"/courrier/{code}")


@routes("GET", r"/courrier/([0-9a-f]{12})")
def _fil(r: Requete, code: str) -> None:
    compte = r.lecteur()
    fil = r.app.g.ouvrir_fil(compte, code)
    r.html(r.app.pages.fil(compte, r.jeton, fil))


@routes("POST", r"/courrier/([0-9a-f]{12})")
def _repondre(r: Requete, code: str) -> None:
    compte, texte = r.auteur(), r.formulaire["texte"]
    fil = r.app.g.fil(compte, code)
    try:
        r.app.g.repondre_courrier(compte, code, texte)
    except Irregularite as e:
        r.html(r.app.pages.fil(compte, r.jeton, fil, texte, ("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.vers(f"/courrier/{code}")


@routes("POST", r"/courrier/([0-9a-f]{12})/terminer")
def _terminer(r: Requete, code: str) -> None:
    r.app.g.terminer_fil(r.auteur(), code)
    r.vers("/boite")
