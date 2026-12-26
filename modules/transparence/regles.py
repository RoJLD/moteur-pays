"""What a country, a body or an association asks to be made public, and by when. A field left out asks for nothing."""

from dataclasses import dataclass
from pathlib import Path

from modules.reglement import Delai, construire, lire_delai, lire_fiche

DELAIS = ("depot", "modification", "fin_de_fonctions", "cadeau", "publication_rencontre", "inscription", "bilan")


@dataclass(frozen=True)
class ReglesTransparence:
    nom: str
    source: str
    # Interests of those who decide
    depot: Delai | None = None  # to declare, after taking office
    modification: Delai | None = None  # to declare what changed since
    fin_de_fonctions: Delai | None = None  # to declare once more, after leaving
    interets_passes_mois: int = 0  # an interest that ended this long ago still counts
    apres_fonctions_mois: int = 0  # how long a new job must be cleared first
    cadeau_seuil: float | None = None  # value from which a gift is declared
    cadeau: Delai | None = None
    masquer: tuple[str, ...] = ()  # fields of an interest never made public
    # Meetings
    publication_rencontre: Delai | None = None
    inscription_requise: bool = False  # no meeting with someone who is not on the register
    # Those who come to influence a decision
    seuil_actions: int | None = None  # contacts of their own initiative that make registration compulsory
    seuil_mois: int = 12  # over which they are counted
    inscription: Delai | None = None  # to register, from the contact that reached the threshold
    bilan_mois: int = 12  # length of the period each report covers: a multiple of months within a year
    bilan: Delai | None = None  # to report, after the period

    def __post_init__(self):
        for champ in DELAIS:
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, lire_delai(valeur, champ))
        object.__setattr__(self, "masquer", tuple(self.masquer))
        if 12 % self.bilan_mois:
            raise ValueError("a report covers a month, a quarter, a half-year or a year")
        if (self.cadeau_seuil is None) != (self.cadeau is None):
            raise ValueError("gifts need both a value and a time to declare them")
        if (self.seuil_actions is None) != (self.inscription is None):
            raise ValueError("registration needs both a threshold and a time to register")
        if self.seuil_actions is not None and self.seuil_actions < 1:
            raise ValueError("registration starts from one contact at least")


def lire_regles_transparence(chemin: Path) -> ReglesTransparence:
    return construire(ReglesTransparence, lire_fiche(chemin), chemin.name)
