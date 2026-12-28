"""Read the world layer's frozen extracts. Nothing here belongs to one country."""

from functools import cache
from pathlib import Path

from modules.monde.commerce import RESTE, Matrice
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


def ouverture(code: str, annee: int, flux: str = "P6") -> float:
    """Exports over GDP in the country's own accounts; imports with `P7`."""
    iso = registre()[code]["iso"]
    v = {x["TRANSACTION"]: float(x["OBS_VALUE"]) for x in DOSSIER.lire_table("echanges")
         if x["REF_AREA"] == iso and int(x["TIME_PERIOD"]) == annee}  # fmt: skip
    return v[flux] / v["B1GQ"]


def reste_par_monnaie(codes: list[str], annee: int) -> tuple[dict[str, dict[str, float]], dict[str, dict[str, float]]]:
    """Of what each country sells to the rest of the world, then of what it buys from it, the share in a union's currency.

    A union's trade with a country, less that of its members among `codes`, is what the rest of the world does in the
    union's currency. Currencies outside any union are not told apart.
    """
    m, iso = matrice(codes, annee), {c: registre()[c]["iso"] for c in codes}
    zones = {u["iso_commerce"]: u for u in unions().values() if "iso_commerce" in u}
    v = {(x["MEASURE"], x["REF_AREA"], x["COUNTERPART_AREA"]): float(x["OBS_VALUE"])
         for x in DOSSIER.lire_table("commerce_zones") if int(x["TIME_PERIOD"]) == annee}  # fmt: skip
    ventes, achats = {c: {} for c in codes}, {c: {} for c in codes}
    for zone, u in zones.items():
        membres = [c for c in codes if registre()[c]["monnaie"] == u["monnaie"]]
        for c in codes:
            vendu = v["EXGR", iso[c], zone] - sum(m.ventes[c][p] for p in membres if p != c)
            achete = v["IMGR", iso[c], zone] - sum(m.ventes[p][c] for p in membres if p != c)
            if vendu < 0 or achete < 0:
                raise ValueError(f"commerce {annee}: {c} trades more with members of {zone} than with {zone}")
            ventes[c][u["monnaie"]] = vendu / m.ventes[c][RESTE]
            achats[c][u["monnaie"]] = achete / m.ventes[RESTE][c]
    return ventes, achats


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
