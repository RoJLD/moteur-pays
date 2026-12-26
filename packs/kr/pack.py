"""South Korea. Read like any OECD country; the debt of the last year is in `saisis.toml` until the OECD has it."""

from functools import cache
from pathlib import Path

from packs.ocde import PackOCDE

NOM, MONNAIE = "Corée du Sud", "₩"
ARRONDI = 1000.0  # M KRW: the sources round to the nearest 100 million
PERIMETRES = ("large",)  # the debt of the last year is only known in this scope
AJUSTEMENT_EXACT = False
ORIGINE_AJUSTEMENT = "l'excédent de la sécurité sociale, placé, et la hausse nette des autres créances des administrations"
SOUS_SECTEURS = {"S1311": "État et organismes centraux", "S1313": "Collectivités locales", "S1314": "Sécurité sociale"}


class PackKR(PackOCDE):
    def ajustements(self, solde: dict[int, float], perimetre: str) -> dict[int, float]:
        """Net borrowing is not at the OECD, so this adds up what the borrowed money is known to have bought.

        The pension funds' surplus is invested and repays no debt. The government's other claims (F8), net of what it owes
        in the same way, rose by 16 points of GDP from 2015 to 2025; the OECD shows no loan by Korean government, so its
        lending is probably there. The pension funds may hold some of them: that part would be counted twice.
        """
        fonds = self._serie("apu", SECTOR="S1314", TRANSACTION="B9")
        creances, dettes = (
            self._serie("stocks", SECTOR="S13", INSTR_ASSET="F8", ACCOUNTING_ENTRY=sens, MATURITY="T") for sens in ("A", "L")
        )
        net = {a: creances[a] - dettes[a] for a in creances}
        return {a: v + net[a] - net[a - 1] for a, v in fonds.items() if a in net and a - 1 in net}


PACK = PackKR(Path(__file__).parent, "KOR", SOUS_SECTEURS)
DOSSIER, lire, toml, manifeste = PACK.dossier, PACK.lire, PACK.toml, PACK.manifeste
maturites, dette_trimestrielle = PACK.maturites, PACK.dette_trimestrielle
charger = cache(PACK.charger)
