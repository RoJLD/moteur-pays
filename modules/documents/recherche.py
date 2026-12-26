"""Find words in what a body has written, whatever the accents and capitals. A plain read of everything: groups are small."""

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

LIGATURES = {"œ": "oe", "æ": "ae", "’": "'", "\u00a0": " ", "\u202f": " "}
AUTOUR = 80  # characters shown on each side of a word found


@dataclass(frozen=True)
class Fiche:
    genre: str
    titre: str
    texte: str
    lien: str
    jour: date


@dataclass(frozen=True)
class Trouve:
    fiche: Fiche
    avant: str  # the passage, cut around the first word found
    mot: str
    apres: str


def simplifier(texte: str) -> tuple[str, list[int]]:
    """Lower case without accents, and for each character kept its place in the original."""
    lettres, places = [], []
    for i, c in enumerate(texte):
        for x in unicodedata.normalize("NFD", LIGATURES.get(c.lower(), c.lower())):
            if not unicodedata.combining(x):
                lettres.append(x)
                places.append(i)
    return "".join(lettres), places


def chercher(requete: str, fiches: Iterable[Fiche], limite: int = 50) -> list[Trouve]:
    """Everything that holds all the words. Those with every word in their title come first, then the latest."""
    mots = simplifier(requete)[0].split()
    if not mots:
        return []
    trouves = []
    for f in fiches:
        titre, (texte, places) = simplifier(f.titre)[0], simplifier(f.texte)
        if not all(m in titre or m in texte for m in mots):
            continue
        debuts = [(texte.index(m), m) for m in mots if m in texte]
        if debuts:
            i, m = min(debuts)
            a, b = places[i], places[i + len(m) - 1] + 1
            debut, fin = max(0, a - AUTOUR), b + AUTOUR
            passage = ("… " * (debut > 0) + f.texte[debut:a], f.texte[a:b], f.texte[b:fin] + " …" * (fin < len(f.texte)))
        else:
            passage = (f.texte[: 2 * AUTOUR], "", "")
        trouves.append((all(m in titre for m in mots), f.jour, Trouve(f, *passage)))
    trouves.sort(key=lambda x: x[:2], reverse=True)
    return [t for *_, t in trouves[:limite]]
