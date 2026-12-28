"""France's public accounts read where Insee publishes them first: `python -m packs.fr.insee`.

The ECB takes up the same figures weeks later. Insee's macroeconomic data bank answers without a key. Quarterly accounts are
corrected for seasons, and their four quarters add up to the year's published balance and interest.
"""

import xml.etree.ElementTree as ET
from pathlib import Path

from packs.commun import Dossier
from packs.ocde import telecharger

API = "https://api.insee.fr/series/BDM/V1/data/SERIES_BDM"
DOSSIER = Dossier(Path(__file__).parent / "insee")
# Each extract: its title, its first period, and for each series the start of its title and its power of ten.
EXTRAITS = {
    "dette_trim": (
        "Dette trimestrielle des administrations publiques au sens de Maastricht, Md€",
        "2010-Q1",
        {"010777616": ("Dette trimestrielle des administrations publiques au sens de Maastricht - Ensemble", "9")},
    ),
    "comptes_trim": (
        "Solde public et intérêts versés, M€ corrigés des saisons, et dette en % du PIB, trimestriel",
        "2010-Q1",
        {
            "011794759": ("Capacité (+) ou besoin (-) de financement des administrations publiques - Valeur", "6"),
            "011794584": ("Intérêts versés par les administrations publiques - Valeur", "6"),
            "010777608": ("Dette trimestrielle des administrations publiques au sens de Maastricht - Ensemble - En point de PIB", "0"),
        },
    ),
}  # fmt: skip
SOLDE, INTERETS, DETTE_PIB = EXTRAITS["comptes_trim"][2]


def lire_reponse(texte: str, series: dict[str, tuple[str, str]]) -> list[tuple[str, str, str]]:
    """(series, period, value) as published. A series that is missing, renamed or rescaled is refused."""
    lignes, vues = [], set()
    for serie in ET.fromstring(texte).iter("Series"):
        code = serie.get("IDBANK")
        titre, puissance = series.get(code, (None, None))
        if titre is None or not serie.get("TITLE_FR", "").startswith(titre) or serie.get("UNIT_MULT") != puissance:
            raise RuntimeError(f"Insee, series {code}: not the one expected any more, « {serie.get('TITLE_FR')} »")
        observations = [(code, o.get("TIME_PERIOD"), o.get("OBS_VALUE")) for o in serie.iter("Obs")]
        lignes += [x for x in observations if x[2] not in (None, "NaN")]
        vues.add(code)
    if absentes := series.keys() - vues:
        raise RuntimeError(f"Insee: no answer for {', '.join(sorted(absentes))}")
    return lignes


def rafraichir() -> None:
    fiches = {}
    for nom, (titre, debut, series) in EXTRAITS.items():
        url = f"{API}/{'+'.join(series)}?startPeriod={debut}"
        fiche = {
            "titre": titre,
            "source": "Insee, Banque de données macroéconomiques",
            "producteur": "Insee",
            "licence": "Licence Ouverte 2.0 : https://www.insee.fr/fr/information/2008466",
            "url": url,
        }
        fiches[nom] = DOSSIER.figer(nom, lire_reponse(telecharger(url, "application/xml"), series), fiche)
        print(f"{nom}: {fiches[nom]['observations']} observations")
    DOSSIER.ecrire_manifeste(fiches)


def dette_trimestrielle() -> dict[str, float]:
    """In M EUR, like the rest of the pack."""
    return {x["periode"]: round(x["valeur"] * 1e3, 1) for x in DOSSIER.lire("dette_trim")}


def comptes_trimestriels(serie: str) -> dict[str, float]:
    return {x["periode"]: x["valeur"] for x in DOSSIER.lire("comptes_trim") if x["cle"] == serie}


def somme_annuelle(serie: str, annee: int) -> float | None:
    """The year's four quarters added up, or None until the fourth is out."""
    lus = comptes_trimestriels(serie)
    trimestres = [lus.get(f"{annee}-Q{t}") for t in range(1, 5)]
    return None if None in trimestres else sum(trimestres)


if __name__ == "__main__":
    rafraichir()
