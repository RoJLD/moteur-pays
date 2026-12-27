"""The addresses of the staff, of goods, and of what else the group does."""

from datetime import date
from http import HTTPStatus

from app.biens import GESTES_BIEN, GESTES_BIENS
from app.gestes import traiter
from app.personnel import REGLER, gestes_de
from app.serveur import Refus, Requete, routes
from modules.reglement import Irregularite

IMPOSSIBLE = "Votre rôle ne le permet pas, ou il n'y a rien à faire ici pour l'instant"
CODE = r"([a-z][a-z0-9-]*)"
OBJET = r"(?:/([a-z][a-z0-9-]*-[a-z0-9-]+))?"  # a contract, a leave, a post, a kind of pay or a good; nothing for the whole


@routes("GET", r"/activites")
def _activites(r: Requete) -> None:
    r.html(r.app.pages.activites(r.lecteur(), r.jeton))


@routes("POST", r"/personnel/regles")
def _ouvrir_paie(r: Requete) -> None:
    r.app.g.ouvrir_paie(r.auteur(), r.formulaire["code"])
    r.vers("/personnel/employeur")


@routes("POST", r"/biens/regles")
def _ouvrir_biens(r: Requete) -> None:
    r.app.g.ouvrir_biens(r.auteur(), r.formulaire["code"])
    r.vers("/biens")


def _page_employeur(r: Requete, compte: str, **plus) -> str:
    r.app.g._exiger(compte, "organiser")
    retour = ("/activites", "Ce que fait le groupe")
    return r.app.pages.page_geste(compte, r.jeton, REGLER, r.app.g.etat, "/personnel/employeur", retour, "/personnel", **plus)


@routes("GET", r"/personnel/employeur")
def _employeur(r: Requete) -> None:
    r.html(_page_employeur(r, r.lecteur()))


@routes("POST", r"/personnel/employeur")
def _regler(r: Requete) -> None:
    compte, g = r.auteur(), r.app.g

    def faire(s: dict) -> tuple[str, None]:
        g.regler_paie(compte, s)
        return "/activites", None

    traiter(r, compte, REGLER.champs(g.etat), lambda **plus: _page_employeur(r, compte, **plus), faire)


@routes("GET", r"/personnel")
def _personnel(r: Requete) -> None:
    r.html(r.app.pages.personnel(r.lecteur()))


@routes("GET", r"/personnel/(contrat-\d+)")
def _contrat(r: Requete, code: str) -> None:
    r.html(r.app.pages.contrat(r.lecteur(), code))


@routes("GET", r"/personnel/(contrat-\d+)/bulletins/(\d{4})-(0[1-9]|1[0-2])")
def _bulletin(r: Requete, code: str, annee: str, mois: str) -> None:
    r.html(r.app.pages.bulletin(r.lecteur(), code, date(int(annee) or 1, int(mois), 1)))


@routes("GET", r"/biens")
def _biens(r: Requete) -> None:
    r.html(r.app.pages.biens(r.lecteur()))


@routes("GET", r"/biens/(bien-\d+)")
def _bien(r: Requete, code: str) -> None:
    r.html(r.app.pages.bien(r.lecteur(), code))


def _preparer(r: Requete, compte: str, ou: str, objet: str, acte: str):
    """The form, what it asks, how to show it, and where to go next."""
    g = r.app.g
    if ou == "biens":
        x, connus = g.biens(compte, objet), GESTES_BIEN if objet else GESTES_BIENS
    else:
        x, connus = g.personnel(compte, objet), gestes_de(objet)
    if acte not in connus:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
    geste = (g.gestes_biens if ou == "biens" else g.gestes_personnel)(compte, x).get(acte)
    if geste is None:
        raise Irregularite(IMPOSSIBLE)
    base = f"/{ou}" + (f"/{objet}" if objet else "")
    a_sa_page = objet.startswith(("contrat-", "bien-")) and acte != "effacement"
    retour = base if a_sa_page else f"/{ou}"

    def montrer(**plus) -> str:
        dans = (
            '<p><button name="simuler" value="oui">Voir les bulletins, sans rien établir</button></p>' if acte == "paie" else ""
        )
        chemin = f"{base}/{acte}"
        return r.app.pages.page_geste(
            compte, r.jeton, geste, x, chemin, (retour, "Revenir sans rien faire"), f"/{ou}", dans=dans, **plus
        )

    return x, geste.champs(x), montrer, retour


@routes("GET", rf"/(personnel|biens){OBJET}/{CODE}")
def _geste(r: Requete, ou: str, objet: str | None, acte: str) -> None:
    r.html(_preparer(r, r.lecteur(), ou, objet or "", acte)[2]())


@routes("POST", rf"/(personnel|biens){OBJET}/{CODE}")
def _agir(r: Requete, ou: str, objet: str | None, acte: str) -> None:
    compte, g, objet = r.auteur(), r.app.g, objet or ""
    x, champs, montrer, retour = _preparer(r, compte, ou, objet, acte)

    def essayer(s: dict) -> str | None:
        if acte != "paie" or not r.formulaire["simuler"]:
            return None
        return montrer(saisie=s, avant=r.app.pages.essai_paie(x, *g.essayer_la_paie(compte, s)))

    agir = g.agir_biens if ou == "biens" else g.agir_personnel
    traiter(r, compte, champs, montrer, lambda s: (retour, agir(compte, objet, acte, s)), essayer)
