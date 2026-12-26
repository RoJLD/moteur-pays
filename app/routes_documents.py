"""The addresses of documents, and of the search."""

from http import HTTPStatus
from urllib.parse import quote

from app.serveur import Refus, Requete, routes
from modules.reglement import Irregularite


@routes("GET", r"/recherche")
def _recherche(r: Requete) -> None:
    r.html(r.app.pages.recherche(r.lecteur(), r.question("q")))


def _prevus(r: Requete) -> str:
    compte = r.lecteur()
    if r.app.g.etat.conservation is None:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Les règles de ce groupe ne prévoient pas les documents")
    return compte


@routes("GET", r"/documents")
def _documents(r: Requete) -> None:
    r.html(r.app.pages.documents(_prevus(r), r.jeton))


@routes("POST", r"/documents")
def _verser(r: Requete) -> None:
    compte, f = r.auteur(), r.formulaire
    nom, contenu = f.fichiers.get("fichier", ("", b""))
    try:
        code = r.app.g.verser(compte, f["titre"], f["serie"], f.jour("depart"), nom, contenu)
    except Irregularite as e:
        if r.app.g.etat.conservation is None:
            raise
        saisie = {k: f[k] for k in ("titre", "serie", "depart")}
        r.html(
            r.app.pages.documents(compte, r.jeton, saisie, ("", f"{e}. Choisissez à nouveau le fichier.")), HTTPStatus.CONFLICT
        )
    else:
        r.vers(f"/documents/{code}")


@routes("POST", r"/documents/verifier")
def _verifier(r: Requete) -> None:
    r.auteur()
    compte = _prevus(r)
    nom, contenu = r.formulaire.fichiers.get("fichier", ("", b""))
    r.html(r.app.pages.verification(compte, contenu, nom))


@routes("GET", r"/documents/(D\d+)")
def _document(r: Requete, code: str) -> None:
    compte = r.lecteur()
    r.html(r.app.pages.document(compte, r.jeton, r.app.g.document(compte, code)))


@routes("GET", r"/documents/(D\d+)/fichier")
def _fichier(r: Requete, code: str) -> None:
    compte = r.lecteur()
    d, contenu = r.app.g.document(compte, code), r.app.g.lire_document(compte, code)
    # Always as a download: whatever is inside never runs as a page of this app.
    r._repondre(
        HTTPStatus.OK,
        contenu,
        "application/octet-stream",
        Content_Disposition=f"attachment; filename*=UTF-8''{quote(d.fichier, safe='')}",
    )


@routes("GET", r"/documents/(D\d+)/preuve\.json")
def _preuve(r: Requete, code: str) -> None:
    r.fichier(r.app.g.preuve(r.lecteur(), code), "application/json", f"preuve-{code}.json")


@routes("POST", r"/documents/(D\d+)/(dater|geler|eliminer)")
def _agir(r: Requete, code: str, action: str) -> None:
    f, g, compte = r.formulaire, r.app.g, r.auteur()
    if action == "eliminer" and f["certain"] != "oui":
        raise Irregularite("Cochez la case pour confirmer")
    {
        "dater": lambda: g.dater_document(compte, code, f.jour("depart")),
        "geler": lambda: g.geler(compte, code, f["motif"]),
        "eliminer": lambda: g.eliminer(compte, code),
    }[action]()
    r.vers(f"/documents/{code}")
