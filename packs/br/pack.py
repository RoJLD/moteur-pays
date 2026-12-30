"""Brazil, the first country outside the OECD: read from the IMF, see `packs/fmi.py`."""

from functools import cache
from pathlib import Path

from packs.fmi import PackFMI

NOM, MONNAIE = "Brésil", "R$"
ARRONDI = 1000.0  # M BRL: the interest of the last two years is only known to the nearest billion or worse
PERIMETRES = ("large",)
AJUSTEMENT_EXACT = False
ORIGINE_AJUSTEMENT = "les emprunts nets publiés par le FMI, moins le déficit"
SOUS_SECTEURS = {"S1311": "État fédéral", "S1312": "États fédérés", "S1313": "Communes"}

PACK = PackFMI(Path(__file__).parent, SOUS_SECTEURS)
DOSSIER, lire, toml, manifeste = PACK.dossier, PACK.lire, PACK.toml, PACK.manifeste
maturites, dette_trimestrielle, depots = PACK.maturites, PACK.dette_trimestrielle, PACK.depots
charger = cache(PACK.charger)
