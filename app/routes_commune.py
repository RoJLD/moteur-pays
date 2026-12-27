"""The addresses of the town hall."""

from datetime import date
from http import HTTPStatus

from app.commune import GUICHETS, IMPOSSIBLE
from app.gestes import traiter
from app.gestes_commune import gestes_du_guichet
from app.serveur import Refus, Requete, routes
from modules.comptabilite.etats import rediger
from modules.reglement import Irregularite

OU = f"({'|'.join(GUICHETS)})"
NUMERO = r"([A-Za-z][A-Za-z0-9-]*\d)"  # a sitting, an act, a contract: it always ends with a digit
OBJET = rf"(?:/({NUMERO[1:-1]}|titulaire|contractuel|[a-z]+(?=/presences)))?"
ACTE = r"([a-z][a-z-]*[a-z])"


@routes("POST", r"/commune/regles")
def _ouvrir_commune(r: Requete) -> None:
    r.app.g.ouvrir_commune(r.auteur(), r.formulaire["code"], r.formulaire["nom"])
    r.vers("/commune")


@routes("GET", r"/commune")
def _commune(r: Requete) -> None:
    r.html(r.app.pages.commune(r.lecteur()))


@routes("GET", r"/commune/comptes/(\d{4})")
def _exercice(r: Requete, annee: str) -> None:
    r.html(r.app.pages.commune_comptes(r.lecteur(), int(annee)))


@routes("GET", r"/commune/comptes/(\d{4})/livre")
def _livre_communal(r: Requete, annee: str) -> None:
    compte = r.lecteur()
    if not r.app.g.sert(compte, "comptes"):
        raise Refus(HTTPStatus.FORBIDDEN, "Accès réservé", "Le détail est lu par les personnes qui tiennent les comptes")
    r.html(r.app.pages.commune_livre(compte, int(annee)))


@routes("GET", r"/commune/comptes/(\d{4})/comptes\.md")
def _telecharger_comptes(r: Requete, annee: str) -> None:
    c = r.app.g.guichet(r.lecteur(), "comptes").c.comptes
    c.exercice(int(annee))
    r.fichier(rediger(c, int(annee)), "text/markdown", f"comptes-commune-{annee}.md")


@routes("GET", r"/commune/personnel/(contrat-\d+)/bulletins/(\d{4})-(0[1-9]|1[0-2])")
def _bulletin_communal(r: Requete, code: str, annee: str, mois: str) -> None:
    r.html(r.app.pages.commune_bulletin(r.lecteur(), code, date(int(annee) or 1, int(mois), 1)))


@routes("GET", rf"/commune/{OU}(?:/{NUMERO})?")
def _guichet(r: Requete, ou: str, objet: str | None) -> None:
    p, compte = r.app.pages, r.lecteur()
    entrees = {
        "conseil": p.commune_conseil, "actes": p.commune_actes, "comptes": lambda qui: p.commune_comptes(qui, None),
        "biens": p.commune_biens, "personnel": p.commune_personnel, "etat-civil": p.commune_etat_civil,
        "services": p.commune_services, "courrier": p.commune_courrier,
    }  # fmt: skip
    fiches = {
        "conseil": p.commune_seance, "actes": p.commune_acte, "biens": p.commune_bien, "personnel": p.commune_contrat,
        "etat-civil": p.commune_acte_civil, "services": p.commune_famille,
    }  # fmt: skip
    if objet and ou not in fiches:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
    r.html(fiches[ou](compte, objet) if objet else entrees[ou](compte))


def _preparer(r: Requete, compte: str, ou: str, objet: str, acte: str):
    """The form, what it asks, how to show it, and where to go next."""
    g = r.app.g
    x = g.guichet(compte, ou, objet)
    if acte not in gestes_du_guichet(ou, x):
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
    if (geste := g.gestes_commune(compte, ou, x).get(acte)) is None:
        raise Irregularite(IMPOSSIBLE)
    base = f"/commune/{ou}"
    a_sa_page = objet.startswith(("contrat-", "bien-", "CM-", "famille-")) or ou in ("actes", "etat-civil")
    retour = f"{base}/{objet}" if objet and a_sa_page and acte != "effacement" else base

    def montrer(**plus) -> str:
        dans = '<p><button name="simuler" value="oui">Voir les bulletins, sans rien établir</button></p>' if acte == "paie" else ""  # fmt: skip
        chemin = f"{base}/{objet}/{acte}" if objet else f"{base}/{acte}"
        return r.app.pages.page_geste(
            compte, r.jeton, geste, x, chemin, (retour, "Revenir sans rien faire"), "/commune", dans=dans, **plus
        )

    return x, geste.champs(x), montrer, retour


@routes("GET", rf"/commune/{OU}{OBJET}/{ACTE}")
def _geste_communal(r: Requete, ou: str, objet: str | None, acte: str) -> None:
    r.html(_preparer(r, r.lecteur(), ou, objet or "", acte)[2](sur=r.question("sur")))


@routes("POST", rf"/commune/{OU}{OBJET}/{ACTE}")
def _agir_en_mairie(r: Requete, ou: str, objet: str | None, acte: str) -> None:
    compte, g, pages, objet = r.auteur(), r.app.g, r.app.pages, objet or ""
    x, champs, montrer, retour = _preparer(r, compte, ou, objet, acte)

    def essayer(s: dict) -> str | None:
        if ou == "etat-civil" and acte == "copie":
            return pages.copie_d_acte(compte, objet, g.delivrer_copie(compte, objet, s))
        if acte == "paie" and r.formulaire["simuler"]:
            return montrer(saisie=s, avant=pages.essai_paie(x.bureau, *g.essayer_paie_communale(compte, s)))
        return None

    traiter(r, compte, champs, montrer, lambda s: (retour, g.agir_commune(compte, ou, objet, acte, s)), essayer)
