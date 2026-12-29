"""What rising prices add each year to France's indexed debt, as Insee counts it: `python -m packs.fr.prix`.

Insee multiplies the principal of every indexed bond by the yearly rise in prices seen in October, whatever the bond, and
counts it as interest: https://www.insee.fr/fr/statistiques/documentation/annexe_ir_prov_apu--20260326.pdf. The budget of the
State uses other months, so its own figure differs. Bonds follow prices without tobacco; the index here includes it.
"""

import csv
import io
from pathlib import Path

from packs.bce import API, LICENCE
from packs.commun import Dossier
from packs.ocde import telecharger

DOSSIER = Dossier(Path(__file__).parent / "prix")
CLE = "M.FR+U2.N.000000.4D0.INX"
# Indexed bonds at the end of August 2025, in bn EUR: OATi on French prices, OAT€i on those of the euro area.
# https://www.assemblee-nationale.fr/dyn/17/rapports/cion_fin/l17b1996-tiii-a22_rapport-fond.pdf
ENCOURS = {"FR": 66.2, "U2": 235.8}


def rafraichir() -> None:
    url = f"{API}/HICP/{CLE}?startPeriod=2014-01&detail=dataonly&format=csvdata"
    lignes = [(x["KEY"], x["TIME_PERIOD"], x["OBS_VALUE"]) for x in csv.DictReader(io.StringIO(telecharger(url, "*/*")))]
    fiche = {
        "titre": "Indice des prix à la consommation harmonisé, France et zone euro, mensuel, 2025 = 100",
        "source": "BCE, ECB Data Portal, jeu HICP",
        "producteur": "Eurostat et Insee",
        "licence": LICENCE,
        "url": url,
    }
    x = DOSSIER.figer("prix", lignes, fiche)
    DOSSIER.ecrire_manifeste({"prix": x})
    print(f"prix: {x['observations']} observations")


def hausse(annee: int) -> float | None:
    """From October to October, each index weighted by the bonds that follow it. None until October is out."""
    indices = {(x["cle"].split(".")[2], x["periode"]): x["valeur"] for x in DOSSIER.lire("prix")}
    hausses = []
    for zone, poids in ENCOURS.items():
        avant, apres = (indices.get((zone, f"{a}-10")) for a in (annee - 1, annee))
        if avant is None or apres is None:
            return None
        hausses.append(poids * (apres / avant - 1))
    return sum(hausses) / sum(ENCOURS.values())


if __name__ == "__main__":
    rafraichir()
