"""Refresh Germany's frozen extracts: `python -m packs.de.extraire`."""

from packs.de.pack import PACK

if __name__ == "__main__":
    PACK.rafraichir(("perspectives",))
