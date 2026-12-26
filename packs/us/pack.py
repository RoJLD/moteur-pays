"""The United States. Read like any OECD country, except for three things its accounts do differently."""

from functools import cache
from pathlib import Path

from packs.ocde import PackOCDE

NOM, MONNAIE = "États-Unis", "$"
ARRONDI = 10.0  # M USD
PERIMETRES = ("large", "maastricht")  # the first one is the default
AJUSTEMENT_EXACT = False
ORIGINE_AJUSTEMENT = "tiré des emprunts nets des comptes financiers"
SOUS_SECTEURS = {"S1311": "État fédéral", "S1312": "États et collectivités locales"}


class PackUS(PackOCDE):
    def interets_fictifs(self) -> dict[int, float]:
        """Interest that BEA imputes on what public employers owe their pension plans. The debt here leaves that out."""
        federal, local = (self._serie("retraites", SERIE=s) for s in ("Y282RC", "Y315RC"))
        return {a: federal[a] + local[a] for a in federal}

    def ecart_statistique(self) -> dict[int, float]:
        return self._serie("ecart_statistique")

    def part_refinancee(self, periode: str) -> float:
        """The OECD has no residual maturity for the United States: take the Treasury's marketable long securities."""
        an = int(periode[:4])
        titres = [(int(x["ECHEANCE"]), x["valeur"]) for x in self.lire_une_fois("echeances") if x["annee"] == an]
        return sum(v for e, v in titres if e == an + 1) / sum(v for _, v in titres)


PACK = PackUS(Path(__file__).parent, "USA", SOUS_SECTEURS)
DOSSIER, lire, toml, manifeste = PACK.dossier, PACK.lire, PACK.toml, PACK.manifeste
maturites, dette_trimestrielle = PACK.maturites, PACK.dette_trimestrielle
charger = cache(PACK.charger)
