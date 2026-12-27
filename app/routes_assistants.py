"""The addresses of the assistants. Each one hands the work over and answers at once."""

from http import HTTPStatus

from app.serveur import Requete, routes
from modules.reglement import Irregularite

NUMERO = r"/assistant/(\d{1,9})"


@routes("GET", r"/assistant")
def _assistant(r: Requete) -> None:
    r.html(r.app.pages.assistant(r.lecteur(), r.jeton, r.question("sur"), r.question("mots")[:200]))


@routes("POST", r"/assistant/regles")
def _regler_ia(r: Requete) -> None:
    f = r.formulaire
    r.app.g.regler_assistants(r.auteur(), f["local"], f["claude"] == "oui")
    r.vers("/activites")


@routes("POST", r"/assistant/preference")
def _preferer_ia(r: Requete) -> None:
    r.app.g.preferer_ia(r.auteur(), r.formulaire["lieu"])
    r.vers("/assistant")


@routes("POST", r"/assistant")
def _demander(r: Requete) -> None:
    compte, f = r.auteur(), r.formulaire
    try:
        numero = r.app.g.interroger_ia(compte, f["lieu"], f["question"], f["sur"])
    except Irregularite as e:
        r.html(r.app.pages.assistant(compte, r.jeton, f["sur"], saisie=f["question"], message=("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.vers(f"/assistant/{numero}")


@routes("POST", r"/assistant/projet")
def _rediger(r: Requete) -> None:
    f = r.formulaire
    r.vers(f"/assistant/{r.app.g.rediger_ia(r.auteur(), f['lieu'], f['idee'])}")


@routes("GET", r"/assistant/demarches/([a-z0-9-]+)")
def _raconter(r: Requete, code: str) -> None:
    r.html(r.app.pages.recit_ia(r.lecteur(), r.jeton, code))


@routes("POST", r"/assistant/demarches/([a-z0-9-]+)")
def _remplir(r: Requete, code: str) -> None:
    compte, recit = r.auteur(), r.formulaire["recit"]
    try:
        numero = r.app.g.remplir_ia(compte, code, recit)
    except Irregularite as e:
        r.html(r.app.pages.recit_ia(compte, r.jeton, code, recit, ("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.vers(f"/assistant/{numero}")


@routes("POST", r"/assistant/demandes/(N\d+)")
def _preparer_demande(r: Requete, code: str) -> None:
    r.vers(f"/assistant/{r.app.g.preparer_ia(r.auteur(), code, r.formulaire['question'])}")


@routes("GET", NUMERO)
def _travail(r: Requete, numero: str) -> None:
    compte = r.lecteur()
    r.html(r.app.pages.travail(compte, r.jeton, r.app.g.atelier_ia.lire(compte, int(numero))))


@routes("GET", NUMERO + r"/etat")
def _etat_ia(r: Requete, numero: str) -> None:
    r.json({"rang": r.app.g.atelier_ia.lire(r.lecteur(), int(numero)).etat})


@routes("POST", NUMERO + r"/effacer")
def _effacer_ia(r: Requete, numero: str) -> None:
    r.app.g.atelier_ia.oublier(r.auteur(), int(numero))
    r.vers("/assistant")
