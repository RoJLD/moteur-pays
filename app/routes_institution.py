"""The addresses where an institution is composed."""

from http import HTTPStatus

from app.institution import PIECES, pieces_de, reglages
from app.registres import TENIR
from app.saisie import lire_saisie
from app.serveur import Formulaire, Refus, Requete, routes
from modules.reglement import Irregularite

ETAPES = ("pieces", "reglages", "relire")


def _permise(r: Requete, compte: str) -> None:
    g = r.app.g
    if not g.peut_composer(compte):
        if g.etat.statuts is None and not g.peut(compte, TENIR):
            raise Refus(HTTPStatus.FORBIDDEN, "Accès réservé", "Une institution est composée par qui organise le groupe")
        raise Irregularite("Cette institution existe déjà, ou votre rôle ne permet pas de la composer")


@routes("GET", r"/institution")
def _ouvrir(r: Requete) -> None:
    compte = r.lecteur()
    _permise(r, compte)
    r.html(r.app.pages.composition_institution(compte, r.jeton, Formulaire(b""), "pieces"))


@routes("POST", r"/institution")
def _composer(r: Requete) -> None:
    compte, f, g, pages = r.auteur(), r.formulaire, r.app.g, r.app.pages
    _permise(r, compte)
    if ajoute := f["ajouter"]:
        r.html(pages.composition_institution(compte, r.jeton, f, "reglages", ("bon", "Une ligne est ajoutée."), ajoute))
        return
    vers = f["vers"]
    choix = lire_saisie(PIECES, f)
    try:
        pieces_de(choix)
        if vers == "creer":
            g.composer_institution(compte, choix, lire_saisie(reglages(choix), f))
            pages.mots[compte] = "Les règles sont gardées. Il reste à créer l'institution : sa fiche et son premier bureau"
            r.vers("/association")
        else:
            r.html(pages.composition_institution(compte, r.jeton, f, vers if vers in ETAPES else "pieces"))
    except Irregularite as e:
        # Back to the page where it can be put right.
        try:
            pieces_de(choix)
            avant = "reglages" if vers in ("relire", "creer") else "pieces"
        except Irregularite:
            avant = "pieces"
        r.html(pages.composition_institution(compte, r.jeton, f, avant, ("", f"{e}.")), HTTPStatus.CONFLICT)


@routes("GET", r"/institution/(statuts|assemblee|decisions)\.toml")
def _fichier(r: Requete, nom: str) -> None:
    r.lecteur()
    if (texte := r.app.pages.fichier_institution(nom)) is None:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Aucune règle n'est composée ici")
    r.fichier(texte, "application/toml", f"{nom}.toml")
