"""The addresses of the town hall."""

from datetime import date
from http import HTTPStatus

from app.abonnements import estimer
from app.commune import GUICHETS, IMPOSSIBLE, PLUS
from app.gestes import traiter, verifier_saisie
from app.gestes_commune import GESTES_OUVERTURE, gestes_du_guichet
from app.saisie import lire_nombre
from app.serveur import Refus, Requete, routes
from app.urbanisme import essayer_projet, essayer_taxe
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


@routes("GET", r"/commune/abonnements/comptes-reels")
def _comptes_reels(r: Requete) -> None:
    lus = [lire_nombre(r.question(k).replace("\u2212", "-") or "0") for k in ("trouver", "elasticite")]
    faute = ""
    if any(isinstance(x, str) for x in lus):
        lus, faute = [0, 0], "Écrivez deux nombres"
    elif lus[1] <= -1:
        lus[0], faute = 0, "Au-delà de −1, un prix plus haut rapporte moins : le calcul n'a pas de réponse"
    r.html(r.app.pages.comptes_reels(r.lecteur(), *lus, faute))


@routes("GET", rf"/commune/{OU}(?:/{NUMERO})?")
def _guichet(r: Requete, ou: str, objet: str | None) -> None:
    p, compte = r.app.pages, r.lecteur()
    entrees = {
        "conseil": p.commune_conseil, "actes": p.commune_actes, "comptes": lambda qui: p.commune_comptes(qui, None),
        "biens": p.commune_biens, "personnel": p.commune_personnel, "etat-civil": p.commune_etat_civil,
        "services": p.commune_services, "courrier": p.commune_courrier, "urbanisme": p.commune_urbanisme,
        "abonnements": p.commune_abonnements,
    }  # fmt: skip
    fiches = {
        "conseil": p.commune_seance, "actes": p.commune_acte, "biens": p.commune_bien, "personnel": p.commune_contrat,
        "etat-civil": p.commune_acte_civil, "services": p.commune_famille, "urbanisme": p.commune_terrain,
        "abonnements": p.commune_abonne,
    }  # fmt: skip
    if objet and ou not in fiches:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
    r.html(fiches[ou](compte, objet) if objet else entrees[ou](compte))


# What a form can show without keeping anything: the words on its button. An estimate has nothing else to do.
ESSAIS = {
    ("personnel", "paie"): "Voir les bulletins, sans rien établir",
    ("urbanisme", "projet"): "Voir ce que dit le plan, sans rien déposer",
}


def _calcul_seul(ou: str, acte: str) -> bool:
    return ou in ("urbanisme", "abonnements") and acte.startswith("estimation")


def _preparer(r: Requete, compte: str, ou: str, objet: str, acte: str):
    """The form, what it asks, how to show it, and where to go next."""
    g = r.app.g
    x = g.guichet(compte, ou, objet)
    if acte not in gestes_du_guichet(ou, x):
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
    if (geste := g.gestes_commune(compte, ou, x).get(acte)) is None:
        raise Irregularite(IMPOSSIBLE)
    base = f"/commune/{ou}"
    a_sa_page = objet.startswith(("contrat-", "bien-", "CM-", "famille-")) or ou in ("actes", "etat-civil", *PLUS)
    retour = f"{base}/{objet}" if objet and a_sa_page and acte != "effacement" else base
    if acte in GESTES_OUVERTURE:
        retour = "/commune"

    def montrer(**plus) -> str:
        dans = f'<p><button name="simuler" value="oui">{mot}</button></p>' if (mot := ESSAIS.get((ou, acte))) else ""
        chemin = f"{base}/{objet}/{acte}" if objet else f"{base}/{acte}"
        return r.app.pages.page_geste(
            compte, r.jeton, geste, x, chemin, (retour, "Revenir sans rien faire"), "/commune", dans=dans,
            bouton="Calculer" if _calcul_seul(ou, acte) else "Déposer" if acte == "projet" else "Enregistrer", **plus
        )  # fmt: skip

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
        if _calcul_seul(ou, acte):
            v = verifier_saisie(champs, s)
            if ou == "urbanisme":
                return montrer(saisie=s, avant=pages.essai_taxe(x, essayer_taxe(x, v)))
            return montrer(saisie=s, avant=pages.essai_facture(*estimer(x, acte.removeprefix("estimation-"), v)))
        if (ou, acte) not in ESSAIS or not r.formulaire["simuler"]:
            return None
        if ou == "urbanisme":
            return montrer(saisie=s, avant=pages.essai_projet(x, *essayer_projet(x, verifier_saisie(champs, s))))
        return montrer(saisie=s, avant=pages.essai_paie(x.bureau, *g.essayer_paie_communale(compte, s)))

    traiter(r, compte, champs, montrer, lambda s: (retour, g.agir_commune(compte, ou, objet, acte, s)), essayer)
