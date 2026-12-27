"""The addresses of the readings of the registers, and of the health record of the trial."""

from app.gestes import Geste, traiter
from app.sante import CONSULTER, DEPOSER, PATIENT
from app.serveur import Requete, routes
from modules.reglement import Irregularite

PATIENTE = r"/sante/(p_[0-9a-f]{12})"


@routes("GET", r"/echanges")
def _echanges(r: Requete) -> None:
    r.html(r.app.pages.echanges(r.lecteur(), r.jeton))


@routes("POST", r"/echanges/regles")
def _relier(r: Requete) -> None:
    r.app.g.ouvrir_echanges(r.auteur(), r.formulaire["code"])
    r.vers("/echanges")


@routes("POST", r"/echanges/signaler")
def _signaler(r: Requete) -> None:
    compte, f = r.auteur(), r.formulaire
    r.app.g.signaler_lecture(compte, f["code"], f["motif"])
    r.app.pages.mots[compte] = "Votre signalement est noté. Une autre personne que celle qui a lu doit y répondre"
    r.vers("/echanges")


@routes("POST", r"/echanges/repondre")
def _repondre(r: Requete) -> None:
    r.app.g.repondre_lecture(r.auteur(), r.formulaire["code"], r.formulaire["motif"])
    r.vers("/echanges")


@routes("POST", r"/demandes/(N\d+)/registres")
def _lire_registres(r: Requete, code: str) -> None:
    compte, g = r.auteur(), r.app.g
    x, lue = g.lire_registres(compte, code, r.formulaire["lecture"])
    r.html(r.app.pages.lecture_faite(compte, code, x, lue, g.demande(compte, code).evenements[0]["reponses"]))


@routes("POST", r"/demarches/([a-z0-9-]+)/remplir")
def _remplir_demande(r: Requete, code: str) -> None:
    compte = r.auteur()
    saisie = r.app.g.remplir_demande(compte, code)
    message = ("bon", "Rempli avec ce que disent les registres. Corrigez ce qui a changé avant d'envoyer.")
    r.html(r.app.pages.demarche(compte, r.jeton, code, saisie, message=message))


# --- The health record of the trial


@routes("GET", r"/sante")
def _sante(r: Requete) -> None:
    r.html(r.app.pages.sante(r.lecteur(), r.jeton))


@routes("POST", r"/sante/repondre")
def _repondre_sante(r: Requete) -> None:
    r.app.g.repondre_sante(r.auteur(), r.formulaire["code"], r.formulaire["motif"])
    r.vers("/sante")


def _geste(r: Requete, compte: str, geste: Geste, patient: str | None, action: str):
    """The page of a form, ready to be shown again with what was typed."""
    x = r.app.g.chevet(compte, patient)
    retour = (f"/sante/{patient}", "Revenir au dossier") if patient else ("/sante", "Dossier de santé")
    return lambda **plus: r.app.pages.page_geste(
        compte, r.jeton, geste, x, action, retour, "/sante", bouton="Lire" if geste is CONSULTER else "Enregistrer", **plus
    )


def _du_patient(nom: str) -> Geste:
    if nom not in PATIENT:
        raise Irregularite("Cette page n'existe pas")
    return PATIENT[nom]


@routes("GET", r"/sante/moi/([a-z]+)")
def _page_moi(r: Requete, nom: str) -> None:
    r.html(_geste(r, r.lecteur(), _du_patient(nom), None, f"/sante/moi/{nom}")())


@routes("POST", r"/sante/moi/([a-z]+)")
def _agir_moi(r: Requete, nom: str) -> None:
    compte, g, geste = r.auteur(), r.app.g, _du_patient(nom)
    traiter(
        r, compte, geste.champs(g.chevet(compte)), _geste(r, compte, geste, None, f"/sante/moi/{nom}"),
        lambda s: ("/sante", g.agir_sante(compte, geste, None, s)),
    )  # fmt: skip


@routes("GET", PATIENTE)
def _patient(r: Requete, patient: str) -> None:
    compte = r.lecteur()
    r.html(r.app.pages.patient(compte, r.app.g.chevet(compte, patient)))


@routes("GET", PATIENTE + r"/(lire|ajouter)")
def _page_pro(r: Requete, patient: str, quoi: str) -> None:
    r.html(_geste(r, r.lecteur(), CONSULTER if quoi == "lire" else DEPOSER, patient, f"/sante/{patient}/{quoi}")())


@routes("POST", PATIENTE + r"/(lire|ajouter)")
def _agir_pro(r: Requete, patient: str, quoi: str) -> None:
    compte, g = r.auteur(), r.app.g
    geste = CONSULTER if quoi == "lire" else DEPOSER
    x = g.chevet(compte, patient)

    def lire(s: dict) -> str | None:
        return r.app.pages.patient(compte, x, g.agir_sante(compte, geste, patient, s)) if geste is CONSULTER else None

    traiter(
        r, compte, geste.champs(x), _geste(r, compte, geste, patient, f"/sante/{patient}/{quoi}"),
        lambda s: (f"/sante/{patient}", g.agir_sante(compte, geste, patient, s)), lire,
    )  # fmt: skip
