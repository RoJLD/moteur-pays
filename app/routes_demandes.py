"""The addresses of requests."""

import re
from http import HTTPStatus
from urllib.parse import quote

from app.demandes import Envoi
from app.saisie import lire_nombre, lire_saisie, nombre_lignes
from app.serveur import Formulaire, Refus, Requete, routes
from modules.registres.champs import LISTE
from modules.reglement import Irregularite

DEMARCHE, DEMANDE = r"/demarches/([a-z0-9-]+)", r"/demandes/(N\d+)"


def _envois(f: Formulaire) -> list[Envoi]:
    """An empty name is a field where no file was chosen."""
    return [Envoi(k.removeprefix("piece."), nom, x) for k, (nom, x) in f.fichiers.items() if k.startswith("piece.") and nom]


@routes("GET", r"/demandes")
def _demandes(r: Requete) -> None:
    compte = r.lecteur()
    if not r.app.g.demandes_prevues():
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Les règles de ce groupe ne prévoient pas les demandes")
    r.html(r.app.pages.demandes(compte, r.jeton))


@routes("POST", r"/demarches")
def _ouvrir(r: Requete) -> None:
    r.app.g.ouvrir_demarche(r.auteur(), r.formulaire["code"])
    r.vers("/demandes")


@routes("POST", DEMARCHE + r"/fermer")
def _fermer(r: Requete, code: str) -> None:
    r.app.g.fermer_demarche(r.auteur(), code)
    r.vers("/demandes")


@routes("GET", DEMARCHE)
def _demarche(r: Requete, code: str) -> None:
    compte, ia = r.lecteur(), r.question("ia")
    saisie = r.app.g.reponses_ia(compte, int(ia), code) if ia.isdecimal() else None
    message = ("", "Ces réponses viennent d'une IA. Vérifiez-les une par une avant d'envoyer.") if saisie else None
    r.html(r.app.pages.demarche(compte, r.jeton, code, saisie, message=message))


@routes("POST", DEMARCHE)
def _deposer(r: Requete, code: str) -> None:
    compte, f, g = r.auteur(), r.formulaire, r.app.g
    champs = g.demarche(code).demarche.champs
    envois = _envois(f)
    s, lignes = lire_saisie(champs, f), {c.code: nombre_lignes(f, c.code) for c in champs if c.type == LISTE}
    choisir = " Choisissez à nouveau vos fichiers." if envois else ""
    try:
        if f["ajouter"] in lignes:
            lignes[f["ajouter"]] += 1
            message = ("bon", "Une ligne est ajoutée." + choisir)
            r.html(r.app.pages.demarche(compte, r.jeton, code, s, lignes, message=message))
            return
        if f["simuler"]:
            examen = g.simuler(code, {k: v for k, v in s.items() if v not in (None, [])})
            message = ("bon", choisir.strip()) if choisir else None
            r.html(r.app.pages.demarche(compte, r.jeton, code, s, lignes, examen, message))
            return
        demande = g.deposer_demande(compte, code, s, envois)
    except Irregularite as e:
        r.html(r.app.pages.demarche(compte, r.jeton, code, s, lignes, message=("", f"{e}.{choisir}")), HTTPStatus.CONFLICT)
    else:
        r.vers(f"/demandes/{demande}")


@routes("GET", DEMANDE)
def _demande(r: Requete, code: str) -> None:
    compte = r.lecteur()
    r.html(r.app.pages.demande(compte, r.jeton, code, r.app.g.ouvrir_demande(compte, code)))


@routes("GET", DEMANDE + r"/fichiers/(\d{1,9})")
def _fichier(r: Requete, code: str, numero: str) -> None:
    nom, contenu = r.app.g.lire_piece(r.lecteur(), code, int(numero))
    # Always as a download: whatever is inside never runs as a page of this app.
    disposition = f"attachment; filename*=UTF-8''{quote(nom, safe='')}"
    r._repondre(HTTPStatus.OK, contenu, "application/octet-stream", Content_Disposition=disposition)


@routes("POST", DEMANDE + r"/(pieces|retirer|recours|demander|etape|decider|reponse)")
def _agir(r: Requete, code: str, action: str) -> None:
    compte, f, g = r.auteur(), r.formulaire, r.app.g
    if action == "retirer" and f["certain"] != "oui":
        raise Irregularite("Cochez la case pour confirmer")
    if action == "reponse" and f["succes"] not in ("oui", "non"):
        raise Irregularite("Choisissez une réponse au recours")
    if action == "pieces":
        g.fournir_pieces(compte, code, _envois(f))
    elif action == "retirer":
        g.retirer_demande(compte, code)
    elif action == "recours":
        g.contester(compte, code, f["recours"], f["motif"])
    elif action == "demander":
        g.demander_pieces(compte, code, f.tous("piece"), f.jour("limite"))
    elif action == "etape":
        g.franchir_etape(compte, code, f["etape"], f["avis"])
    elif action == "reponse":
        g.repondre_au_recours(compte, code, f["recours"], f["succes"] == "oui", f["motif"])
    else:
        montant = lire_nombre(f["montant"]) if re.search(r"\S", f["montant"]) and f["sens"] == "accord" else None
        if isinstance(montant, str):
            raise Irregularite("Ce montant n'est pas lisible")
        g.decider_demande(compte, code, f["sens"], f["motif"], montant)
    r.vers(f"/demandes/{code}")
