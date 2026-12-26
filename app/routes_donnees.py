"""The addresses about people's own data."""

from http import HTTPStatus

from app.serveur import Refus, Requete, routes


@routes("GET", r"/vie-privee")
def _vie_privee(r: Requete) -> None:
    if not r.app.g.etat.nom:
        raise Refus(HTTPStatus.NOT_FOUND, "Groupe à créer", "Cette page viendra avec le groupe")
    r.html(r.app.pages.vie_privee(r.compte))


@routes("GET", r"/accessibilite")
def _accessibilite(r: Requete) -> None:
    r.html(r.app.pages.accessibilite(r.compte))


@routes("GET", r"/moi/donnees\.json")
def _mes_donnees(r: Requete) -> None:
    if r.compte is None:
        r.vers("/entree")
    else:  # even without any role left: these are their data
        r.fichier(r.app.g.mes_donnees(r.compte), "application/json", "mes-donnees.json")


@routes("POST", r"/moi/nom")
def _nom(r: Requete) -> None:
    r.app.g.changer_nom(r.personne(), r.formulaire["nom"])
    r.vers("/moi")
