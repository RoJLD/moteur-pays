"""Germany. Read like any euro area country, with one more level of government: the Länder."""

from pathlib import Path

from packs import bce

NOM, MONNAIE = "Allemagne", "€"
ARRONDI = 10.0  # M EUR: the sources round each series to the nearest million
AJUSTEMENT_EXACT = True  # a published series; elsewhere it is only rebuilt
ORIGINE_AJUSTEMENT = "publié par les statisticiens"
PERIMETRES = ("maastricht",)  # the OECD holds nothing more for this country: its wider total is the Maastricht one
SOUS_SECTEURS = {"S1311": "État fédéral", "S1312": "Länder", "S1313": "Communes", "S1314": "Sécurité sociale"}

PACK = bce.PackBCE(Path(__file__).parent, "DE", "DEU", SOUS_SECTEURS, "Destatis", "Bundesbank")
OCDE = PACK.ocde
DOSSIER, lire, toml, manifeste = PACK.dossier, PACK.lire, PACK.toml, PACK.manifeste
charger, maturites, dette_trimestrielle = PACK.charger, PACK.maturites, PACK.dette_trimestrielle
