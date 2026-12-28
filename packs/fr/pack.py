"""France. Read like any euro area country."""

from pathlib import Path

from packs import bce
from packs.fr import insee

NOM, MONNAIE = "France", "€"
ARRONDI = 10.0  # M EUR: the sources round each series to the nearest million
AJUSTEMENT_EXACT = True  # a published series; elsewhere it is only rebuilt
ORIGINE_AJUSTEMENT = "publié par les statisticiens"
PERIMETRES = ("maastricht", "large")  # the first one is the default
SOUS_SECTEURS = {"S1311": "État et organismes centraux", "S1313": "Collectivités locales", "S1314": "Sécurité sociale"}

PACK = bce.PackBCE(Path(__file__).parent, "FR", "FRA", SOUS_SECTEURS, "Insee", "Banque de France")
OCDE = PACK.ocde
DOSSIER, lire, toml, manifeste = PACK.dossier, PACK.lire, PACK.toml, PACK.manifeste
charger, maturites = PACK.charger, PACK.maturites
dette_trimestrielle = insee.dette_trimestrielle  # Insee has the last quarter a month before the ECB
