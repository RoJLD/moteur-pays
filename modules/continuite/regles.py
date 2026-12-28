"""What a body does when its machines are down: whom to call, what to do first, and how each service goes on without them."""

from dataclasses import dataclass
from pathlib import Path

from modules.reglement import Delai, construire, lire_delai, lire_fiche

REGLES = Path(__file__).parent.parent.parent / "regles" / "continuite"
FEUILLES = ("taches", "numeros", "formulaires", "inscrits", "elus", "paie", "factures", "credits")
# What each kind of slip says, then what it may add.
GENRES = {
    "acte": (("registre", "numero", "valeurs"), ("jugement",)),
    "presences": (("service", "presents"), ()),
    "inscription": (("service", "personne", "famille"), ()),
    "decision": (("objet", "articles"), ("numero", "delegation", "montant")),
    "courrier": (("correspondant", "objet", "service"), ()),
    "facture": (("sens", "compte", "montant", "tiers", "objet", "piece"), ()),
    "paie": (("mois", "verses", "paye_par", "compte"), ()),
    "annulee": ((), ("motif",)),  # a spoilt slip, so that none seems to be missing
}


@dataclass(frozen=True)
class Appui:
    nom: str
    telephone: str = ""


@dataclass(frozen=True)
class GesteDeCrise:
    code: str
    nom: str
    heures: int | None = None  # from the moment the attack is noticed
    appui: str | None = None


@dataclass(frozen=True)
class ServiceAMaintenir:
    code: str
    nom: str
    heures: int  # how long it can stop
    papier: str
    feuilles: tuple[str, ...] = ()
    genres: tuple[str, ...] = ()

    def __post_init__(self):
        for champ, connus in (("feuilles", FEUILLES), ("genres", GENRES)):
            object.__setattr__(self, champ, tuple(getattr(self, champ)))
            if inconnus := set(getattr(self, champ)) - set(connus):
                raise ValueError(f"{champ}: unknown {', '.join(sorted(inconnus))}")


@dataclass(frozen=True)
class ReglesContinuite:
    nom: str
    source: str
    fraicheur: Delai  # a box older than this is to be made again
    essai: Delai  # between two trials of starting again
    attente: str  # account for money paid that nothing justifies yet
    appuis: dict[str, Appui]
    gestes: tuple[GesteDeCrise, ...]
    services: tuple[ServiceAMaintenir, ...]

    def __post_init__(self):
        for champ in ("fraicheur", "essai"):
            object.__setattr__(self, champ, lire_delai(getattr(self, champ), champ))
        object.__setattr__(self, "appuis", {k: construire(Appui, v, f"appuis.{k}") for k, v in self.appuis.items()})
        for champ, classe in (("gestes", GesteDeCrise), ("services", ServiceAMaintenir)):
            lus = tuple(construire(classe, x, champ) for x in getattr(self, champ))
            if not lus or len({x.code for x in lus}) != len(lus):
                raise ValueError(f"{champ}: give at least one, each with its own code")
            if any(x.heures is not None and x.heures <= 0 for x in lus):
                raise ValueError(f"{champ}: a time limit is a positive number of hours")
            object.__setattr__(self, champ, lus)
        if inconnus := {g.appui for g in self.gestes if g.appui} - set(self.appuis):
            raise ValueError(f"gestes: nobody to call under {', '.join(sorted(inconnus))}")


def lire_regles_continuite(chemin: Path | str) -> ReglesContinuite:
    chemin = Path(chemin) if str(chemin).endswith(".toml") else REGLES / f"{chemin}.toml"
    return construire(ReglesContinuite, lire_fiche(chemin), chemin.name)
