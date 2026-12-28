"""The addresses where anyone who reads the group can look up what the State pays a commune."""

from http import HTTPStatus

from app.dotations import chercher, fiche, preparer
from app.serveur import Refus, Requete, routes


@routes("GET", r"/dotations")
def _dotations(r: Requete) -> None:
    compte, mot = r.lecteur(), r.question("nom")[:100]
    preparer()
    trouvees, combien = chercher(mot)
    if combien == 1:
        r.vers(f"/dotations/{trouvees[0].code}")
    else:
        r.html(r.app.pages.dotations(compte, mot, trouvees, combien))


@routes("GET", r"/dotations/([0-9AB]{5})")
def _dotation(r: Requete, code: str) -> None:
    compte = r.lecteur()
    if (f := fiche(code)) is None:
        raise Refus(HTTPStatus.NOT_FOUND, "Commune introuvable", "Aucune commune de métropole n'a ce code")
    r.html(r.app.pages.dotation(compte, f))
