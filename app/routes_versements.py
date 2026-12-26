"""The addresses of the payments that follow a request."""

from http import HTTPStatus

from app.routes_demandes import DEMANDE
from app.saisie import lire_nombre, lire_saisie, nombre_lignes
from app.serveur import Requete, routes
from modules.registres.champs import LISTE
from modules.reglement import Irregularite


@routes("GET", DEMANDE + r"/declaration")
def _declaration(r: Requete, code: str) -> None:
    r.html(r.app.pages.declaration(r.lecteur(), r.jeton, code))


@routes("POST", DEMANDE + r"/declaration")
def _declarer(r: Requete, code: str) -> None:
    compte, f, g = r.auteur(), r.formulaire, r.app.g
    champs = g._la_sienne(compte, code).demarche.champs
    s, lignes = lire_saisie(champs, f), {c.code: nombre_lignes(f, c.code) for c in champs if c.type == LISTE}
    if f["ajouter"] in lignes:
        lignes[f["ajouter"]] += 1
        page = r.app.pages.declaration(compte, r.jeton, code, s, lignes, f["depuis"], ("bon", "Une ligne est ajoutée."))
        r.html(page)
        return
    try:
        g.declarer_changement(compte, code, s, f.jour("depuis"))
    except Irregularite as e:
        page = r.app.pages.declaration(compte, r.jeton, code, s, lignes, f["depuis"], ("", f"{e}."))
        r.html(page, HTTPStatus.CONFLICT)
    else:
        r.vers(f"/demandes/{code}")


@routes("POST", DEMANDE + r"/(versements|arret|contestation|trop-percu)")
def _suivre(r: Requete, code: str, action: str) -> None:
    compte, f, g = r.auteur(), r.formulaire, r.app.g
    if action == "versements":
        g.noter_versements(compte, code)
    elif action == "arret":
        g.arreter_versements(compte, code, f.jour("mois"), f["motif"])
    elif action == "contestation":
        g.contester_trop_percu(compte, code, f["dette"], f["motif"])
    else:
        montant = lire_nombre(f["montant"])
        if isinstance(montant, str):
            raise Irregularite("Ce montant n'est pas lisible")
        g.traiter_trop_percu(compte, code, f["dette"], f["geste"], montant, f["motif"])
    r.vers(f"/demandes/{code}")
