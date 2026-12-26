"""Refresh Brazil's frozen extracts: `python -m packs.br.extraire`."""

from packs.br.pack import DOSSIER
from packs.fmi import rafraichir_fmi

if __name__ == "__main__":
    rafraichir_fmi(DOSSIER, "BRA", "BR")
