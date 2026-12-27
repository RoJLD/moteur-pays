"""An institution made from a file that names its pieces: `pieces = ["cotisations", "ventes", "report"]`. No code to write.

It answers for the pieces fitting together, not for the law: which pieces a legal form allows is for whoever writes the file.
"""

from dataclasses import dataclass
from functools import cache
from pathlib import Path

from modules.institution.institution import Institution, lire_institution
from modules.institution.pieces.cotisations import Cotisations, StatutsCotisations
from modules.institution.pieces.dons import Dons, StatutsDons
from modules.institution.pieces.formalites import Formalites, StatutsFormalites
from modules.institution.pieces.partage import Partage, StatutsPartage
from modules.institution.pieces.parts import Parts, StatutsParts
from modules.institution.pieces.report import Report, StatutsReport
from modules.institution.pieces.ventes import StatutsVentes, Ventes
from modules.institution.statuts import REGLES, StatutsInstitution
from modules.reglement import construire, lire_fiche

PIECES: dict[str, tuple[type[StatutsInstitution], type[Institution]]] = {
    "cotisations": (StatutsCotisations, Cotisations),
    "dons": (StatutsDons, Dons),
    "parts": (StatutsParts, Parts),
    "ventes": (StatutsVentes, Ventes),
    "report": (StatutsReport, Report),
    "partage": (StatutsPartage, Partage),
    "formalites": (StatutsFormalites, Formalites),  # without it, a vote takes effect at once
}
RESULTAT = ("report", "partage")  # where the result of the year goes: exactly one


def assembler(pieces: list[str]) -> tuple[type[StatutsInstitution], type[Institution]]:
    """The two classes made of these pieces: the statutes, and the institution."""
    if not isinstance(pieces, list) or not all(isinstance(p, str) for p in pieces) or len(set(pieces)) != len(pieces):
        raise ValueError("pieces: give a list of names, each one once")
    if inconnues := set(pieces) - set(PIECES):
        raise ValueError(f"pieces: unknown {', '.join(sorted(inconnues))}, choose among {', '.join(PIECES)}")
    if len(set(pieces) & set(RESULTAT)) != 1:
        raise ValueError(f"pieces: the result of the year needs one of {', '.join(RESULTAT)}")
    for p in pieces:
        if manquantes := [q for q in PIECES if q not in pieces and issubclass(PIECES[p][1], PIECES[q][1])]:
            raise ValueError(f"pieces: {p} needs {', '.join(manquantes)}")
    return _assembler(tuple(p for p in PIECES if p in pieces))  # the order in the file changes nothing


@cache
def _assembler(pieces: tuple[str, ...]) -> tuple[type[StatutsInstitution], type[Institution]]:
    # A piece that another one already contains comes with it.
    utiles = [p for p in pieces if not any(q != p and issubclass(PIECES[q][1], PIECES[p][1]) for q in pieces)]
    statuts, institutions = zip(*(PIECES[p] for p in utiles), strict=True)
    faite = dataclass(frozen=True, kw_only=True)(type("StatutsAssembles", statuts, {"__module__": __name__}))
    return faite, type("InstitutionAssemblee", institutions, {"__module__": __name__})


def lire_statuts(chemin: Path | str) -> tuple[StatutsInstitution, type[Institution]]:
    """Statutes from a file, or from the name of one of `regles/institutions`, and the class that applies them."""
    chemin = Path(chemin) if str(chemin).endswith(".toml") else REGLES / "institutions" / f"{chemin}.toml"
    fiche = lire_fiche(chemin)
    try:
        statuts, institution = assembler(fiche.pop("pieces", []))
    except ValueError as err:
        raise ValueError(f"{chemin.name}: {err}") from err
    return construire(statuts, fiche, chemin.name), institution


def creer(chemin: Path | str, code: str) -> Institution:
    """A new institution, ready to be founded."""
    statuts, institution = lire_statuts(chemin)
    return institution(statuts, code)


def relire(dossier: Path, chemin: Path | str, code: str) -> Institution:
    """The institution as last saved by `ecrire`."""
    statuts, institution = lire_statuts(chemin)
    return lire_institution(institution, dossier, statuts, code)
