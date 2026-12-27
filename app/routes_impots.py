"""The addresses of taxes."""

from http import HTTPStatus

from app.gestes import lire_geste, traiter
from app.impots import APPEL, GESTES_IMPOTS, champs_douane, taxer
from app.pages_impots import titre_objet
from app.serveur import Refus, Requete, routes
from modules.reglement import Irregularite

COMPTE = r"/impots/(I\d+|moi)"
GESTE = COMPTE + r"/([A-Za-z0-9-]+(?:\.[0-9T-]+)?)/([a-z-]+)"
IMPOT = r"([a-z][a-z0-9-]*)"


@routes("GET", r"/impots")
def _impots(r: Requete) -> None:
    r.html(r.app.pages.impots(r.lecteur(), r.jeton))


@routes("POST", r"/impots")
def _ouvrir(r: Requete) -> None:
    r.app.g.ouvrir_impot(r.auteur(), r.formulaire["code"])
    r.vers("/impots")


@routes("POST", rf"/impots/{IMPOT}/fermer")
def _fermer(r: Requete, code: str) -> None:
    r.app.g.fermer_impot(r.auteur(), code)
    r.vers("/impots")


@routes("GET", r"/impots/demande")
def _demande(r: Requete) -> None:
    compte = r.lecteur()
    r.html(_page_appel(r, compte, r.app.g.appel_fiscal(compte)))


def _page_appel(r: Requete, compte: str, x, **plus) -> str:
    return r.app.pages.page_geste(compte, r.jeton, APPEL, x, "/impots/demande", ("/impots", "Tous les impôts"), "/impots", **plus)


@routes("POST", r"/impots/demande")
def _demander(r: Requete) -> None:
    compte, g = r.auteur(), r.app.g
    x = g.appel_fiscal(compte)

    def faire(s: dict) -> tuple[str, str | None]:
        numero, mot = g.appeler_declaration(compte, s)
        return f"/impots/{numero}", mot

    traiter(r, compte, APPEL.champs(x), lambda **plus: _page_appel(r, compte, x, **plus), faire)


@routes("GET", r"/impots/douane")
def _douane(r: Requete) -> None:
    r.html(r.app.pages.douane(r.lecteur(), r.jeton, next(iter(r.app.g.douanes()))))


@routes("POST", rf"/impots/douane/{IMPOT}")
def _taxer(r: Requete, code: str) -> None:
    compte, regles = r.auteur(), r.app.g.douanes().get(code)
    if regles is None:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Aucune règle de douane ne porte ce nom")
    s, lignes, ajoute = lire_geste(champs_douane(regles), r.formulaire)
    if ajoute:
        r.html(r.app.pages.douane(compte, r.jeton, code, s, lignes, message=("bon", "Une ligne est ajoutée.")))
        return
    try:
        resultat = taxer(regles, s)
    except Irregularite as e:
        r.html(r.app.pages.douane(compte, r.jeton, code, s, lignes, message=("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.html(r.app.pages.douane(compte, r.jeton, code, s, lignes, resultat))


@routes("GET", COMPTE)
def _compte(r: Requete, numero: str) -> None:
    r.html(r.app.pages.compte_fiscal(r.lecteur(), numero))


def _preparer(r: Requete, compte: str, numero: str, objet: str, acte: str):
    g = r.app.g
    vue = g.compte_fiscal(compte, numero)
    x = g.dossier_fiscal(vue, objet)
    if acte not in GESTES_IMPOTS[x.genre]:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
    geste = g.gestes_impot(vue, x).get(acte)
    if geste is None:
        raise Irregularite("Votre rôle ne le permet pas, ou il n'y a rien à faire ici pour l'instant")

    def montrer(examen=None, **plus) -> str:
        base = f"/impots/{numero}"
        avant = f"<p>{titre_objet(x)}.</p>"
        if examen:
            avant += f'<div class="lavis" role="status" id="resultat"><h2>Ce que donnent vos réponses</h2>{r.app.pages._examen(examen)}<p>Rien n\'a été envoyé ni gardé.</p></div>'
        essai = (
            '<p><button name="simuler" value="oui">Voir le calcul, sans rien envoyer</button></p>'
            if acte == "declaration"
            else ""
        )
        return r.app.pages.page_geste(
            compte,
            r.jeton,
            geste,
            x,
            f"{base}/{objet}/{acte}",
            (base, "Revenir sans rien faire"),
            "/impots",
            avant=avant,
            dans=essai,
            **plus,
        )

    return geste.champs(x), montrer


@routes("GET", GESTE)
def _geste(r: Requete, numero: str, objet: str, acte: str) -> None:
    r.html(_preparer(r, r.lecteur(), numero, objet, acte)[1]())


@routes("POST", GESTE)
def _agir(r: Requete, numero: str, objet: str, acte: str) -> None:
    compte, g = r.auteur(), r.app.g
    champs, montrer = _preparer(r, compte, numero, objet, acte)

    def simuler(s: dict) -> str | None:
        return montrer(g.simuler_impot(compte, objet, s), saisie=s) if acte == "declaration" and r.formulaire["simuler"] else None

    traiter(r, compte, champs, montrer, lambda s: (f"/impots/{numero}", g.agir_impot(compte, numero, objet, acte, s)), simuler)
