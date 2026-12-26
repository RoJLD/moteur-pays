"""Italy. Read like any euro area country."""

from pathlib import Path

from packs import bce

NOM, MONNAIE = "Italie", "€"
ARRONDI = 10.0  # M EUR: the sources round each series to the nearest million
AJUSTEMENT_EXACT = True  # a published series; elsewhere it is only rebuilt
ORIGINE_AJUSTEMENT = "publié par les statisticiens"
PERIMETRES = ("maastricht",)  # the OECD holds nothing more for this country: its wider total is the Maastricht one
SOUS_SECTEURS = {"S1311": "État et organismes centraux", "S1313": "Collectivités locales", "S1314": "Sécurité sociale"}

PACK = bce.PackBCE(Path(__file__).parent, "IT", "ITA", SOUS_SECTEURS, "Istat", "Banca d'Italia")
OCDE = PACK.ocde
DOSSIER, lire, toml, manifeste = PACK.dossier, PACK.lire, PACK.toml, PACK.manifeste
charger, maturites, dette_trimestrielle = PACK.charger, PACK.maturites, PACK.dette_trimestrielle
