"""Freeze who gives aid to whom, and who sells which goods to whom: `python -m packs.aide_commerce.extraire`.

The trade table is balanced by the OECD: what one country sells is what the other buys, so imports are read as the partners' exports.
"""

import csv
import io
import json

from packs.aide_commerce.donnees import DECLARANTS, DEPENSES, DONATEURS, DOSSIER, MONDE, PARTENAIRES, PRODUITS, SECTEURS
from packs.ocde import API, LICENCES, telecharger

AIDE = "OECD.DCD.FSD,DSD_DAC1@DF_DAC1,1.8"
RECEVEURS = "OECD.DCD.FSD,DSD_DAC2@DF_DAC2A,1.8"
PAR_SECTEUR = "OECD.DCD.FSD,DSD_DAC1@DF_DAC5,1.7"
LIENS = "OECD.DCD.FSD,DSD_DAC1@DF_DAC7B,1.1"
COMMERCE = "OECD.SDD.TPS,DSD_BIMTS@DF_BIMTS_CPA_2_1,1.1"
ANNEES_PRODUITS = (2019, 2021, 2024, 2025)
CSV = "application/vnd.sdmx.data+csv; charset=utf-8"


def _lire(flux: str, cle: str, debut: int, fin: int | None = None) -> tuple[list[dict[str, str]], str]:
    url = f"{API}/{flux}/{cle}?startPeriod={debut}{f'&endPeriod={fin}' if fin else ''}&dimensionAtObservation=AllDimensions"
    return [x for x in csv.DictReader(io.StringIO(telecharger(url, CSV))) if x["OBS_VALUE"]], url


def _figer(nom: str, titre: str, jeu: str, url: str, champs: tuple[str, ...], lignes: list[dict[str, str]]) -> dict:
    fiche = {
        "titre": titre,
        "source": f"OCDE, jeu {jeu}",
        "producteur": "OCDE",
        "licence": LICENCES["OCDE"],
        "url": url,
    }
    return DOSSIER.figer_table(nom, champs, sorted({tuple(x[c] for c in champs) for x in lignes}), fiche)


def aide() -> dict:
    """What each donor gives, by kind of spending, in national currency: grant equivalent, and net payments before 2018."""
    donateurs, mesures = "+".join(DONATEURS.values()), "+".join(DEPENSES)
    lignes, url = _lire(AIDE, f"{donateurs}._Z.{mesures}._Z.1140+1160.XDC+USD+PT_B5G.V+_Z", 2010)
    champs = ("DONOR", "MEASURE", "FLOW_TYPE", "UNIT_MEASURE", "TIME_PERIOD", "OBS_VALUE")
    titre = "Aide publique au développement par type de dépense, versements nets (1140) et équivalent-don (1160), millions"
    return _figer("aide", titre, "DF_DAC1", url, champs, lignes)


def receveurs() -> dict:
    lignes, url = _lire(RECEVEURS, f"{'+'.join(DONATEURS.values())}..206.USD.V", 2019)
    titre = "Aide publique au développement par receveur, versements nets, millions de dollars courants"
    return _figer("receveurs", titre, "DF_DAC2A", url, ("DONOR", "RECIPIENT", "TIME_PERIOD", "OBS_VALUE"), lignes)


def secteurs() -> dict:
    lignes, url = _lire(PAR_SECTEUR, f"{'+'.join(DONATEURS.values())}.{'+'.join(SECTEURS)}.528....V", 2019)
    titre = "Engagements d'aide bilatérale par secteur, millions de dollars courants"
    return _figer("secteurs", titre, "DF_DAC5", url, ("DONOR", "SECTOR", "TIME_PERIOD", "OBS_VALUE"), lignes)


def liens() -> dict:
    """Aid that must be spent on the donor's own firms."""
    lignes, url = _lire(LIENS, f"{'+'.join(DONATEURS.values())}.74.500+510+520+530._Z.USD.V._Z", 2019)
    titre = "Engagements d'aide bilatérale selon qu'ils sont liés à des achats au donateur, millions de dollars courants"
    return _figer("liens", titre, "DF_DAC7B", url, ("DONOR", "TYING_STATUS", "TIME_PERIOD", "OBS_VALUE"), lignes)


def _noms(liste: str) -> dict[str, str]:
    texte = telecharger(
        f"{API.removesuffix('/data')}/codelist/{liste}", "application/vnd.sdmx.structure+json; version=1.0; charset=utf-8"
    )
    return {c["id"]: c["names"].get("fr") or c["names"]["en"] for c in json.loads(texte)["data"]["codelists"][0]["codes"]}


def pays(codes: set[str]) -> dict:
    """The names the OECD gives, for the codes the other extracts use."""
    noms = _noms("OECD/CL_AREA/1.9") | _noms("OECD.DCD.FSD/CL_AREA_ORG/1.6")
    lignes = [{"CODE": c, "NOM": noms[c]} for c in codes]
    return _figer("pays", "Noms des pays et des zones", "CL_AREA et CL_AREA_ORG", f"{API}/", ("CODE", "NOM"), lignes)


def echanges() -> dict:
    """Goods sold each year to every partner, and bought from it, all products together."""
    d = "+".join(DECLARANTS.values())
    ventes, url = _lire(COMMERCE, f"{d}..X.C._T._Z.A.USD_EXC.B", 2015)
    achats, _ = _lire(COMMERCE, f".{d}.X.C._T._Z.A.USD_EXC.B", 2015)
    champs = ("REF_AREA", "COUNTERPART_AREA", "TIME_PERIOD", "OBS_VALUE")
    return _figer(
        "echanges", "Échanges de biens équilibrés, tous produits, millions de dollars", "DF_BIMTS", url, champs, ventes + achats
    )


def produits() -> dict:
    """The same by product, for the partners of `PARTENAIRES` and the whole world."""
    d, p, codes = "+".join(DECLARANTS.values()), "+".join((*PARTENAIRES, MONDE)), "+".join(PRODUITS)
    lignes, url = [], ""
    for annee in ANNEES_PRODUITS:
        for cle in (f"{d}.{p}", f"{p}.{d}"):
            lues, adresse = _lire(COMMERCE, f"{cle}.X.C.{codes}._Z.A.USD_EXC.B", annee, annee)
            lignes, url = lignes + lues, url or adresse
    champs = ("REF_AREA", "COUNTERPART_AREA", "PRODUCT_CPA", "TIME_PERIOD", "OBS_VALUE")
    titre = "Échanges de biens équilibrés par produit (CPA 2.1), millions de dollars"
    return _figer("produits", titre, "DF_BIMTS_CPA_2_1", url, champs, lignes)


def extraire() -> None:
    fiches = {f.__name__: f() for f in (aide, receveurs, secteurs, liens, echanges, produits)}
    codes = {x["RECIPIENT"] for x in _tout_juste("receveurs")} | {
        x[c] for x in _tout_juste("echanges") for c in ("REF_AREA", "COUNTERPART_AREA")
    }
    DOSSIER.ecrire_manifeste(fiches | {"pays": pays(codes)})


def _tout_juste(nom: str) -> list[dict[str, str]]:
    """An extract just written, whose digest is not in the manifest yet."""
    with (DOSSIER.racine / "extraits" / f"{nom}.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


if __name__ == "__main__":
    extraire()
    print(f"Extraits figés dans {DOSSIER.racine / 'extraits'}")
