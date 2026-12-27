"""The addresses of the association."""

from http import HTTPStatus

from app.association import ACTES, a_piece
from app.gestes import lire_geste
from app.serveur import Formulaire, Refus, Requete, routes
from modules.deliberation.assemblees import rediger
from modules.reglement import Irregularite

ASSEMBLEE = r"/association/assemblees/(AG-\d{4}-\d\d-\d\d)"
ETAPES = ("presences", "votes", "relire")


def _prevue(r: Requete) -> str:
    compte = r.lecteur()
    if r.app.g.etat.statuts is None:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Ce groupe n'a ni association ni institution")
    return compte


@routes("GET", r"/association")
def _association(r: Requete) -> None:
    r.html(r.app.pages.page_association(_prevue(r)))


def _bureau(r: Requete) -> str:
    compte = _prevue(r)
    if not r.app.g.tient_l_association(compte):
        raise Refus(HTTPStatus.FORBIDDEN, "Accès réservé", f"La liste des membres est lue par le bureau de l'{r.app.g.sorte()}")
    return compte


@routes("GET", r"/association/membres")
def _membres(r: Requete) -> None:
    r.html(r.app.pages.membres_association(_bureau(r)))


@routes("GET", r"/association/membres/([a-z_]+-[0-9a-f]{12})")
def _membre(r: Requete, membre: str) -> None:
    r.html(r.app.pages.membre_association(_bureau(r), membre))


# --- Decisions, when they wait to be published


def _decisions(r: Requete) -> str:
    compte, g = _prevue(r), r.app.g
    if not g.fondee() or not a_piece(a := g.association(compte), "formalites") or not a.actes.entrees:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Aucune décision n'est enregistrée ici")
    if not g.membre_de(compte):
        raise Refus(HTTPStatus.FORBIDDEN, "Accès réservé", f"Les décisions sont lues par les membres de l'{g.sorte()}")
    return compte


@routes("GET", r"/association/decisions")
def _liste_decisions(r: Requete) -> None:
    r.html(r.app.pages.decisions_association(_decisions(r)))


@routes("GET", r"/association/decisions/([A-Z]+-\d{4}-\d{3})\.md")
def _texte_decision(r: Requete, numero: str) -> None:
    a = r.app.g.association(_decisions(r))
    if numero not in a.actes.actes():
        raise Refus(HTTPStatus.NOT_FOUND, "Décision introuvable", "Aucune décision ne porte ce numéro")
    r.fichier(r.app.pages.texte_decision(a, numero), "text/markdown", f"{numero}.md")


# --- Acts


def _acte(r: Requete, compte: str, code: str) -> None:
    if code not in ACTES:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
    if code not in r.app.g.actes_possibles(compte):
        raise Irregularite("Votre fonction ne le permet pas, ou il n'y a rien à faire ici pour l'instant")


def _page(r: Requete, compte: str, code: str, **plus) -> str:
    g = r.app.g
    retour, x = ("/association", f"Retour à l'{g.sorte()}"), g.atelier(compte)
    return r.app.pages.page_geste(
        compte, r.jeton, g.gestes_association()[code], x, f"/association/{code}", retour, "/association", **plus
    )


@routes("GET", r"/association/([a-z-]+)")
def _ouvrir(r: Requete, code: str) -> None:
    compte = _prevue(r)
    _acte(r, compte, code)
    r.html(_page(r, compte, code, sur=r.question("sur")))


@routes("POST", r"/association/([a-z-]+)")
def _agir(r: Requete, code: str) -> None:
    compte, g = r.auteur(), r.app.g
    _prevue(r)
    _acte(r, compte, code)
    s, lignes, ajoute = lire_geste(ACTES[code].champs(g.atelier(compte)), r.formulaire)
    if ajoute:
        r.html(_page(r, compte, code, saisie=s, lignes=lignes, message=("bon", "Une ligne est ajoutée.")))
        return
    try:
        mot = g.agir(compte, code, s)
    except Irregularite as e:
        r.html(_page(r, compte, code, saisie=s, lignes=lignes, message=("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.app.pages.mots[compte] = mot or "C'est enregistré"
        r.vers("/association")


# --- General meetings


def _reunion(r: Requete, code: str) -> str:
    compte, g = _prevue(r), r.app.g
    if not g.membre_de(compte):  # an officer is a member too
        raise Refus(HTTPStatus.FORBIDDEN, "Accès réservé", f"Les assemblées sont lues par les membres de l'{g.sorte()}")
    if code not in g.association(compte).reunions:
        raise Refus(HTTPStatus.NOT_FOUND, "Assemblée introuvable", "Aucune assemblée n'est convoquée ce jour-là")
    return compte


@routes("GET", ASSEMBLEE)
def _assemblee(r: Requete, code: str) -> None:
    r.html(r.app.pages.assemblee(_reunion(r, code), code))


@routes("GET", ASSEMBLEE + r"/(convocation|proces-verbal)\.md")
def _papier(r: Requete, code: str, papier: str) -> None:
    a = r.app.g.association(_reunion(r, code))
    x = a.reunions[code]
    if papier == "convocation":
        texte = r.app.pages.convocation_association(a, x)
    elif x.pv:
        texte = r.app.g.en_noms(a, rediger(x.pv))
    else:
        raise Irregularite("Le procès-verbal n'est pas encore enregistré")
    r.fichier(texte, "text/markdown", f"{papier}-{code[3:]}.md")


@routes("GET", ASSEMBLEE + r"/seance")
def _seance(r: Requete, code: str) -> None:
    compte = _reunion(r, code)
    t = r.app.g.tenue(compte, code, Formulaire(b""))
    r.html(r.app.pages.seance_association(compte, r.jeton, t, "presences"))


@routes("POST", ASSEMBLEE + r"/seance")
def _tenir(r: Requete, code: str) -> None:
    compte, f, g, pages = r.auteur(), r.formulaire, r.app.g, r.app.pages
    _reunion(r, code)
    t = g.tenue(compte, code, f)
    if ajout := f["ajouter"]:
        page = pages.seance_association(compte, r.jeton, t, "presences" if ajout == "pouvoirs" else "votes")
        r.html(page)
        return
    vers = f["vers"]
    try:
        if vers == "enregistrer":
            faits = g.conclure_assemblee(compte, t)
            pages.mots[compte] = f"Le procès-verbal est enregistré. {'. '.join(faits) or 'Rien n’est à appliquer'}"
            r.vers("/association")
        else:
            r.html(pages.seance_association(compte, r.jeton, t, vers if vers in ETAPES else "presences"))
    except Irregularite as e:
        # Back to the page where it can be put right.
        try:
            t.ouvrir()
            avant = "votes" if vers in ("relire", "enregistrer") else "presences"
        except Irregularite:
            avant = "presences"
        page = pages.seance_association(compte, r.jeton, t, avant, ("", f"{g.en_noms(t.a, str(e))}."))
        r.html(page, HTTPStatus.CONFLICT)
