"""The addresses of the registers."""

from http import HTTPStatus

from app.saisie import lire_saisie
from app.serveur import Formulaire, Refus, Requete, routes
from modules.registres.champs import erreurs
from modules.reglement import Irregularite

FICHE = r"/fiches/([a-z_]+-[0-9a-f]{12})"


def _type(r: Requete, code: str):
    regles = r.app.g.etat.regles_registres
    if regles is None or code not in regles.registres:
        raise Refus(HTTPStatus.NOT_FOUND, "Registre introuvable", "Il n'existe pas dans ce groupe")
    return regles.registres[code]


@routes("GET", r"/registres")
def _registres(r: Requete) -> None:
    r.html(r.app.pages.registres(r.lecteur()))


@routes("GET", r"/registres/([a-z_]+)")
def _registre(r: Requete, code: str) -> None:
    compte = r.lecteur()
    _type(r, code)
    r.html(r.app.pages.registre(compte, code, r.question("q")))


@routes("GET", r"/registres/([a-z_]+)/nouvelle")
def _nouvelle(r: Requete, code: str) -> None:
    compte = r.lecteur()
    _type(r, code)
    r.html(r.app.pages.nouvelle_fiche(compte, r.jeton, code))


@routes("POST", r"/registres/([a-z_]+)")
def _inscrire(r: Requete, code: str) -> None:
    compte, f, g = r.auteur(), r.formulaire, r.app.g
    champs = _type(r, code).champs
    s, distincte, proches = lire_saisie(champs, f), f["distincte"] == "oui", []
    registres = g.registres(compte)
    try:
        depuis = f.jour("depuis")
        if not distincte and not erreurs(champs, s):
            proches = registres.ressemblantes(code, s)
        if proches:
            raise Irregularite("Une fiche lui ressemble. Vérifiez avant d'en ajouter une autre")
        fiche = g.ecrire_registre(compte, lambda x, jour, par: x.inscrire(jour, code, s, par, depuis, distincte))
    except Irregularite as e:
        r.html(r.app.pages.nouvelle_fiche(compte, r.jeton, code, s, proches, ("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.vers(f"/fiches/{fiche}")


def _lire_jours(r: Requete) -> list:
    f = Formulaire(b"")
    f.champs = {k: [r.question(k)] for k in ("au", "su")}
    return [f.jour("au"), f.jour("su")]


@routes("GET", FICHE)
def _fiche(r: Requete, fiche: str) -> None:
    compte = r.lecteur()
    registres = r.app.g.ouvrir_fiche(compte, fiche)
    r.html(r.app.pages.fiche(compte, r.jeton, registres, fiche, *_lire_jours(r)))


@routes("POST", FICHE + r"/changer")
def _changer(r: Requete, fiche: str) -> None:
    compte, f, g = r.auteur(), r.formulaire, r.app.g
    registres, champs = g.registres(compte), g.type_fiche(fiche).champs
    s, avant = lire_saisie(champs, f), registres.lire(fiche, r.app.m.aujourdhui())
    try:
        change = {k: v for k, v in s.items() if v != avant.get(k)}
        if not change:
            raise Irregularite("Rien n'a changé dans cette fiche")
        le = f.jour("le")
        g.ecrire_registre(compte, lambda x, jour, par: x.changer(jour, fiche, change, par, f["motif"], le))
    except Irregularite as e:
        page = r.app.pages.fiche(compte, r.jeton, g.registres(compte), fiche, saisie=s, message=("", f"{e}."))
        r.html(page, HTTPStatus.CONFLICT)
    else:
        r.vers(f"/fiches/{fiche}")


@routes("POST", FICHE + r"/lier")
def _lier(r: Requete, fiche: str) -> None:
    compte, f, g = r.auteur(), r.formulaire, r.app.g
    if (regle := g.registres(compte).regles.liens.get(f["type"])) is None:
        raise Irregularite("Choisissez un lien dans la liste")
    valeurs, le = {k: v for k, v in lire_saisie(regle.champs, f, f"{f['type']}.").items() if v is not None}, f.jour("le")
    g.ecrire_registre(compte, lambda x, jour, par: x.lier(jour, f["type"], fiche, f["vers"], par, le, valeurs))
    r.vers(f"/fiches/{fiche}")


@routes("POST", FICHE + r"/(delier|clore)")
def _finir(r: Requete, fiche: str, action: str) -> None:
    compte, f, le = r.auteur(), r.formulaire, r.formulaire.jour("le")
    if action == "delier":
        r.app.g.ecrire_registre(compte, lambda x, jour, par: x.delier(jour, f["lien"], par, f["motif"], le))
    else:
        r.app.g.ecrire_registre(compte, lambda x, jour, par: x.clore(jour, fiche, par, f["motif"], le))
    r.vers(f"/fiches/{fiche}")


@routes("POST", FICHE + r"/effacer")
def _effacer(r: Requete, fiche: str) -> None:
    compte, f = r.auteur(), r.formulaire
    if f["certain"] != "oui":
        raise Irregularite("Cochez la case pour confirmer")
    r.app.g.effacer_fiche(compte, fiche, f["demande"] == "oui")
    r.vers(f"/registres/{fiche.rpartition('-')[0]}")
