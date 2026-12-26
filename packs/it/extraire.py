"""Refresh Italy's frozen extracts: `python -m packs.it.extraire`."""

from packs.it.pack import PACK

if __name__ == "__main__":
    PACK.rafraichir(("perspectives",))
