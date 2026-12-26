"""Ask people questions and count their answers, without keeping who answered what, nor which answers came together."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from modules.reglement import Irregularite

UN, PLUSIEURS, AVIS, LIBRE = "un", "plusieurs", "avis", "libre"
GENRES = {
    UN: "Une seule réponse parmi une liste",
    PLUSIEURS: "Plusieurs réponses parmi une liste",
    AVIS: "Un avis, de tout à fait contre à tout à fait pour",
    LIBRE: "Une réponse écrite",
}
ECHELLE = ("Tout à fait contre", "Plutôt contre", "Sans avis", "Plutôt pour", "Tout à fait pour")
LIBRE_MAX = 2_000


@dataclass(frozen=True)
class Question:
    texte: str
    genre: str
    options: tuple[str, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "options", ECHELLE if self.genre == AVIS else tuple(self.options))
        if self.genre not in GENRES:
            raise ValueError(f"unknown kind of question: {self.genre}")
        if not self.texte.strip():
            raise Irregularite("Écrivez la question")
        if self.genre in (UN, PLUSIEURS) and (len(self.options) < 2 or len(set(self.options)) != len(self.options)):
            raise Irregularite(f"« {self.texte} » : il faut au moins deux réponses différentes")
        if self.genre == LIBRE and self.options:
            raise ValueError("a written answer has no list")


def lire_reponses(questions: Sequence[Question], reponses: Sequence[Sequence[str]]) -> list[list[str]]:
    """One list for each question, checked. An empty one means no answer, which is always allowed, but not everywhere."""
    if len(reponses) != len(questions):
        raise Irregularite("Répondez à toutes les questions, ou laissez-en vides")
    lues = []
    for q, r in zip(questions, reponses, strict=True):
        if q.genre == LIBRE:
            r = [" ".join(x.split()) for x in r if x.strip()]
            if any(len(x) > LIBRE_MAX for x in r):
                raise Irregularite(f"Une réponse écrite fait au plus {LIBRE_MAX} caractères")
        elif set(r) - set(q.options):
            raise Irregularite(f"Réponse inconnue à « {q.texte} »")
        if q.genre != PLUSIEURS and len(r) > 1:
            raise Irregularite(f"Une seule réponse à « {q.texte} »")
        lues.append(sorted(set(r)))
    if not any(lues):
        raise Irregularite("Répondez au moins à une question")
    return lues


def separer(questions: Sequence[Question], bulletins: Sequence[Sequence[Sequence[str]]]) -> list[list[str]]:
    """All the answers to each question, sorted: how one person answered several questions can no longer be read."""
    return [sorted(x for b in bulletins for x in b[i]) for i in range(len(questions))]


def compter(question: Question, reponses: Sequence[str]) -> list[tuple[str, int]]:
    """Every option with its number of answers, in the order it was offered. Not for written answers."""
    voix = Counter(reponses)
    return [(o, voix[o]) for o in question.options]
