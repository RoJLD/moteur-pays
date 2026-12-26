"""Read the frozen extracts on aid and trade in goods. Countries are given by the code of their pack."""

from functools import cache
from pathlib import Path

from packs.commun import Dossier

DOSSIER = Dossier(Path(__file__).parent)
MONDE = "W"
DONATEURS = {"fr": "FRA", "de": "DEU", "it": "ITA", "us": "USA", "jp": "JPN", "kr": "KOR"}
DECLARANTS = DONATEURS | {"br": "BRA"}
# Partners whose trade is frozen product by product. Totals exist for every country.
PARTENAIRES = (
    "FRA", "DEU", "ITA", "ESP", "BEL", "NLD", "POL", "GBR", "CHE", "NOR", "USA", "CAN", "MEX", "CHN", "JPN", "KOR", "IND",
    "RUS", "UKR", "KAZ", "TUR", "IRN", "ISR", "SAU", "ARE", "DZA", "MAR", "ARG", "BRA", "PRY", "URY",
)  # fmt: skip
# The OECD's product headings behind each branch. Services are not in customs statistics.
BIENS = {
    "AZ": ("A",), "BZ": ("B",), "CA": ("C10T12",), "CB": ("C13T15",), "CC": ("C16T18",), "CD": ("C19",), "CE": ("C20",),
    "CF": ("C21",), "CG": ("C22", "C23"), "CH": ("C24_25",), "CI": ("C26",), "CJ": ("C27",), "CK": ("C28",),
    "CL": ("C29_30",), "CM": ("C31_32",),
}  # fmt: skip
PRODUITS = {f"CPA_2_1_{c}": b for b, codes in BIENS.items() for c in codes} | {"_T": MONDE}
# What the DAC calls each kind of spending.
DEPENSES = {
    "1": "Revenu national brut",
    "1010": "Aide publique au développement",
    "11002": "Aide en % du revenu national brut",
    "1015": "Aide donnée directement",
    "1820": "dont accueil des réfugiés chez le donateur",
    "1500": "dont bourses et études chez le donateur",
    "1700": "dont frais d'administration",
    "1810": "dont sensibilisation du public",
    "1600": "dont allégements de dette",
    "11017": "dont prêts, pour leur part de don",
    "2000": "Par les organisations internationales",
    "2102": "dont Union européenne",
}
SECTEURS = {
    "1000": "Tous secteurs",
    "110": "Éducation",
    "120": "Santé",
    "130": "Population et santé reproductive",
    "140": "Eau et assainissement",
    "150": "État, justice et société civile",
    "160": "Autres services sociaux",
    "200": "Transports, énergie, banques",
    "300": "Agriculture, industrie, commerce",
    "400": "Environnement et projets à plusieurs secteurs",
    "500": "Budget de l'État et aide alimentaire",
    "600": "Dette",
    "700": "Urgence humanitaire",
    "910": "Frais d'administration du donateur",
    "930": "Accueil des réfugiés chez le donateur",
    "998": "Non précisé",
}


@cache
def noms() -> dict[str, str]:
    return {x["CODE"]: x["NOM"] for x in DOSSIER.lire_table("pays")}


@cache
def aide() -> dict[tuple[str, str, str, str, int], float]:
    """(donor, kind of spending, kind of flow, unit, year) -> amount."""
    return {
        (x["DONOR"], x["MEASURE"], x["FLOW_TYPE"], x["UNIT_MEASURE"], int(x["TIME_PERIOD"])): float(x["OBS_VALUE"])
        for x in DOSSIER.lire_table("aide")
    }


@cache
def receveurs(code: str, annee: int) -> dict[str, float]:
    """Every recipient, groups of countries and organisations included, in millions of dollars."""
    return {
        x["RECIPIENT"]: float(x["OBS_VALUE"])
        for x in DOSSIER.lire_table("receveurs")
        if x["DONOR"] == DONATEURS[code] and int(x["TIME_PERIOD"]) == annee
    }


def _par_code(table: str, champ: str, code: str, annee: int) -> dict[str, float]:
    return {
        x[champ]: float(x["OBS_VALUE"])
        for x in DOSSIER.lire_table(table)
        if x["DONOR"] == DONATEURS[code] and int(x["TIME_PERIOD"]) == annee
    }


def secteurs(code: str, annee: int) -> dict[str, float]:
    return _par_code("secteurs", "SECTOR", code, annee)


def liens(code: str) -> tuple[int, dict[str, float]]:
    """Last year published, then commitments by tying status."""
    annee = max(int(x["TIME_PERIOD"]) for x in DOSSIER.lire_table("liens") if x["DONOR"] == DONATEURS[code])
    return annee, _par_code("liens", "TYING_STATUS", code, annee)


@cache
def _echanges() -> dict[tuple[str, str, int], float]:
    return {
        (x["REF_AREA"], x["COUNTERPART_AREA"], int(x["TIME_PERIOD"])): float(x["OBS_VALUE"])
        for x in DOSSIER.lire_table("echanges")
    }


def annees() -> list[int]:
    return sorted({a for _, _, a in _echanges()})


def vendu(vendeur: str, acheteur: str, annee: int) -> float:
    """Goods sold, in millions of dollars, by ISO codes; zero where the source publishes nothing."""
    return _echanges().get((vendeur, acheteur, annee), 0.0)


@cache
def _produits() -> dict[tuple[str, str, int], dict[str, float]]:
    table: dict[tuple[str, str, int], dict[str, float]] = {}
    for x in DOSSIER.lire_table("produits"):
        ligne = table.setdefault((x["REF_AREA"], x["COUNTERPART_AREA"], int(x["TIME_PERIOD"])), {})
        b = PRODUITS[x["PRODUCT_CPA"]]
        ligne[b] = ligne.get(b, 0.0) + float(x["OBS_VALUE"])
    return table


def annees_par_produit() -> list[int]:
    return sorted({a for _, _, a in _produits()})


def par_branche(vendeur: str, acheteur: str, annee: int) -> dict[str, float]:
    """The same by branch, for goods only."""
    try:
        ligne = _produits()[vendeur, acheteur, annee]
    except KeyError:
        choix = ", ".join(map(str, annees_par_produit()))
        raise ValueError(f"no trade by product between {vendeur} and {acheteur} in {annee}; years frozen: {choix}") from None
    return {b: ligne.get(b, 0.0) for b in BIENS}
