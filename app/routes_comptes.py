"""The addresses of the books."""

from http import HTTPStatus

from app.comptes import FORMES
from app.saisie import lire_saisie, nombre_lignes
from app.serveur import Refus, Requete, routes
from modules.comptabilite.etats import rediger
from modules.registres.champs import LISTE
from modules.reglement import Irregularite


def _prevus(r: Requete) -> str:
    compte = r.lecteur()
    if r.app.g.etat.regles_comptables is None:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Les règles de ce groupe ne prévoient pas les comptes")
    return compte


@routes("GET", r"/comptes(?:/(\d{4}))?")
def _comptes(r: Requete, annee: str | None) -> None:
    r.html(r.app.pages.page_comptes(_prevus(r), int(annee) if annee else None))


@routes("GET", r"/comptes/(\d{4})/comptes\.md")
def _telecharger(r: Requete, annee: str) -> None:
    c = r.app.g.comptes(_prevus(r))
    c.exercice(int(annee))
    r.fichier(rediger(c, int(annee)), "text/markdown", f"comptes-{annee}.md")


@routes("GET", r"/comptes/(\d{4})/livre")
def _livre(r: Requete, annee: str) -> None:
    compte = _prevus(r)
    if not r.app.g.tient_les_comptes(compte):
        raise Refus(HTTPStatus.FORBIDDEN, "Accès réservé", "Le détail est lu par les personnes qui tiennent les comptes")
    r.html(r.app.pages.livre(compte, int(annee)))


def _forme(r: Requete, compte: str, code: str) -> None:
    if code not in FORMES:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
    if code not in r.app.g.formes(compte):
        raise Irregularite("Votre rôle ne le permet pas, ou il n'y a rien à faire ici pour l'instant")


@routes("GET", r"/comptes/([a-z-]+)")
def _operation(r: Requete, code: str) -> None:
    compte = _prevus(r)
    _forme(r, compte, code)
    r.html(r.app.pages.operation(compte, r.jeton, code, sur=r.question("sur")))


@routes("POST", r"/comptes/([a-z-]+)")
def _inscrire(r: Requete, code: str) -> None:
    compte, f, g = r.auteur(), r.formulaire, r.app.g
    _forme(r, compte, code)
    champs = FORMES[code].champs(g.comptes(compte))
    s, lignes = lire_saisie(champs, f), {c.code: nombre_lignes(f, c.code) for c in champs if c.type == LISTE}
    if f["ajouter"] in lignes:
        lignes[f["ajouter"]] += 1
        r.html(r.app.pages.operation(compte, r.jeton, code, s, lignes, message=("bon", "Une ligne est ajoutée.")))
        return
    try:
        g.ecrire_comptes(compte, code, s)
    except Irregularite as e:
        r.html(r.app.pages.operation(compte, r.jeton, code, s, lignes, message=("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.vers("/comptes")
