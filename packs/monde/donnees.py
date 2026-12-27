"""Read the world layer's frozen extracts. Nothing here belongs to one country."""

from functools import cache
from pathlib import Path

from modules.monde.commerce import Matrice
from modules.monde.regles_budgetaires import Regles
from packs.commun import Dossier

DOSSIER = Dossier(Path(__file__).parent)
MONDE = "W"  # the OECD's code for all partners together


@cache
def registre() -> dict[str, dict[str, str]]:
    """Each known country: its ISO code and its currency's."""
    return DOSSIER.toml("pays.toml")


@cache
def monnaies() -> dict:
    return DOSSIER.toml("monnaies.toml")


@cache
def unions() -> dict[str, dict]:
    return DOSSIER.toml("unions.toml")


def regles(union: str) -> Regles | None:
    """The union's budget rules, in shares of GDP, when it has some."""
    if not (r := unions()[union].get("regles")):
        return None
    return Regles(r["deficit_max"] / 100, tuple((p["au_dessus"] / 100, p["par_an"] / 100) for p in r["baisse_dette"]))


def poids(union: str, annee: int) -> dict[str, float]:
    """Each known member's share of the union's GDP. They add up to less than 1 when some members have no pack."""
    fiche = unions()[union]
    pib = {x["REF_AREA"]: float(x["OBS_VALUE"]) for x in DOSSIER.lire_table("echanges")
           if x["TRANSACTION"] == "B1GQ" and int(x["TIME_PERIOD"]) == annee}  # fmt: skip
    if ailleurs := [m for m in fiche["membres"] if registre()[m]["monnaie"] != fiche["monnaie"]]:
        raise ValueError(f"{union}: {', '.join(ailleurs)} do not use {fiche['monnaie']}")
    return {m: pib[registre()[m]["iso"]] / pib[fiche["iso"]] for m in fiche["membres"]}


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


def annees_des_creances() -> list[int]:
    return sorted({int(x["TIME_PERIOD"]) for x in DOSSIER.lire_table("creances")})


def creances(codes: list[str], annee: int) -> dict[str, dict[str, float]]:
    """creances[holder][issuer], in US dollars: the issuer's government debt securities the holder's residents have.

    A country that does not tell the IMF who issued what its residents hold has no entry.
    """
    iso = {registre()[c]["iso2"]: c for c in codes}
    sortie: dict[str, dict[str, float]] = {}
    for x in DOSSIER.lire_table("creances"):
        if int(x["TIME_PERIOD"]) == annee and x["HOLDER"] in iso and x["ISSUER"] in iso:
            sortie.setdefault(iso[x["HOLDER"]], {})[iso[x["ISSUER"]]] = float(x["OBS_VALUE"])
    return sortie


def change(code: str, annee: int) -> float:
    """Units of the country's currency for one US dollar at the end of the year."""
    monnaie = registre()[code]["monnaie"]
    if monnaie == monnaies()["reference"]:
        return 1.0
    (taux,) = (float(x["OBS_VALUE"]) for x in DOSSIER.lire_table("changes")
               if x["CURRENCY"] == monnaie and int(x["TIME_PERIOD"]) == annee)  # fmt: skip
    return taux


@cache
def biens_communs() -> dict[str, dict]:
    return DOSSIER.toml("biens_communs.toml")


def usages(bien: str, codes: list[str]) -> dict[int, dict[str, float]]:
    """usages[year][user]: what each of `codes` draws on the common good, and the world's total under `MONDE`."""
    iso = {registre()[c]["iso"]: c for c in codes} | {MONDE: MONDE}
    sortie: dict[int, dict[str, float]] = {}
    for x in DOSSIER.lire_table(biens_communs()[bien]["table"]):
        if x["REF_AREA"] in iso:
            sortie.setdefault(int(x["TIME_PERIOD"]), {})[iso[x["REF_AREA"]]] = float(x["OBS_VALUE"])
    return sortie
