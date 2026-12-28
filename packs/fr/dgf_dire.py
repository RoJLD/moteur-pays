"""Why a commune gets each part of the State's grant, or does not, in plain words."""

from packs.fr.dgf import Calcul, Commune, _moyenne, _nouvelle_rurale, verses

MOITIE = "Elle n'y a plus droit cette année et reçoit, une dernière fois, une part de ce qu'elle avait."


def _n(x: float, decimales: int = 0) -> str:
    return f"{x:,.{decimales}f}".replace(",", "\u202f").replace(".", ",")


def _euros(x: float) -> str:
    return f"{_n(x)}\u00a0€"


def expliquer(regles: dict, x: Commune, c: Calcul) -> dict[str, str]:
    """One text by part. `c` holds the amounts and who is eligible."""
    recu = {p: m.get(x.code, 0.0) for p, m in c.montants.items()}
    dedans = {p: x.code in e for p, e in c.eligibles.items()}
    dits = {
        "forfaitaire": _forfaitaire(regles, x, recu["ecretement"]),
        "dsu": _dsu(regles, x, dedans["dsu"], recu["dsu"]),
        "bourg_centre": _bourg_centre(regles, x, dedans["bourg_centre"], recu["bourg_centre"]),
        "perequation": _perequation(regles, x, dedans["perequation"]),
        "cible": _cible(regles, dedans["cible"], recu["cible"], dedans["perequation"] or dedans["bourg_centre"]),
        "nationale": _nationale(regles, x, dedans["nationale"], recu["nationale"]),
        "majoration": _majoration(regles, x, dedans["majoration"], dedans["nationale"], recu["majoration"]),
    }
    for p in dits:
        verse = verses()[p].get(x.code, 0.0)
        if abs(verse - recu[p]) > max(2.0, 0.01 * verse):
            dits[p] += f" Notre calcul trouve {_euros(recu[p])} : il manque une règle ou une donnée que l'État n'a pas publiée."
    return dits


def _forfaitaire(regles: dict, x: Commune, ecrete: float) -> str:
    if not x["forfaitaire_avant"]:
        return f"Elle n'en avait déjà plus en {regles['annee'] - 1}."
    gagnes = x["habitants_majores"] - x["avant_habitants_majores"]
    dit = (
        f"Elle part de ce que la commune avait en {regles['annee'] - 1}, {_euros(x['forfaitaire_avant'])}, et suit sa population"
    )
    dit += (
        f" : {_n(abs(gagnes))} habitant{'s' if abs(gagnes) >= 2 else ''} de {'plus' if gagnes > 0 else 'moins'}."
        if gagnes
        else ", qui n'a pas bougé."
    )
    if ecrete:
        plafond = ecrete >= 0.01 * x["recettes"] - 1
        dit += f" La commune est assez riche pour en rendre une partie : {_euros(ecrete)}{', le plus que la loi permet (1 % de ses recettes)' if plafond else ''}."
    return dit


def _dsu(regles: dict, x: Commune, dedans: bool, recu: float) -> str:
    r = regles["dsu"]
    if dedans:
        g = r["grandes"] if x["habitants"] >= r["grandes"]["de"] else r["petites"]
        taille = "de 10 000 habitants et plus" if g is r["grandes"] else "de 5 000 à 9 999 habitants"
        dit = f"Elle fait partie des {g['eligibles']} communes {taille} aidées, classées selon leurs ressources, leurs logements sociaux, les aides au logement et les revenus."
        avant = x["avant_dsu"] - x["avant_dsu_garantie"]
        return dit + (
            f" Elle garde ce qu'elle avait, {_euros(avant)}, et reçoit un peu plus."
            if avant > 0
            else " Elle y entre cette année."
        )
    if recu:
        return MOITIE
    if x["habitants"] < r["petites"]["de"]:
        return "Il faut au moins 5 000 habitants."
    if _nouvelle_rurale(regles, x):
        return "Cette commune née d'une fusion est comptée comme rurale : elle a droit à la solidarité rurale à la place."
    return "D'autres communes de sa taille ont moins de ressources ou plus de besoins : elle est classée trop bas."


def _zone(regles: dict, x: Commune, part: str) -> str:
    plus = round(100 * (regles["dsr"]["frr"][part] - 1))
    return f" Une majoration de {plus} % s'ajoute, car elle est en zone rurale à revitaliser." if x["frr"] and plus else ""


def _bourg_centre(regles: dict, x: Commune, dedans: bool, recu: float) -> str:
    if dedans:
        return (
            "Elle sert de centre aux communes voisines : chef-lieu, bureau centralisateur, ou au moins 15 % des habitants du canton."
            + _zone(regles, x, "bourg_centre")
        )
    return (
        MOITIE
        if recu
        else "Elle n'est pas un bourg-centre au sens de la loi, ou elle est trop riche, trop peuplée ou dans une grande agglomération."
    )


def _perequation(regles: dict, x: Commune, dedans: bool) -> str:
    if dedans:
        longueur = f"{_n(x['voirie'] / 1000)} km de routes{' (comptés deux fois)' if x['montagne'] or x['ile'] else ''}"
        zone = _zone(regles, x, "perequation")
        return f"Presque toutes les communes de moins de 10 000 habitants l'ont. Elle dépend de la richesse, de {longueur} et de {_n(x['enfants'])} enfants de 3 à 16 ans.{zone}"
    if x["habitants"] >= regles["dsr"]["habitants_max"]:
        return "Il faut moins de 10 000 habitants."
    return "La commune est plus de deux fois plus riche que la moyenne de sa taille."


def _cible(regles: dict, dedans: bool, recu: float, candidate: bool) -> str:
    if dedans:
        return (
            "Elle est parmi les 10 000 communes rurales les moins riches, selon ses ressources et les revenus de ses habitants."
        )
    if recu:
        return MOITIE
    return (
        "Elle n'est pas parmi les 10 000 communes rurales les moins riches."
        if candidate
        else "Il faut d'abord avoir droit à une autre part de la solidarité rurale."
    )


def _nationale(regles: dict, x: Commune, dedans: bool, recu: float) -> str:
    if not x["habitants"] or not x["effort_fiscal"]:
        return (
            "La commune ne lève aucun impôt direct : une règle à part s'applique." if x["habitants"] else "Personne n'y habite."
        )
    richesse, effort = (
        x.potentiel / _moyenne(regles, x, "potentiel_financier"),
        x["effort_fiscal"] / _moyenne(regles, x, "effort_fiscal"),
    )
    dit = f"Ses ressources possibles sont à {_n(100 * richesse)} % de la moyenne des communes de sa taille, et ses impôts à {_n(100 * effort)} %."
    if dedans:
        return dit + (" Cela y donne droit." if recu else " Cela y donne droit, mais la somme est trop petite pour être versée.")
    return f"{dit} {MOITIE}" if recu else f"{dit} Il faut être moins riche (105 % au plus), et taxer assez (85 % au moins)."


def _majoration(regles: dict, x: Commune, dedans: bool, principale: bool, recu: float) -> str:
    if dedans:
        return "Les entreprises lui rapportent peu : au moins 15 % de moins par habitant que la moyenne de sa taille."
    if recu:
        return MOITIE
    return (
        "Les entreprises lui rapportent assez pour s'en passer, ou la commune est trop grande."
        if principale
        else "Il faut d'abord avoir droit à la part principale."
    )
