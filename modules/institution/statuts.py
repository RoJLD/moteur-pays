"""The statutes of an institution with members, as data: who votes, who runs it, and which rule files it borrows for the rest."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import ClassVar

from modules.comptabilite.livre import GESTES as GESTES_COMPTABLES
from modules.comptabilite.regles import ReglesComptables, lire_regles
from modules.deliberation.assemblees import Assemblee, lire_assemblee
from modules.deliberation.votes import Election, Majorite, Regle, lire_regle
from modules.registres.registres import Registres
from modules.registres.regles import ReglesRegistres, lire_regles_registres
from modules.reglement import Delai, construire, lire_delai

REGLES = Path(__file__).parent.parent.parent / "regles"


def ajouts(classe: type, nom: str) -> list:
    """What each class of the line adds under this name, the most general first."""
    return [c.__dict__[nom] for c in reversed(classe.__mro__) if nom in c.__dict__]


@dataclass(frozen=True)
class Fonction:
    nom: str
    nombre: int = 1  # at most
    minimum: int = 0
    gestes: tuple[str, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "gestes", tuple(self.gestes))
        if not 0 <= self.minimum <= self.nombre or not self.nombre:
            raise ValueError("`minimum` goes from 0 to `nombre`")


@dataclass(frozen=True)
class DroitDeVote:
    a_jour: bool = False
    anciennete: Delai | None = None
    age_min: int | None = None

    def __post_init__(self):
        if isinstance(self.anciennete, dict):
            object.__setattr__(self, "anciennete", lire_delai(self.anciennete, "anciennete"))


@dataclass(frozen=True, kw_only=True)
class StatutsInstitution:
    """What each kind of institution shares. A piece or a kind adds its fields, and what it needs in `GESTES_EN_PLUS`,
    `COMPTES_EN_PLUS` and `DELAIS_EN_PLUS`: a class made of several pieces has the sum of them."""

    GESTES: ClassVar[Mapping[str, str]] = GESTES_COMPTABLES | {
        "convoquer": "convoquer une assemblée et en appliquer les décisions",
        "inscrire": "tenir la liste des membres",
        "encaisser": "encaisser ce que versent les membres",
        "declarer": "faire les déclarations officielles",
    }
    COMPTES: ClassVar[tuple[str, ...]] = ("deficit",)  # the accounts that `comptes` must name
    DELAIS: ClassVar[tuple[str, ...]] = ("mandat", "assemblee_annuelle", "declaration_dirigeants")

    def __init_subclass__(cls, **options):
        super().__init_subclass__(**options)
        socle = StatutsInstitution
        cls.GESTES = dict(socle.GESTES)
        for gestes in ajouts(cls, "GESTES_EN_PLUS"):
            cls.GESTES |= gestes
        cls.COMPTES = tuple(dict.fromkeys(c for x in [*ajouts(cls, "COMPTES_EN_PLUS"), socle.COMPTES] for c in x))
        cls.DELAIS = tuple(dict.fromkeys(d for x in [socle.DELAIS, *ajouts(cls, "DELAIS_EN_PLUS")] for d in x))

    nom: str
    source: str
    registres: str  # these four name files of `regles/`, or of `modules/comptabilite/regles/`
    comptabilite: str
    assemblee: str
    votes: dict[str, str]  # `ordinaire`, `election`, and any other the agenda may name
    comptes: dict[str, str]
    fonctions: dict[str, Fonction]
    vote: DroitDeVote = DroitDeVote()
    mandat: Delai | None = None
    cumul: bool = True
    assemblee_annuelle: Delai | None = None
    declaration_dirigeants: Delai | None = None
    fiches: dict[str, str] = field(default_factory=dict)  # names used in the registers, when they differ from the usual ones

    def __post_init__(self):
        self._objets("fonctions", Fonction)
        self._objet("vote", DroitDeVote)
        for champ in self.DELAIS:
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, lire_delai(valeur, champ))
        usuelles = {"personnes": "personnes", "organisations": "organisations", "lien": "adhere", "naissance": "naissance"}
        if inconnus := set(self.fiches) - set(usuelles):
            raise ValueError(f"fiches: unknown {', '.join(sorted(inconnus))}")
        object.__setattr__(self, "fiches", usuelles | self.fiches)
        self._verifier()

    def _objets(self, champ: str, classe: type) -> None:
        lus = {k: v if isinstance(v, classe) else construire(classe, v, f"{champ}.{k}") for k, v in getattr(self, champ).items()}
        object.__setattr__(self, champ, lus)

    def _objet(self, champ: str, classe: type) -> None:
        if isinstance(valeur := getattr(self, champ), dict):
            object.__setattr__(self, champ, construire(classe, valeur, champ))

    def _verifier(self) -> None:
        if not self.fonctions:
            raise ValueError("an institution needs at least one office")
        for code, f in self.fonctions.items():
            if inconnus := set(f.gestes) - set(self.GESTES):
                raise ValueError(
                    f"fonctions.{code}: unknown acts {', '.join(sorted(inconnus))}, choose among {', '.join(self.GESTES)}"
                )
        if manquants := {"ordinaire", "election"} - set(self.votes):
            raise ValueError(f"votes: missing {', '.join(sorted(manquants))}")
        if set(self.comptes) != set(self.COMPTES):
            raise ValueError(f"comptes: give {', '.join(self.COMPTES)}")
        for nom, r in self.regles_votes.items():
            if (nom == "election") != isinstance(r, Election) or not isinstance(r, Election | Majorite):
                raise ValueError(f"votes.{nom}: this rule does not fit")
        for compte in self.comptes.values():
            self.regles_comptables.nom_compte(compte)
        r, f = self.regles_registres, self.fiches
        if inconnus := {f["personnes"], f["organisations"]} - set(r.registres) | {f["lien"]} - set(r.liens):
            raise ValueError(f"fiches: not in the registers, {', '.join(sorted(inconnus))}")
        if self._selon_age() and f["naissance"] not in {c.code for c in r.registres[f["personnes"]].champs}:
            raise ValueError("an age is asked for, and the register does not hold the date of birth")

    def _selon_age(self) -> bool:
        return self.vote.age_min is not None

    # --- The rule files it names

    @cached_property
    def regles_registres(self) -> ReglesRegistres:
        return lire_regles_registres(REGLES / "registres" / f"{self.registres}.toml")

    @cached_property
    def regles_comptables(self) -> ReglesComptables:
        return lire_regles(self.comptabilite)

    @cached_property
    def regles_assemblee(self) -> Assemblee:
        return lire_assemblee(REGLES / "assemblees" / f"{self.assemblee}.toml")

    @cached_property
    def regles_votes(self) -> dict[str, Regle]:
        return {k: lire_regle(REGLES / "votes" / f"{v}.toml") for k, v in self.votes.items()}

    def nouveaux_registres(self) -> Registres:
        return Registres(self.regles_registres)
