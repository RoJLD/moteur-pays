"""What every expectation shares: its margin, drawn from past errors, and how figures are written in French."""

from collections.abc import Iterable
from pathlib import Path

RACINE = Path(__file__).parents[2]
DOSSIER = RACINE / "attentes" / "fr"


def marge(erreurs: Iterable[float]) -> float:
    """The error that eight past trials out of ten did not exceed."""
    tries = sorted(abs(e) for e in erreurs)
    rang = 0.8 * (len(tries) - 1)
    bas = int(rang)
    haut = min(bas + 1, len(tries) - 1)
    return tries[bas] + (rang - bas) * (tries[haut] - tries[bas])


def nombre(x: float, decimales: int = 1, signe: bool = False) -> str:
    x = round(x, decimales) + 0.0  # + 0.0 turns -0.0 into 0.0
    return f"{x:{'+' if signe else ''},.{decimales}f}".replace(",", " ").replace(".", ",").replace("-", "−")


def verdict(ecart: float, marge_: float) -> str:
    return "dans la marge" if abs(ecart) <= marge_ else "hors de la marge"


def ecrire_nouveau(chemin: Path, texte: str) -> None:
    """Freeze an expectation. One that exists is never written again: `tests.yml` also refuses a change made by hand."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with chemin.open("x", encoding="utf-8", newline="\n") as f:
        f.write(texte)
