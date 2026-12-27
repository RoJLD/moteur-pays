"""The fields of a register or of a procedure as a web form, and what was typed as values. The rules then say what is wrong."""

import re
from datetime import date

from app.html import e, jour
from modules.registres.champs import CHOIX, DATE, LISTE, NOMBRE, OUI_NON, TEXTE, Champ

LIGNES_MAX = 30
LONGS = {"texte"}  # fields that take several lines


def lire_nombre(texte: str) -> int | float | str:
    n = re.sub(r"[\s\u00a0\u202f€]", "", texte).replace(",", ".")
    if re.fullmatch(r"-?[0-9]{1,15}(\.[0-9]{1,6})?", n):
        return float(n) if "." in n else int(n)
    return texte


def lire_montant(n: float) -> str:
    """An amount to read: cents only when there are some."""
    return (f"{n:,.0f}" if n == round(n) else f"{n:,.2f}").replace(",", "\u202f").replace(".", ",")


def _valeur(c: Champ, texte: str):
    """What cannot be read is given back as typed: the field then says it is not of its type."""
    texte = texte.strip()
    if not texte:
        return None
    if c.type == NOMBRE:
        return lire_nombre(texte)
    if c.type == DATE:
        try:
            return date.fromisoformat(texte)
        except ValueError:
            return texte
    if c.type == OUI_NON:
        return {"oui": True, "non": False}.get(texte, texte)
    return texte


def lire_saisie(champs: tuple[Champ, ...], formulaire, prefixe: str = "c.") -> dict:
    """Lines of a list left empty are left out."""
    valeurs = {}
    for c in champs:
        nom = prefixe + c.code
        if c.type == LISTE:
            lignes = [lire_saisie(c.champs, formulaire, f"{nom}.{i}.") for i in range(nombre_lignes(formulaire, c.code))]
            valeurs[c.code] = [
                {k: v for k, v in x.items() if v is not None} for x in lignes if any(v is not None for v in x.values())
            ]
        else:
            valeurs[c.code] = _valeur(c, formulaire[nom])
    return valeurs


def nombre_lignes(formulaire, code: str) -> int:
    n = formulaire[f"n.{code}"]
    return min(int(n), LIGNES_MAX) if re.fullmatch(r"[0-9]{1,3}", n) else 1


def en_clair(c: Champ, valeur) -> str:
    if isinstance(valeur, bool):
        return "oui" if valeur else "non"
    if isinstance(valeur, date):
        return jour(valeur)
    if isinstance(valeur, int | float):
        return f"{valeur:,}".replace(",", "\u202f").replace(".", ",")
    return str(valeur)


def _brut(valeur) -> str:
    if isinstance(valeur, bool):
        return "oui" if valeur else "non"
    return str(valeur).replace(".", ",") if isinstance(valeur, float) else "" if valeur is None else str(valeur)


def _un(c: Champ, nom: str, valeur) -> str:
    aide = " ".join(x for x in (c.raison and f"{c.raison}.", c.attendu and f"Attendu : {c.attendu}.") if x)
    aide_ = f'<small id="{nom}-aide">{e(aide)}</small>' if aide else ""
    decrit = f' aria-describedby="{nom}-aide"' if aide else ""
    titre = e(c.nom) + ("" if c.obligatoire else " <small>(facultatif)</small>")
    options = {"oui": "Oui", "non": "Non"} if c.type == OUI_NON else {x: x for x in c.choix} if c.type == CHOIX else None
    if options:
        choix = "".join(
            f'<option value="{e(k)}"{" selected" if k == _brut(valeur) else ""}>{e(v)}</option>'
            for k, v in ({"": "Choisir"} | options).items()
        )
        saisie = f'<select name="{nom}" id="{nom}"{decrit}>{choix}</select>'
    elif c.type == TEXTE and c.code in LONGS:
        saisie = f'<textarea name="{nom}" id="{nom}"{decrit}>\n{e(_brut(valeur))}</textarea>'
    else:
        genre = "date" if c.type == DATE else "text"
        mode = ' inputmode="decimal"' if c.type == NOMBRE else ""
        saisie = f'<input type="{genre}" name="{nom}" id="{nom}" value="{e(_brut(valeur))}"{mode}{decrit}>'
    return f'<label for="{nom}">{titre}</label>{saisie}{aide_}'


def champs_html(
    champs: tuple[Champ, ...], valeurs: dict | None = None, lignes: dict[str, int] | None = None, prefixe: str = "c."
) -> str:
    """`lignes` is how many lines each list shows. A line is added by the server, with what was typed so far."""
    valeurs, sortie = valeurs or {}, ""
    for c in champs:
        if c.type != LISTE:
            sortie += _un(c, prefixe + c.code, valeurs.get(c.code))
            continue
        faites = valeurs.get(c.code) or []
        n = max(len(faites), (lignes or {}).get(c.code, 1))
        blocs = "".join(
            f'<fieldset class="ligne"><legend>{e(c.nom)}, {i + 1}</legend>'
            + champs_html(c.champs, faites[i] if i < len(faites) else {}, prefixe=f"{prefixe}{c.code}.{i}.")
            + "</fieldset>"
            for i in range(n)
        )
        ajout = f'<button name="ajouter" value="{e(c.code)}">Ajouter une ligne</button>' if n < LIGNES_MAX else ""
        aide = f"<p><small>{e(c.raison)}. Une ligne laissée vide ne compte pas.</small></p>" if c.raison else ""
        sortie += f'{blocs}<input type="hidden" name="n.{e(c.code)}" value="{n}">{aide}<p>{ajout}</p>'
    return sortie


def valeurs_html(champs: tuple[Champ, ...], valeurs: dict) -> str:
    """What was answered, to read."""
    lignes = ""
    for c in champs:
        v = valeurs.get(c.code)
        if v is None or v == []:
            continue
        if c.type == LISTE:
            texte = "<br>".join(
                e(", ".join(f"{x.nom} : {en_clair(x, ligne[x.code])}" for x in c.champs if x.code in ligne)) for ligne in v
            )
        else:
            texte = e(en_clair(c, v))
        lignes += f'<tr><th scope="row">{e(c.nom)}</th><td>{texte}</td></tr>'
    return f'<div class="defile"><table class="mots">{lignes}</table></div>' if lignes else ""
