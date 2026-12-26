"""Small pieces of HTML that every page shares. Whatever people wrote goes through `e`."""

import re
from datetime import date
from html import escape

from modules.reglement import Delai

ANONYME = "Compte fermé"


def e(x) -> str:
    return escape(str(x), quote=True)


def jour(d: date | str) -> str:
    return (date.fromisoformat(d[:10]) if isinstance(d, str) else d).strftime("%d/%m/%Y")


def duree(d: Delai) -> str:
    return f"{d.mois} mois" if d.mois else f"{d.jours} jours"


def nombre(x: float, decimales: int = 1, signe: bool = True) -> str:
    x = round(x, decimales) + 0.0
    return ("+" if signe and x > 0 else "−" if x < 0 else "") + f"{abs(x):.{decimales}f}".replace(".", ",")


def pluriel(n: int, nom: str) -> list[str]:
    return [f"{n} {nom}{'s' if n > 1 else ''}"] if n else []


def nommer(page: str, noms: dict[str, str]) -> str:
    """Put names where identifiers are read, and leave those inside tags, which forms need."""
    return re.sub(r"<[^>]*>|[op]_[0-9a-f]{12}", lambda m: m[0] if m[0][0] == "<" else e(noms.get(m[0], ANONYME)), page)


def md(texte: str) -> str:
    """The little Markdown that minutes and journals use."""

    def ligne(x: str) -> str:
        return re.sub(r"`([^`]+)`", r"<code>\1</code>", re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e(x)))

    blocs = []
    for bloc in texte.strip().split("\n\n"):
        lignes = bloc.split("\n")
        while lignes and not lignes[0].startswith("- "):
            x = lignes.pop(0)
            titre = re.match(r"(#+) ", x)
            blocs.append(
                f"<h{len(titre[1]) + 1}>{ligne(x[titre.end() :])}</h{len(titre[1]) + 1}>" if titre else f"<p>{ligne(x)}</p>"
            )
        if lignes:
            blocs.append("<ul>" + "".join(f"<li>{ligne(x.removeprefix('- '))}</li>" for x in lignes) + "</ul>")
    return "".join(blocs)


def euros(n: int) -> str:
    return f"{n:,} €".replace(",", "\u202f").replace(" €", "\u00a0€")


def paragraphes(texte: str) -> str:
    return "".join(f"<p>{e(x)}</p>" for x in texte.split("\n") if x.strip())
