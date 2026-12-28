"""Check a box, or start again from it, from the command line: what one does on the first sound machine."""

import os
from datetime import date
from pathlib import Path

from modules.continuite.boitier import controler, relire
from modules.continuite.reprise import lire_cahier, ressaisir
from modules.reglement import Irregularite

USAGE = """Usage :
  python lancer.py continuite controler BOITIER [EMPREINTE]
  python lancer.py continuite reprendre BOITIER CAHIER.toml NOUVEAU_DOSSIER AAAA-MM-JJ AUTEUR"""


def lancer(options: list[str]) -> int:
    try:
        if options[0] == "controler" and len(options) in (2, 3):
            return _controler(Path(options[1]), options[2] if len(options) == 3 else None)
        if options[0] == "reprendre" and len(options) == 6:
            return _reprendre(*map(Path, options[1:4]), date.fromisoformat(options[4]), options[5])
    except (Irregularite, ValueError, OSError) as e:
        print(f"Impossible : {e}")
        return 1
    raise SystemExit(USAGE)


def _controler(boitier: Path, empreinte: str | None) -> int:
    if fautes := controler(boitier, empreinte):
        print("\n".join(fautes))
        return 1
    commune, _ = relire(boitier)
    print(f"Boîtier intact et lisible : {commune.institution}.")
    if empreinte is None:
        print("Sans l'empreinte notée sur papier, un boîtier refait par un attaquant ne se verrait pas.")
    return 0


def _reprendre(boitier: Path, cahier: Path, vers: Path, jour: date, auteur: str) -> int:
    if vers.exists() and any(vers.iterdir()):
        raise Irregularite(f"{vers} n'est pas vide : choisir un dossier neuf")
    commune, regles = relire(boitier)
    r = ressaisir(commune, lire_cahier(cahier), regles, jour, auteur)
    print("\n".join(r.faites))
    if r.refus:
        print("\nRien n'est repris. À corriger :\n" + "\n".join(r.refus))
        return 1
    if r.suites:
        print("\nÀ régler à la main :\n" + "\n".join(r.suites))
    r.commune.ecrire(vers)
    os.chmod(vers, 0o700)
    print(f"\nCommune à jour dans {vers}.")
    return 0
