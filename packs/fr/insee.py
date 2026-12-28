"""France's quarterly public debt, read where Insee publishes it: `python -m packs.fr.insee`.

The ECB takes up the same figure about a month later. The address is the one Insee's own page of the series calls; it is not
documented, so anything unexpected in the answer is refused rather than guessed.
"""

import json
import re
from pathlib import Path

from packs.commun import Dossier
from packs.ocde import telecharger

SERIE = "010777616"
TITRE = "Dette trimestrielle des administrations publiques au sens de Maastricht - Ensemble"
PAGE = f"https://www.insee.fr/fr/statistiques/serie/{SERIE}"
DOSSIER = Dossier(Path(__file__).parent / "insee")
DEBUT = "2025-Q1"
LIGNE = re.compile(r"<td>(\d{4})</td>\s*<td>T([1-4])</td>\s*<td[^>]*>([^<]*)</td>")


def lire_reponse(texte: str) -> list[tuple[str, str, str]]:
    """(series, quarter, bn EUR) for each quarter of the answer, as published."""
    reponse = json.loads(texte)
    (fiche,) = reponse["series"]
    if (fiche["idbank"], fiche["uniteMesure"], fiche["uniteMuliplicateur"]) != (SERIE, "EUROS", 9) or TITRE not in fiche["titre"]:
        raise RuntimeError(f"Insee, series {SERIE}: not the debt in billions of euros any more")
    corps = reponse["html"].partition("<tbody>")[2]
    lignes = LIGNE.findall(corps)
    if not lignes or len(lignes) != corps.count("<tr>"):
        raise RuntimeError(f"Insee, series {SERIE}: the table is not laid out as before")
    sortie = []
    for annee, trimestre, valeur in lignes:
        # A letter in brackets says that the figure was revised or is provisional.
        nombre = re.sub(r"\(\w+\)|\s|&nbsp;", "", valeur).replace(",", ".")
        sortie.append((SERIE, f"{annee}-Q{trimestre}", str(float(nombre))))
    return sortie


def rafraichir() -> None:
    lignes = [x for x in lire_reponse(telecharger(f"https://www.insee.fr/fr/statistiques/serie/ajax/{SERIE}")) if x[1] >= DEBUT]
    fiche = {
        "titre": f"{TITRE}, Md€",
        "source": f"Insee, série {SERIE}",
        "producteur": "Insee",
        "licence": "Licence Ouverte 2.0 : https://www.insee.fr/fr/information/2008466",
        "url": PAGE,
    }
    DOSSIER.ecrire_manifeste({"dette_trim": DOSSIER.figer("dette_trim", lignes, fiche)})
    print(f"dette_trim: {len(lignes)} observations")


def dette_trimestrielle() -> dict[str, float]:
    """In M EUR, like the rest of the pack."""
    return {x["periode"]: round(x["valeur"] * 1e3, 1) for x in DOSSIER.lire("dette_trim")}


if __name__ == "__main__":
    rafraichir()
