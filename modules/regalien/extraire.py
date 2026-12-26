"""Freeze the two tables this module adds to the packs.

python -m modules.regalien.extraire          # spending on defence and public order by level of government, every country
python -m modules.regalien.extraire fr       # one country; France also gets the jobs of the State by programme
"""

import sys

from modules.dette_publique.scenarios import RACINE
from packs.commun import Dossier
from packs.fr.donnees_publiques import exporter, fiche
from packs.ocde import table

OCDE = {"fr": "FRA", "de": "DEU", "it": "ITA", "us": "USA", "kr": "KOR", "jp": "JPN"}
FONCTIONS = ("GF02", "GF03", "GF0301", "GF0302", "GF0303", "GF0304")
NIVEAUX = {"S1311": "État", "S1312": "États fédérés", "S1313": "Collectivités locales", "S1314": "Sécurité sociale"}
TABLES = {
    "niveaux": (
        "Dépenses des administrations publiques pour la défense et l'ordre public, par niveau d'administration, annuel",
        "OECD.SDD.NAD,DSD_NASEC10@DF_TABLE11,1.1",
        "A.{pays}." + "+".join(("S13", *NIVEAUX)) + "..D.OTE.." + "+".join(FONCTIONS) + ".XDC....",
    )
}
EMPLOIS = "etpt-par-ministere-mission-programme-pour-le-bg-et-les-ba-lfi-2023"


def _emplois(dossier: Dossier) -> dict:
    total: dict[str, float] = {}
    for x in exporter(EMPLOIS):
        programme = str(int(float(x["code_programme"])))
        total[programme] = total.get(programme, 0.0) + float(x["etpt_lfi_2023"] or 0)
    lignes = [(p, f"{v:.2f}") for p, v in sorted(total.items())]
    return dossier.figer_table("emplois", ("programme", "emplois"), lignes, fiche(EMPLOIS))


def extraire(pays: str) -> None:
    dossier = Dossier(RACINE / "packs" / pays / "regalien")
    dossier.racine.mkdir(exist_ok=True)
    fiches = {"niveaux": dossier.figer("niveaux", *table("niveaux", OCDE[pays], "2009", TABLES))}
    if pays == "fr":
        fiches["emplois"] = _emplois(dossier)
    dossier.ecrire_manifeste(fiches)
    print(pays, {nom: f["observations"] for nom, f in fiches.items()})


if __name__ == "__main__":
    for code in sys.argv[1:] or OCDE:
        extraire(code)
