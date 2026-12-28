"""What the formula of the State's grant to communes reads about each of them, and what each was paid.

python -m packs.fr.dgf_criteres      # freeze both from the interior ministry's figures, read at the local finance observatory
"""

import csv
import io
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from packs.commun import Dossier
from packs.fr.donnees_publiques import exporter, telecharger

DOSSIER = Dossier(Path(__file__).parent / "dotations" / "formule")
SITE, JEU = "https://data.ofgl.fr", "dotations-communes"
NOMS = "https://www.insee.fr/fr/statistiques/fichier/8377162/v_commune_2025.csv"
MOUVEMENTS = "https://www.insee.fr/fr/statistiques/fichier/8377162/v_mvt_commune_2025.csv"

FUSION, CHANGE_DE_CODE = "32", "50"  # Insee's codes of events


def _lire(annee: int, categorie: str, variable: str) -> dict[str, str]:
    champs = "code_insee,valeur" + (",commune,code_insee_cheflieu" if variable == "Population DGF" else "")
    ou = f'exercice=date\'{annee}\' and categorie="{categorie}" and variable="{variable}"'
    return {x["code_insee"]: x for x in exporter(JEU, SITE, select=champs, where=ou) if x["valeur"]}


def _metropole(code: str) -> bool:
    return not code.startswith(("97", "98"))


def _court(x: float) -> str:
    return f"{x:.6f}".rstrip("0").rstrip(".")


def extraire() -> None:
    f = DOSSIER.toml("colonnes.toml")
    annee = f["annee"]
    demandes = [(annee, *v) for t in ("criteres", "verses") for v in f[t].values()] + [
        (annee - 1, *v) for v in f["avant"].values()
    ]
    with ThreadPoolExecutor(4) as e:
        lus = dict(zip(demandes, e.map(lambda d: _lire(*d), demandes), strict=True))
    reperes = lus[annee, *f["criteres"]["habitants"]]
    codes = sorted(c for c in reperes if _metropole(c))
    noms = {x["COM"]: x["LIBELLE"] for x in _insee(NOMS) if x["TYPECOM"] == "COM"}
    nouveaux, fusionnees = _mouvements(annee)
    avant = _avant(f, annee, lus, set(codes), nouveaux)
    valeur = lambda x: _court(float(x["valeur"])) if x else ""
    champs = ("code", "nom", "chef_lieu", "fusionnee", *f["criteres"], *(f"avant_{k}" for k in f["avant"]))
    lignes = [
        (
            c,
            noms.get(c) or reperes[c]["commune"].rsplit(" (", 1)[0].title(),
            reperes[c]["code_insee_cheflieu"],
            1 if c in fusionnees else "",
            *(valeur(lus[annee, *v].get(c)) for v in f["criteres"].values()),
            *(_court(avant[k][c]) if avant[k].get(c) else "" for k in f["avant"]),
        )
        for c in codes
    ]
    notice = {"source": [f"{SITE}/explore/dataset/{JEU}/", NOMS, MOUVEMENTS], "producteur": "DGCL", "licence": f["licence"]}
    fiches = {"criteres": DOSSIER.figer_table("criteres", champs, lignes, {"titre": "Critères de répartition"} | notice)}
    lignes = [(c, *(valeur(lus[annee, *v].get(c)) for v in f["verses"].values())) for c in codes]
    fiches["verses"] = DOSSIER.figer_table("verses", ("code", *f["verses"]), lignes, {"titre": "Montants notifiés"} | notice)
    DOSSIER.ecrire_manifeste(fiches)


def _insee(url: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(telecharger(url).decode("utf-8-sig"))))


def _mouvements(annee: int) -> tuple[dict[str, str], set[str]]:
    """New codes of the communes that merged or changed code during the year before, and which new ones come of a merger.
    The few that split are left as they were: nothing published says how last year's money is divided."""
    codes, fusionnees = {}, set()
    for x in _insee(MOUVEMENTS):
        recent = f"{annee - 1}-01-01" < x["DATE_EFF"] <= f"{annee}-01-01"
        if recent and x["MOD"] in (FUSION, CHANGE_DE_CODE) and x["TYPECOM_AV"] == x["TYPECOM_AP"] == "COM":
            codes[x["COM_AV"]] = x["COM_AP"]
            if x["MOD"] == FUSION:
                fusionnees.add(x["COM_AP"])
    return codes, fusionnees


def _avant(f: dict, annee: int, lus: dict, codes: set[str], nouveaux: dict[str, str]) -> dict[str, dict[str, float]]:
    """Last year's figures on this year's map: communes that merged are added up under the new one."""
    sortie: dict[str, dict[str, float]] = {k: defaultdict(float) for k in f["avant"]}
    for k, v in f["avant"].items():
        for c, x in lus[annee - 1, *v].items():
            ici = nouveaux.get(c, c)
            if ici in codes:
                sortie[k][ici] += float(x["valeur"])
    return sortie


if __name__ == "__main__":
    extraire()
    print(f"{len(DOSSIER.lire_table('criteres'))} communes figées")
