"""Refresh Japan's frozen extracts: `python -m packs.jp.extraire`."""

from packs.jp.pack import DOSSIER
from packs.ocde import rafraichir

if __name__ == "__main__":
    rafraichir(DOSSIER, "JPN", ("pib", "apu", "dette", "flux_dette", "comptes", "financiers", "stocks", "perspectives"))
