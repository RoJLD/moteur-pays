"""The addresses of the calculations. The answers travel in the body of a request, never in an address that a browser would keep."""

from http import HTTPStatus

from app.calculs import CALCULS, calculer
from app.gestes import lire_geste, verifier_saisie
from app.serveur import Requete, routes
from modules.reglement import Irregularite


def _connu(code: str) -> str:
    if code not in CALCULS:
        raise Irregularite("Ce calcul n'existe pas")
    return code


@routes("GET", r"/calculs")
def _calculs(r: Requete) -> None:
    r.html(r.app.pages.calculs(r.lecteur()))


@routes("GET", r"/calculs/([a-z-]+)")
def _calcul(r: Requete, code: str) -> None:
    r.html(r.app.pages.calcul(r.lecteur(), r.jeton, _connu(code)))


@routes("POST", r"/calculs/([a-z-]+)")
def _calculer(r: Requete, code: str) -> None:
    compte = r.auteur()
    r.lecteur()
    champs = CALCULS[_connu(code)].champs()
    saisie, lignes, ajoute = lire_geste(champs, r.formulaire)
    page = {"saisie": saisie, "lignes": lignes}
    if ajoute:
        r.html(r.app.pages.calcul(compte, r.jeton, code, **page, message=("bon", "Une ligne est ajoutée.")))
        return
    try:
        resultat = calculer(code, verifier_saisie(champs, dict(saisie)), r.app.m.aujourdhui())
    except Irregularite as e:
        r.html(r.app.pages.calcul(compte, r.jeton, code, **page, message=("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.html(r.app.pages.calcul(compte, r.jeton, code, **page, resultat=resultat))
