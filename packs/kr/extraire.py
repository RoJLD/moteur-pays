"""Refresh South Korea's frozen extracts: `python -m packs.kr.extraire`."""

from packs.kr.pack import DOSSIER
from packs.ocde import rafraichir

if __name__ == "__main__":
    rafraichir(DOSSIER, "KOR", ("pib", "apu", "dette", "comptes", "financiers", "stocks", "perspectives"))
