"""Read the world layer's frozen extracts. Nothing here belongs to one country."""

from functools import cache
from pathlib import Path

from modules.monde.commerce import Matrice
from packs.commun import Dossier

DOSSIER = Dossier(Path(__file__).parent)
MONDE = "W"  # the OECD's code for all partners together


@cache
def registre() -> dict[str, dict[str, str]]:
    """Each known country: its ISO code and its currency's."""
    return DOSSIER.toml("pays.toml")


def annees_du_commerce() -> list[int]:
    return sorted({int(x["TIME_PERIOD"]) for x in DOSSIER.lire_table("commerce")})


def matrice(codes: list[str], annee: int) -> Matrice:
    """Who sells how much to whom among `codes`, the rest of the world taking what is left of each total."""
    iso = {registre()[c]["iso"]: c for c in codes}
    ventes: dict[str, dict[str, float]] = {c: {} for c in codes}
    exportations, importations = {}, {}
    for x in DOSSIER.lire_table("commerce"):
        if int(x["TIME_PERIOD"]) != annee or x["REF_AREA"] not in iso:
            continue
        pays, partenaire, valeur = iso[x["REF_AREA"]], x["COUNTERPART_AREA"], float(x["OBS_VALUE"])
        if partenaire == MONDE:
            (exportations if x["MEASURE"] == "EXGR" else importations)[pays] = valeur
        elif x["MEASURE"] == "EXGR" and partenaire in iso and partenaire != x["REF_AREA"]:
            ventes[pays][iso[partenaire]] = valeur
    if manquants := [c for c in codes if c not in exportations or c not in importations or len(ventes[c]) != len(codes) - 1]:
        raise ValueError(f"commerce {annee}: nothing frozen for {', '.join(manquants)}; run python -m packs.monde.extraire")
    return Matrice.avec_reste(annee, ventes, exportations, importations)


def ouverture(code: str, annee: int) -> float:
    """Exports over GDP in the country's own accounts."""
    iso = registre()[code]["iso"]
    v = {x["TRANSACTION"]: float(x["OBS_VALUE"]) for x in DOSSIER.lire_table("echanges")
         if x["REF_AREA"] == iso and int(x["TIME_PERIOD"]) == annee}  # fmt: skip
    return v["P6"] / v["B1GQ"]
