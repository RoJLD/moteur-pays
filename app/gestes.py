"""One thing someone may do on something the app keeps: what it asks, what it does, and the right it takes.

The association, the purchases and the grants are each a table of these. The page of a form and its address are then the same for all.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from http import HTTPStatus

from app.html import e
from app.saisie import champs_html, lire_saisie, nombre_lignes
from modules.registres.champs import LISTE, Champ, erreurs
from modules.reglement import Irregularite


def vide(x) -> dict:
    return {}


@dataclass(frozen=True)
class Geste:
    """`champs` is empty when there is nothing to do it on."""

    titre: str
    droit: str | None
    champs: Callable[[object], tuple[Champ, ...]]
    faire: Callable  # (what it works on, answers, who); returns what to say, if anything
    aide: str = ""
    courante: bool = False
    depart: Callable[[object], dict] = vide  # what is filled in at first


def verifier_saisie(champs: Iterable[Champ], valeurs: dict) -> dict:
    """The answers given, once they all fit what was asked."""
    if not champs:
        raise Irregularite("Il n'y a rien à faire ici pour l'instant")
    valeurs = {k: v for k, v in valeurs.items() if v not in (None, "", [])}
    if fautes := erreurs(champs, valeurs):
        raise Irregularite(". ".join(fautes))
    return valeurs


def liens_gestes(base: str, gestes: dict[str, Geste], autres: str = "Autres gestes") -> str:
    """A button for each. Those of every day are in sight, the others are folded."""

    def liens(courantes: bool) -> str:
        return "".join(
            f'<a class="bouton" href="{base}/{k}">{e(f.titre)}</a>' for k, f in gestes.items() if f.courante == courantes
        )

    corps = f'<div class="rangee">{x}</div>' if (x := liens(True)) else ""
    if replies := liens(False):
        corps += f'<details{"" if x else " open"}><summary>{autres}</summary><div class="rangee">{replies}</div></details>'
    return corps


class PagesGestes:
    def page_geste(self, compte, jeton, geste: Geste, x, action: str, retour: tuple[str, str], ici: str, saisie=None, lignes=None, sur="", message=None, avant="", dans="", bouton="Enregistrer") -> str:  # fmt: skip
        """`sur` is what it is about, when one comes from a link beside it. `avant` goes before the form, and `dans` before its button."""
        champs = geste.champs(x)
        saisie = saisie if saisie is not None else geste.depart(x)
        if sur:
            saisie |= {c.code: y for c in champs for y in c.choix if y.partition(" ")[0] == sur}
        corps = f"<h1>{e(geste.titre)}</h1>" + (f"<p>{e(geste.aide)}</p>" if geste.aide else "") + avant
        corps += self.formulaire(action, jeton, champs_html(champs, saisie, lignes) + dans + "<p>", bouton, True)
        return self.cadre(geste.titre, corps + f'<p><a href="{retour[0]}">{e(retour[1])}</a></p>', compte, message, ici)


def lire_geste(champs: tuple[Champ, ...], formulaire) -> tuple[dict, dict[str, int], bool]:
    """What was typed, how many lines each list shows, and whether one more was asked for rather than the form sent."""
    lignes = {c.code: nombre_lignes(formulaire, c.code) for c in champs if c.type == LISTE}
    if ajoute := formulaire["ajouter"] in lignes:
        lignes[formulaire["ajouter"]] += 1
    return lire_saisie(champs, formulaire), lignes, ajoute


def traiter(
    r, compte: str, champs: tuple[Champ, ...], montrer: Callable[..., str], faire: Callable, essayer=lambda _: None
) -> None:
    """Answer a form that was sent. `montrer` gives it back with what was typed, `faire` takes the answers and says where to go and
    what to tell there, and `essayer` may give a page instead, when only a calculation was asked for."""
    s, lignes, ajoute = lire_geste(champs, r.formulaire)
    if ajoute:
        r.html(montrer(saisie=s, lignes=lignes, message=("bon", "Une ligne est ajoutée.")))
        return
    try:
        if page := essayer(dict(s)):
            r.html(page)
            return
        ou, mot = faire(s)
    except Irregularite as e:
        r.html(montrer(saisie=s, lignes=lignes, message=("", f"{e}.")), HTTPStatus.CONFLICT)
    else:
        r.app.pages.mots[compte] = mot or "C'est enregistré"
        r.vers(ou)
