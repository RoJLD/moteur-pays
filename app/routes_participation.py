"""The addresses of petitions, consultations and participatory budgets."""

import re
from http import HTTPStatus

from app.pages_participation import QUESTIONS_PROPOSEES
from app.serveur import Refus, Requete, routes
from modules.participation.consultations import AVIS, LIBRE, Question
from modules.participation.consultations import GENRES as TYPES
from modules.reglement import Irregularite


def _entier(texte: str) -> int:
    """An amount as people type it, or 0, which every action refuses."""
    texte = re.sub(r"\s", "", texte)
    return int(texte) if re.fullmatch(r"[0-9]{1,13}", texte) else 0


def _objet(r: Requete, genre: str, code: str):
    if (x := getattr(r.app.g.etat, genre).get(code)) is None:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien dans ce groupe")
    return x


def _prevue(r: Requete) -> str:
    compte = r.lecteur()
    if r.app.g.etat.participation is None:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Les règles de ce groupe ne prévoient pas la participation")
    return compte


@routes("GET", r"/participation")
def _participation(r: Requete) -> None:
    r.html(r.app.pages.participation(_prevue(r)))


@routes("GET", r"/(petitions/nouvelle|consultations/nouvelle|budgets/nouveau)")
def _nouveau(r: Requete, quoi: str) -> None:
    page = {"p": "nouvelle_petition", "c": "nouvelle_consultation", "b": "nouveau_budget"}[quoi[0]]
    r.html(getattr(r.app.pages, page)(_prevue(r), r.jeton))


GENRES = {"petitions": "petition", "consultations": "consultation", "budgets": "budget"}


@routes("GET", r"/(petitions|consultations|budgets)/([TCB]\d+)")
def _voir(r: Requete, genre: str, code: str) -> None:
    compte = r.lecteur()
    r.html(getattr(r.app.pages, GENRES[genre])(compte, r.jeton, _objet(r, genre, code)))


def _creer(r: Requete, page, saisie: dict, faire) -> None:
    """Create and go there, or give back what was typed."""
    compte = r.auteur()
    try:
        code = faire(compte)
    except Irregularite as e:
        if r.app.g.etat.participation is None:
            raise
        r.html(page(compte, r.jeton, saisie, ("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.vers(r.app.pages.chemin_participation(code))


@routes("POST", r"/petitions")
def _lancer(r: Requete) -> None:
    s = {k: r.formulaire[k] for k in ("titre", "texte")}
    _creer(r, r.app.pages.nouvelle_petition, s, lambda compte: r.app.g.lancer_petition(compte, **s))


@routes("POST", r"/budgets")
def _budget(r: Requete) -> None:
    s = {k: r.formulaire[k] for k in ("titre", "texte", "enveloppe")}
    _creer(
        r,
        r.app.pages.nouveau_budget,
        s,
        lambda compte: r.app.g.ouvrir_budget(compte, s["titre"], s["texte"], _entier(s["enveloppe"])),
    )


@routes("POST", r"/consultations")
def _consulter(r: Requete) -> None:
    f = r.formulaire
    posees = [(f[f"q{i}"], f[f"g{i}"], f[f"o{i}"]) for i in range(QUESTIONS_PROPOSEES) if f[f"q{i}"].strip()]
    s = {k: f[k] for k in ("titre", "texte", "fin")} | {"questions": posees}

    def faire(compte: str) -> str:
        questions = []
        for texte, genre, options in posees:
            if genre not in TYPES:
                raise Irregularite("Choisissez un type de réponse")
            lignes = [" ".join(x.split()) for x in options.splitlines() if x.strip()]
            questions.append(Question(texte, genre, () if genre in (AVIS, LIBRE) else tuple(lignes)))
        return r.app.g.ouvrir_consultation(compte, s["titre"], s["texte"], questions, f.jour("fin"))

    _creer(r, r.app.pages.nouvelle_consultation, s, faire)


@routes("POST", r"/(petitions|consultations|budgets)/([TCB]\d+)/([a-z]+)")
def _agir(r: Requete, genre: str, code: str, action: str) -> None:
    f, g, compte, objet = r.formulaire, r.app.g, r.auteur(), _objet(r, genre, code)
    actions = {
        "petitions/signer": lambda: g.soutenir(compte, code),
        "petitions/retirer": lambda: g.soutenir(compte, code, False),
        "petitions/repondre": lambda: g.repondre_petition(compte, code, f["propos"]),
        "consultations/repondre": lambda: g.repondre(compte, code, [f.tous(f"r{i}") for i in range(len(objet.questions))]),
        "consultations/depouiller": lambda: g.depouiller(compte, code),
        "budgets/projets": lambda: g.deposer_projet(compte, code, f["titre"], f["texte"], _entier(f["cout"])),
        "budgets/ecarter": lambda: g.ecarter_projet(compte, code, f["projet"], f["motif"]),
        "budgets/voter": lambda: g.ouvrir_vote_budget(compte, code),
        "budgets/choisir": lambda: g.choisir_projets(compte, code, f.tous("projet")),
        "budgets/clore": lambda: g.clore_budget(compte, code),
    }
    if f"{genre}/{action}" not in actions:
        raise Refus(HTTPStatus.NOT_FOUND, "Page introuvable", "Cette adresse ne mène à rien")
    try:
        actions[f"{genre}/{action}"]()
    except Irregularite as e:
        r.html(getattr(r.app.pages, GENRES[genre])(compte, r.jeton, _objet(r, genre, code), ("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.vers(f"/{genre}/{code}")
