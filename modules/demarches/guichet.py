"""One desk for an event, such as opening a business or a birth: what to do, with whom, in which order and by which day.

The answers to a few questions select the formalities. Each is counted back from the day of the event, or forward from it.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from modules.registres.champs import CHOIX, OUI_NON, Champ, erreurs, lire_champs
from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche


@dataclass(frozen=True)
class Condition:
    """`quand`: question to the answer that calls for it, or to a list of such answers. All must match."""

    motif: str
    source: str
    quand: Mapping[str, object]


@dataclass(frozen=True)
class Formalite:
    code: str
    nom: str
    aupres: str
    source: str
    quand: Mapping[str, object]  # empty: always
    avant: int = 0  # days before the event by which it must be done
    apres: Delai | None = None  # or the time left after it
    duree: int = 0  # days it takes to obtain, as an order of magnitude
    demande: tuple[str, ...] = ()  # codes of what must be done first
    valide: Delai | None = None  # after which it is to be renewed
    cout: float | None = None  # None when it varies or is not known

    def __post_init__(self):
        object.__setattr__(self, "demande", tuple(self.demande))
        for x in ("apres", "valide"):
            if isinstance(valeur := getattr(self, x), dict):
                object.__setattr__(self, x, lire_delai(valeur, x))
        if self.avant < 0 or self.duree < 0 or (self.avant and self.apres):
            raise ValueError("`avant` and `duree` are 0 or more, and a formality is due before or after the event, not both")


@dataclass(frozen=True)
class Guichet:
    nom: str
    source: str
    questions: tuple[Champ, ...]
    formalites: tuple[Formalite, ...]
    refus: tuple[Condition, ...] = ()  # what the law forbids whatever is done
    non_couvert: tuple[str, ...] = ()  # said to the person each time

    def __post_init__(self):
        object.__setattr__(self, "questions", lire_champs(self.questions, "questions"))
        for x, classe in (("formalites", Formalite), ("refus", Condition)):
            object.__setattr__(self, x, tuple(construire(classe, v, x) if isinstance(v, dict) else v for v in getattr(self, x)))
        object.__setattr__(self, "non_couvert", tuple(self.non_couvert))
        connues, codes = {q.code: q for q in self.questions}, [f.code for f in self.formalites]
        if len(set(codes)) != len(codes):
            raise ValueError("formalites: the same code is used twice")
        for x in (*self.formalites, *self.refus):
            for question, attendu in x.quand.items():
                if question not in connues:
                    raise ValueError(f"unknown question {question}")
                q, valeurs = connues[question], attendu if isinstance(attendu, list) else [attendu]
                permises = q.choix if q.type == CHOIX else (True, False) if q.type == OUI_NON else ()
                if any(v not in permises for v in valeurs):
                    raise ValueError(f"{question}: a condition gives answers of a choice or of a yes or no")
        for rang, f in enumerate(self.formalites):
            if manquantes := set(f.demande) - set(codes[:rang]):
                raise ValueError(f"{f.code} needs {', '.join(sorted(manquantes))}, to be listed before it")


def lire_guichet(chemin: Path) -> Guichet:
    return construire(Guichet, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Etape:
    formalite: Formalite
    commencer: date  # last day to start
    finir: date  # last day to be done


def _vaut(quand: Mapping[str, object], reponses: Mapping[str, object]) -> bool:
    return all(reponses.get(q) in (v if isinstance(v, list) else [v]) for q, v in quand.items())


def preparer(g: Guichet, reponses: Mapping[str, object], evenement: date) -> list[Etape]:
    """Every formality with its last day, the first to start on top."""
    if fautes := erreurs(g.questions, dict(reponses)):
        raise Irregularite(". ".join(fautes))
    if interdits := [r.motif for r in g.refus if _vaut(r.quand, reponses)]:
        raise Irregularite(". ".join(interdits))
    retenues = {f.code: f for f in g.formalites if _vaut(f.quand, reponses)}
    fins: dict[str, date] = {}
    for code, f in reversed(retenues.items()):  # what depends on it comes later in the list
        limite = f.apres.fin(evenement) if f.apres else evenement - timedelta(days=f.avant)
        suites = [fins[c] - timedelta(days=x.duree) for c, x in retenues.items() if code in x.demande]
        fins[code] = min([limite, *suites])
    etapes = [Etape(f, fins[c] - timedelta(days=f.duree), fins[c]) for c, f in retenues.items()]
    return sorted(etapes, key=lambda e: (e.commencer, e.finir))


def au_plus_tot(g: Guichet, reponses: Mapping[str, object], aujourdhui: date) -> date:
    """The first day the event can take place when starting today."""
    avant = [e.commencer for e in preparer(g, reponses, aujourdhui) if not e.formalite.apres]
    return aujourdhui + max(timedelta(), aujourdhui - min(avant, default=aujourdhui))
