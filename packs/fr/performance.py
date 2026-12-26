"""France's own targets for each budget programme, and what was reached, from the annual performance reports.

`python -m packs.fr.performance` downloads them again into `packs/fr/performance/extraits/`, one table per year.
"""

from pathlib import Path

from packs.commun import Dossier
from packs.fr.donnees_publiques import exporter, fiche

DOSSIER = Dossier(Path(__file__).parent / "performance")
COLONNES = (
    "code_mission", "mission", "code_programme", "programme", "code_indicateur", "indicateur", "sous_indicateur", "unite",
    "sens", "contexte", "avant", "cible", "constat", "cible_suivante", "avis",
)  # fmt: skip
COMMUNES = {"code_mission": "code_mission", "mission": "mission", "code_programme": "code_programme", "programme": "programme",
            "indicateur": "libelle_indicateur", "sous_indicateur": "libelle_sous_indicateur", "unite": "unite"}  # fmt: skip
# For each year reported: the dataset, and the columns whose name changes from one year to the next.
JEUX = {
    2024: ("performance-de-la-depense",
           {"code_indicateur": "code_indicateur", "avant": "exec_2023", "cible": "2024_cible", "constat": "exec_2024",
            "cible_suivante": "2025_cible", "avis": "atteinte_de_la_cible_2024"}),
    2025: ("performance-de-la-depense-rap-2025",
           {"code_indicateur": "code_externe_indicateur", "sens": "evolution", "contexte": "contexte", "avant": "exec_2024",
            "cible": "2025_cible", "constat": "exec_2025", "cible_suivante": "2026_cible", "avis": "atteinte_de_la_cible_2025"}),
}  # fmt: skip


def extraire() -> None:
    fiches = {}
    for annee, (jeu, propres) in JEUX.items():
        colonnes = COMMUNES | propres
        lignes = [
            tuple(" ".join((x[colonnes[c]] or "").split()) if c in colonnes else "" for c in COLONNES)
            for x in exporter(jeu)
            if x["type_de_secteur"] == "Programme"  # a mission's indicators are repeated from its programmes
        ]
        nom = f"performance_{annee}"
        fiches[nom] = DOSSIER.figer_table(nom, COLONNES, sorted(lignes), fiche(jeu))
        print(nom, len(lignes))
    DOSSIER.ecrire_manifeste(fiches)


if __name__ == "__main__":
    extraire()
