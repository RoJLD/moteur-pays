"""Refresh France's frozen extracts: `python -m packs.fr.extraire`."""

from packs.fr.pack import PACK

if __name__ == "__main__":
    PACK.rafraichir(("dette", "flux_dette"), fmi=False)
