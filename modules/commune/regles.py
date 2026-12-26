"""What one kind of municipality may do, and who does it: a file of `regles/communes/`, tied by name to the others."""

from dataclasses import dataclass
from fractions import Fraction
from functools import cached_property
from pathlib import Path

from modules.agents.courrier import Courrier
from modules.agents.paie import ReglesPaie, lire_regles_paie
from modules.agents.patrimoine import Patrimoine, ReglesPatrimoine, lire_regles_patrimoine
from modules.agents.personnel import Personnel
from modules.commune.etat_civil import EtatCivil, ReglesEtatCivil, lire_regles_etat_civil
from modules.commune.services import ReglesServices, Services, lire_regles_services
from modules.comptabilite.livre import GESTES as GESTES_COMPTES
from modules.comptabilite.regles import ReglesComptables, lire_regles
from modules.deliberation.actes import ReglesActes, lire_regles_actes
from modules.deliberation.assemblees import Assemblee, lire_assemblee
from modules.deliberation.votes import Election, Majorite, Regle, lire_regle
from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche, lire_part

REGLES = Path(__file__).parent.parent.parent / "regles"
# `Personnel` and `Comptes` both say `payer`: whoever pays the bills must not set the wages.
PAIE = "etablir_paie"
DEUX_MOIS, DEUX_ANS = Delai(mois=2), Delai(mois=24)
GESTES = {
    "conseil": "convoquer le conseil et inscrire ce qu'il décide",
    "publier": "publier et transmettre les actes",
    "habiliter": "confier une fonction à un agent",
    "decider": "prendre un arrêté ou une décision",
    **{k: v for k, v in Personnel.GESTES.items() if k not in ("payer", "demander")},
    PAIE: Personnel.GESTES["payer"],
    **Courrier.GESTES,
    **Patrimoine.GESTES,
    **GESTES_COMPTES,
    **EtatCivil.GESTES,
    **Services.GESTES,
}


@dataclass(frozen=True)
class Fonction:
    nom: str
    gestes: tuple[str, ...]
    elue: bool = False  # held by election, rather than given by the head of the executive

    def __post_init__(self):
        object.__setattr__(self, "gestes", tuple(self.gestes))
        if inconnus := set(self.gestes) - set(GESTES):
            raise ValueError(f"unknown acts: {', '.join(sorted(inconnus))}")


@dataclass(frozen=True)
class PouvoirDelegue:
    """Something the assembly may let the head of the executive decide alone."""

    nom: str
    plafonne: bool = False  # the assembly must set an amount


@dataclass(frozen=True)
class ReglesCommune:
    nom: str
    source: str
    organe: str  # name of the assembly
    sieges: int
    adjoints: Fraction  # at most this share of the seats, rounded down
    assemblee: str  # from here to `patrimoine`, names of files
    votes: dict[str, str]  # `ordinaire` and `election`
    actes: str
    comptabilite: str
    etat_civil: str
    services: str
    paie: dict[str, str]
    patrimoine: str
    affectation: dict[str, str]  # accounts for `reserve`, `excedent` and `deficit`
    subventions: str  # expense account
    types: dict[str, str]  # which type of act for a `deliberation`, an `arrete`, a `decision`
    maire: str  # which of `fonctions` leads the executive, and which one helps
    adjoint: str
    fonctions: dict[str, Fonction]
    delegations: dict[str, PouvoirDelegue]
    reunion: Delai | None = None  # at most between two sittings
    retrait_comptes: bool = True  # the executive takes no part in the vote on its own accounts
    reponse: Delai = DEUX_MOIS  # to answer a letter
    conservation_courrier: Delai = DEUX_ANS

    def __post_init__(self):
        for champ, classe in (("fonctions", Fonction), ("delegations", PouvoirDelegue)):
            lus = {k: construire(classe, v, f"{champ}.{k}") for k, v in getattr(self, champ).items()}
            object.__setattr__(self, champ, lus)
        for champ in ("reunion", "reponse", "conservation_courrier"):
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, lire_delai(valeur, champ))
        object.__setattr__(self, "adjoints", lire_part(self.adjoints))
        for champ, attendus in (
            ("votes", {"ordinaire", "election"}),
            ("affectation", {"reserve", "excedent", "deficit"}),
            ("types", {"deliberation", "arrete", "decision"}),
        ):
            if set(getattr(self, champ)) != attendus:
                raise ValueError(f"{champ}: give {', '.join(sorted(attendus))}")
        if any(k not in self.fonctions or not self.fonctions[k].elue for k in (self.maire, self.adjoint)):
            raise ValueError("`maire` and `adjoint` name elected offices")
        if [type(self.regles_votes[k]) for k in ("ordinaire", "election")] != [Majorite, Election]:
            raise ValueError("votes: `ordinaire` is a majority, `election` an election")
        if absents := set(self.types.values()) - set(self.regles_actes.types):
            raise ValueError(f"types: not in the rules on acts, {', '.join(sorted(absents))}")
        for compte in (*self.affectation.values(), self.subventions):
            self.regles_comptables.nom_compte(compte)

    @property
    def adjoints_max(self) -> int:
        return int(self.sieges * self.adjoints)

    def delegation(self, code: str) -> PouvoirDelegue:
        if code not in self.delegations:
            raise Irregularite(f"Délégation que les règles ne prévoient pas : {code}. Prévues : {', '.join(self.delegations)}")
        return self.delegations[code]

    # --- The files it names

    @cached_property
    def regles_assemblee(self) -> Assemblee:
        return lire_assemblee(REGLES / "assemblees" / f"{self.assemblee}.toml")

    @cached_property
    def regles_votes(self) -> dict[str, Regle]:
        return {k: lire_regle(REGLES / "votes" / f"{v}.toml") for k, v in self.votes.items()}

    @cached_property
    def regles_actes(self) -> ReglesActes:
        return lire_regles_actes(REGLES / "actes" / f"{self.actes}.toml")

    @cached_property
    def regles_comptables(self) -> ReglesComptables:
        return lire_regles(self.comptabilite)

    @cached_property
    def regles_etat_civil(self) -> ReglesEtatCivil:
        return lire_regles_etat_civil(self.etat_civil)

    @cached_property
    def regles_services(self) -> ReglesServices:
        return lire_regles_services(self.services)

    @cached_property
    def regles_paie(self) -> dict[str, ReglesPaie]:
        return {k: lire_regles_paie(v) for k, v in self.paie.items()}

    @cached_property
    def regles_patrimoine(self) -> ReglesPatrimoine:
        return lire_regles_patrimoine(self.patrimoine)


def lire_regles_commune(chemin: Path | str) -> ReglesCommune:
    chemin = Path(chemin) if str(chemin).endswith(".toml") else REGLES / "communes" / f"{chemin}.toml"
    return construire(ReglesCommune, lire_fiche(chemin), chemin.name)
