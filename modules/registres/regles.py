"""What an institution keeps registers of: the records, the links between them, and how long a closed record is kept."""

from dataclasses import dataclass
from pathlib import Path

from modules.registres.champs import DATE, LISTE, TEXTE, Champ, lire_champs
from modules.reglement import Delai, construire, lire_delai, lire_fiche


def _champs_simples(champs, ou: str) -> tuple[Champ, ...]:
    champs = lire_champs(champs, ou)
    if any(c.type == LISTE for c in champs):
        raise ValueError(f"{ou}: a list belongs in a form; in a register, use one record per line and link them")
    return champs


@dataclass(frozen=True)
class TypeFiche:
    nom: str
    champs: tuple[Champ, ...]
    personnel: bool = False  # about people: every field then says why it is kept, and the register says for how long
    conservation: Delai | None = None  # from the day the record is closed to the day it is to be erased
    uniques: tuple[str, ...] = ()  # fields that no two records may share, such as an official number
    ressemblance: tuple[str, ...] = ()  # fields that, all alike, suggest the same thing was entered twice

    def __post_init__(self):
        object.__setattr__(self, "champs", _champs_simples(self.champs, self.nom))
        if isinstance(self.conservation, dict):
            object.__setattr__(self, "conservation", lire_delai(self.conservation, "conservation"))
        codes = {c.code: c for c in self.champs}
        for x in ("uniques", "ressemblance"):
            object.__setattr__(self, x, tuple(getattr(self, x)))
            if inconnus := set(getattr(self, x)) - set(codes):
                raise ValueError(f"{x}: unknown field {', '.join(sorted(inconnus))}")
        if any(codes[c].type not in (TEXTE, DATE) for c in self.ressemblance):
            raise ValueError("ressemblance: only text and dates are compared")
        if self.personnel:
            if sans := [c.code for c in self.champs if not c.raison.strip()]:
                raise ValueError(f"about people, each field says why it is kept in `raison`: {', '.join(sans)}")
            if self.conservation is None:
                raise ValueError("about people, `conservation` says how long a closed record is kept")


@dataclass(frozen=True)
class TypeLien:
    nom: str  # reads "de <nom> vers"
    de: tuple[str, ...]
    vers: tuple[str, ...]
    champs: tuple[Champ, ...] = ()
    un_seul: bool = False  # one at a time from the same record

    def __post_init__(self):
        object.__setattr__(self, "champs", _champs_simples(self.champs, self.nom))
        for x in ("de", "vers"):
            object.__setattr__(self, x, tuple(getattr(self, x)))


@dataclass(frozen=True)
class ReglesRegistres:
    nom: str
    source: str
    registres: dict[str, TypeFiche]
    liens: dict[str, TypeLien]

    def __post_init__(self):
        for x, classe in (("registres", TypeFiche), ("liens", TypeLien)):
            lus = {k: v if isinstance(v, classe) else construire(classe, v, f"{x}.{k}") for k, v in getattr(self, x).items()}
            object.__setattr__(self, x, lus)
        if "lien" in self.registres:
            raise ValueError("`lien` is the code of the links, a register cannot use it")
        for code, lien in self.liens.items():
            if inconnus := {*lien.de, *lien.vers} - set(self.registres):
                raise ValueError(f"liens.{code}: unknown register {', '.join(sorted(inconnus))}")


def lire_regles_registres(chemin: Path) -> ReglesRegistres:
    return construire(ReglesRegistres, {"liens": {}} | lire_fiche(chemin), chemin.name)
