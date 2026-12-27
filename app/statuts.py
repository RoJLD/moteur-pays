"""The statutes of a group that is an association, or an institution composed in the app, as they were the day it was created."""

from functools import cache, cached_property

from modules.association.statuts import Statuts, lire_statuts
from modules.comptabilite.regles import ReglesComptables
from modules.deliberation.actes import lire_regles_actes
from modules.deliberation.assemblees import lire_assemblee
from modules.deliberation.votes import lire_regle
from modules.dette_publique.scenarios import RACINE
from modules.institution.fabrique import assembler
from modules.institution.institution import Institution
from modules.institution.statuts import StatutsInstitution
from modules.registres.regles import ReglesRegistres
from modules.reglement import construire, lire_fiche

ASSOCIATION = assembler(["cotisations", "dons", "report"])[1]  # what the statutes of `regles/associations` apply to


@cache
def annexes(nom: str) -> dict[str, str]:
    """The rule files that these statutes name and that a group does not choose by itself: {path under `regles`: text}."""
    s = lire_statuts(nom)
    chemins = [f"assemblees/{s.assemblee}", *(f"votes/{v}" for v in s.votes.values())]
    return {x: (RACINE / "regles" / f"{x}.toml").read_text(encoding="utf-8") for x in chemins}


def lire_copie(fiche, lues: dict, registres: ReglesRegistres, comptabilite: ReglesComptables) -> Statuts:
    """Statutes that read nothing on disk: `lues` holds the annexes, and the group's own registers and books serve for the rest."""
    return construire(_sans_disque(Statuts, lues, registres, comptabilite), lire_fiche(fiche), fiche.name)


def lire_composee(
    fiche, lues: dict, registres: ReglesRegistres, comptabilite: ReglesComptables
) -> tuple[StatutsInstitution, type[Institution]]:
    """The same for statutes that name their pieces, with the class that applies them."""
    valeurs = lire_fiche(fiche)
    statuts, institution = assembler(valeurs.pop("pieces"))
    return construire(_sans_disque(statuts, lues, registres, comptabilite), valeurs, fiche.name), institution


def _sans_disque(classe: type, lues: dict, registres: ReglesRegistres, comptabilite: ReglesComptables) -> type:
    remplaces = {
        "regles_registres": registres,
        "regles_comptables": comptabilite,
        "regles_assemblee": cached_property(lambda s: lire_assemblee(lues[f"assemblees/{s.assemblee}"])),
        "regles_votes": cached_property(lambda s: {k: lire_regle(lues[f"votes/{v}"]) for k, v in s.votes.items()}),
        "regles_actes": cached_property(lambda s: lire_regles_actes(lues[f"actes/{s.formalites.actes}"])),
    }
    return type("StatutsDuGroupe", (classe,), remplaces)
