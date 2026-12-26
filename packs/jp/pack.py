"""Japan. Read like any OECD country; its government accounts come out a year later than its debt."""

from functools import cache
from pathlib import Path

from packs.ocde import PackOCDE

NOM, MONNAIE = "Japon", "¥"
ARRONDI = 1000.0  # M JPY: the sources round to the nearest 100 million
PERIMETRES = ("large", "maastricht")  # the first one is the default
AJUSTEMENT_EXACT = False
ORIGINE_AJUSTEMENT = "tiré des emprunts nets des comptes financiers"
SOUS_SECTEURS = {"S1311": "État et organismes centraux", "S1313": "Collectivités locales", "S1314": "Sécurité sociale"}


class PackJP(PackOCDE):
    def part_refinancee(self, periode: str) -> float:
        """The OECD has no residual maturity for Japan."""
        return self.toml("saisis.toml")["part_refinancee"][periode[:4]]


PACK = PackJP(Path(__file__).parent, "JPN", SOUS_SECTEURS)
DOSSIER, lire, toml, manifeste = PACK.dossier, PACK.lire, PACK.toml, PACK.manifeste
maturites, dette_trimestrielle = PACK.maturites, PACK.dette_trimestrielle
charger = cache(PACK.charger)
