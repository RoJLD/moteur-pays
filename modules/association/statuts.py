"""The statutes of an association as data: fees, who votes, who runs it, and which rule files it borrows for the rest."""

from dataclasses import dataclass, field
from datetime import date
from functools import cached_property
from pathlib import Path

from modules.comptabilite.livre import GESTES as GESTES_COMPTABLES
from modules.comptabilite.regles import ReglesComptables, lire_regles
from modules.deliberation.assemblees import Assemblee, lire_assemblee
from modules.deliberation.votes import Election, Majorite, Regle, lire_regle
from modules.registres.registres import Registres
from modules.registres.regles import ReglesRegistres, lire_regles_registres
from modules.reglement import Delai, construire, lire_delai, lire_fiche

REGLES = Path(__file__).parent.parent.parent / "regles"
GESTES = GESTES_COMPTABLES | {
    "convoquer": "convoquer une assemblée et en appliquer les décisions",
    "inscrire": "tenir la liste des membres",
    "encaisser": "appeler et encaisser les cotisations et les dons",
    "declarer": "faire les déclarations officielles",
}
TRENTE_JOURS, AUCUN_DELAI = Delai(jours=30), Delai()


@dataclass(frozen=True)
class Tarif:
    nom: str
    montant: int | str  # exact: 40 or "12.50"
    age_min: int | None = None
    age_max: int | None = None
    organisation: bool = False  # for an organisation, not a person
    libre: bool = False  # the member may give more

    @property
    def selon_age(self) -> bool:
        return self.age_min is not None or self.age_max is not None


@dataclass(frozen=True)
class Fonction:
    nom: str
    nombre: int = 1  # at most
    minimum: int = 0
    gestes: tuple[str, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "gestes", tuple(self.gestes))
        if inconnus := set(self.gestes) - set(GESTES):
            raise ValueError(f"unknown acts {', '.join(sorted(inconnus))}, choose among {', '.join(GESTES)}")
        if not 0 <= self.minimum <= self.nombre or not self.nombre:
            raise ValueError("`minimum` goes from 0 to `nombre`")


@dataclass(frozen=True)
class Periode:
    """What a fee covers."""

    mois: int = 12
    debut: tuple[int, int] | None = None  # month and day it starts for all; None, the day each member joins

    def __post_init__(self):
        if type(self.mois) is not int or self.mois < 1:
            raise ValueError("a period lasts a whole number of months")
        if self.debut is not None:
            object.__setattr__(self, "debut", tuple(self.debut))
            date(2001, *self.debut)
            if 12 % self.mois:
                raise ValueError("periods that start on a fixed day must fit in a year")

    def fin(self, debut: date) -> date:
        """The first day after it."""
        return Delai(mois=self.mois).fin(debut)

    def contenant(self, jour: date) -> date:
        """The first day of the period of someone who joins that day."""
        if self.debut is None:
            return jour
        debut = date(jour.year - 1, *self.debut)
        while (suivant := self.fin(debut)) <= jour:
            debut = suivant
        return debut


@dataclass(frozen=True)
class DroitDeVote:
    a_jour: bool = False
    anciennete: Delai | None = None
    age_min: int | None = None

    def __post_init__(self):
        if isinstance(self.anciennete, dict):
            object.__setattr__(self, "anciennete", lire_delai(self.anciennete, "anciennete"))


@dataclass(frozen=True)
class Recus:
    """Receipts that give donors a tax relief."""

    habilitee: bool = False  # whether the association may issue any
    cotisations: bool = False  # whether fees count, when members get nothing in return


@dataclass(frozen=True)
class Statuts:
    nom: str
    source: str
    registres: str  # these four name files of `regles/`, or of `modules/comptabilite/regles/`
    comptabilite: str
    assemblee: str
    votes: dict[str, str]  # `ordinaire`, `election`, and any other the agenda may name
    comptes: dict[str, str]  # accounts for `cotisations`, `dons`, and a result carried over: `excedent`, `deficit`
    tarifs: dict[str, Tarif]
    fonctions: dict[str, Fonction]
    periode: Periode = Periode()
    echeance: Delai = TRENTE_JOURS
    tolerance: Delai = AUCUN_DELAI
    relances: tuple[int, ...] = ()
    appel_comptabilise: bool = False
    vote: DroitDeVote = DroitDeVote()
    mandat: Delai | None = None
    cumul: bool = True
    assemblee_annuelle: Delai | None = None
    declaration_dirigeants: Delai | None = None
    recus: Recus = Recus()
    fiches: dict[str, str] = field(default_factory=dict)  # names used in the registers, when they differ from the usual ones

    def __post_init__(self):
        for champ, classe in (("tarifs", Tarif), ("fonctions", Fonction)):
            lus = {
                k: v if isinstance(v, classe) else construire(classe, v, f"{champ}.{k}") for k, v in getattr(self, champ).items()
            }
            object.__setattr__(self, champ, lus)
        for champ, classe in (("periode", Periode), ("vote", DroitDeVote), ("recus", Recus)):
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, construire(classe, valeur, champ))
        for champ in ("echeance", "tolerance", "mandat", "assemblee_annuelle", "declaration_dirigeants"):
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, lire_delai(valeur, champ))
        object.__setattr__(self, "relances", tuple(sorted(self.relances)))
        usuelles = {"personnes": "personnes", "organisations": "organisations", "lien": "adhere", "naissance": "naissance"}
        if inconnus := set(self.fiches) - set(usuelles):
            raise ValueError(f"fiches: unknown {', '.join(sorted(inconnus))}")
        object.__setattr__(self, "fiches", usuelles | self.fiches)
        self._verifier()

    def _verifier(self) -> None:
        if not self.tarifs or not self.fonctions:
            raise ValueError("an association needs at least one fee, even of 0, and one office")
        if manquants := {"ordinaire", "election"} - set(self.votes):
            raise ValueError(f"votes: missing {', '.join(sorted(manquants))}")
        if set(self.comptes) != {"cotisations", "dons", "excedent", "deficit"}:
            raise ValueError("comptes: give `cotisations`, `dons`, `excedent` and `deficit`")
        for nom, r in self.regles_votes.items():
            if (nom == "election") != isinstance(r, Election) or not isinstance(r, Election | Majorite):
                raise ValueError(f"votes.{nom}: this rule does not fit")
        for compte in self.comptes.values():
            self.regles_comptables.nom_compte(compte)
        for code in self.tarifs:
            self.montant(code)
        r, f = self.regles_registres, self.fiches
        if inconnus := {f["personnes"], f["organisations"]} - set(r.registres) | {f["lien"]} - set(r.liens):
            raise ValueError(f"fiches: not in the registers, {', '.join(sorted(inconnus))}")
        ages = self.vote.age_min is not None or any(t.selon_age for t in self.tarifs.values())
        if ages and f["naissance"] not in {c.code for c in r.registres[f["personnes"]].champs}:
            raise ValueError("an age is asked for, and the register does not hold the date of birth")

    def montant(self, tarif: str) -> int:
        if (m := self.regles_comptables.lire_montant(self.tarifs[tarif].montant)) < 0:
            raise ValueError(f"tarifs.{tarif}: a fee is not negative")
        return m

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


def lire_statuts(chemin: Path | str) -> Statuts:
    """Statutes from a file, or from the name of one of `regles/associations`."""
    chemin = Path(chemin) if str(chemin).endswith(".toml") else REGLES / "associations" / f"{chemin}.toml"
    return construire(Statuts, lire_fiche(chemin), chemin.name)
