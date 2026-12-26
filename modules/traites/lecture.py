"""Read a treaty as data: who is bound and since when, what each promised, and the series that tells whether it is kept.

One file per text in `traites/`; `traites/mesures.toml` names the series. Nothing here names a treaty or a country's duty.
"""

import csv
import tomllib
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path

from modules.dette_publique.scenarios import charger_pack
from modules.reglement import construire, lire_fiche
from packs.commun import Dossier
from packs.flux_publics import PAYS as OCDE
from socle.periode import Periode

RACINE = Path(__file__).parents[2] / "traites"
DOSSIER = Dossier(RACINE)
STATUTS = ("traité", "engagement politique")
FORCES = ("obligation", "objectif")
SENS = ("au_plus", "au_moins")


@dataclass(frozen=True)
class Partie:
    """One State's tie to the text. A State that left and came back has two; one that never joined has no `debut`."""

    etat: str
    signature: date | None = None
    ratification: date | None = None
    debut: date | None = None  # first day bound
    fin: date | None = None  # first day no longer bound

    def __post_init__(self):
        if self.debut:
            Periode(self.debut, self.fin)
        elif self.fin:
            raise ValueError("a State that was never bound cannot leave")


@dataclass(frozen=True)
class Engagement:
    """What was promised. A limit is a `seuil`, or a `reduction` in % from a base year; either may differ by State."""

    code: str
    nom: str
    article: str
    force: str
    pris_le: date | None = None  # when it was promised, if later than the text
    parties: tuple[str, ...] = ()  # empty: everyone bound by the text
    commun: str | None = None  # the area measured as a whole when the promise is joint
    mesure: str | None = None  # without one, the promise is described but not judged
    sens: str = "au_plus"
    seuil: float | dict[str, float] | None = None
    reduction: float | dict[str, float] | None = None
    base_annee: int | None = None
    base_mesure: str | None = None  # when the base is not counted like the target
    debut: int | None = None  # first year judged, for a promise that holds every year
    echeance: int | None = None  # the year the target is due
    depart: int | None = None  # where the straight line to the target starts; the base year unless given
    moyenne: tuple[int, int] | None = None  # judged on the average of these years
    nuance: str = ""  # what the verdict leaves out

    def __post_init__(self):
        for champ in ("parties", "moyenne"):
            if isinstance(getattr(self, champ), list):
                object.__setattr__(self, champ, tuple(getattr(self, champ)))
        if self.force not in FORCES or self.sens not in SENS:
            raise ValueError(f"`force` is one of {', '.join(FORCES)}; `sens` one of {', '.join(SENS)}")
        if self.mesure is None:
            return
        if (self.seuil is None) == (self.reduction is None):
            raise ValueError("give either `seuil` or `reduction`")
        if self.reduction is not None and self.base_annee is None:
            raise ValueError("a reduction needs its base year")
        if sum(x is not None for x in (self.debut, self.echeance, self.moyenne)) != 1:
            raise ValueError("give one of `debut`, `echeance` or `moyenne`")
        if self.echeance and self.depart is None and self.base_annee is None:
            raise ValueError("a target needs a year to start from, `depart`")


@dataclass(frozen=True)
class Traite:
    code: str
    nom: str
    source: str
    statut: str
    parties: tuple[Partie, ...]
    engagements: tuple[Engagement, ...]
    note: str = ""

    def liens(self, etat: str) -> list[Partie]:
        return [p for p in self.parties if p.etat == etat]

    def lie(self, etat: str, jour: date) -> bool:
        return any(p.debut and Periode(p.debut, p.fin).contient(jour) for p in self.liens(etat))


@dataclass(frozen=True)
class Mesure:
    """A yearly series by State, and what separates it from the one the text means."""

    nom: str
    unite: str
    source: str
    origine: str  # comptes, extrait or saisie
    champ: str  # a figure of the accounts, an extract, or a file of `saisies/`
    decimales: int = 1  # compared at this precision, the one published
    cles: tuple[str, ...] = ()  # codes of the extract, a later one taking over where it exists
    echelle: float = 1.0
    jusqu_a: int | None = None  # last year observed, when the source goes on with forecasts
    limite: str = ""
    estime_depuis: int | None = None  # from this year on, the publisher calls its figures estimates

    def __post_init__(self):
        object.__setattr__(self, "cles", tuple(self.cles))
        if self.origine not in LECTEURS:
            raise ValueError(f"`origine` is one of {', '.join(LECTEURS)}")


def _comptes(m: Mesure, etat: str) -> dict[int, float]:
    if etat not in OCDE:
        return {}
    pack = charger_pack(etat)
    if "maastricht" not in pack.PERIMETRES:
        return {}
    lire = {"deficit": lambda x: -100 * x.solde / x.pib, "dette": lambda x: 100 * x.dette / x.pib}[m.champ]
    return {a: lire(x) for a, x in pack.charger("maastricht").apu.items()}


def _extrait(m: Mesure, etat: str) -> dict[int, float]:
    zone = {**OCDE, "ue": "EU27_2020"}.get(etat)
    serie = {}
    for cle in m.cles or ("",):
        voulu = f"REF_AREA={zone}" + (f";MEASURE={cle}" if cle else "")
        serie |= {x["annee"]: x["valeur"] * m.echelle for x in _lignes(m.champ) if x["cle"] == voulu and x["valeur"] is not None}
    return serie


@cache
def _lignes(nom: str) -> list[dict]:
    return DOSSIER.lire(nom)


def _saisie(m: Mesure, etat: str) -> dict[int, float]:
    with (RACINE / "saisies" / f"{m.champ}.csv").open(encoding="utf-8", newline="") as f:
        return {int(x["annee"]): float(x["valeur"]) for x in csv.DictReader(f) if x["etat"] == etat}


LECTEURS = {"comptes": _comptes, "extrait": _extrait, "saisie": _saisie}


@cache
def mesures() -> dict[str, Mesure]:
    contenu = tomllib.loads((RACINE / "mesures.toml").read_text(encoding="utf-8"))
    return {c: construire(Mesure, x, f"mesures.toml, {c}") for c, x in contenu.items()}


@cache
def serie(code: str, etat: str) -> dict[int, float]:
    m = mesures()[code]
    lue = LECTEURS[m.origine](m, etat)
    return {a: v for a, v in sorted(lue.items()) if m.jusqu_a is None or a <= m.jusqu_a}


def lire_traite(chemin: Path) -> Traite:
    fiche = lire_fiche(chemin)
    if fiche.get("statut") not in STATUTS:
        raise ValueError(f"{chemin.name}: `statut` is one of {', '.join(STATUTS)}")
    fiche["parties"] = tuple(construire(Partie, x, f"{chemin.name}, parties") for x in fiche.get("parties", []))
    fiche["engagements"] = tuple(construire(Engagement, x, f"{chemin.name}, engagements") for x in fiche.get("engagements", []))
    t = construire(Traite, {"code": chemin.stem, **fiche}, chemin.name)
    connus = {p.etat for p in t.parties}
    for e in t.engagements:
        if inconnus := set(e.parties) - connus:
            raise ValueError(f"{chemin.name}, {e.code}: {', '.join(sorted(inconnus))} not among the parties")
        for m in (e.mesure, e.base_mesure):
            if m is not None and m not in mesures():
                raise ValueError(f"{chemin.name}, {e.code}: unknown measure {m}")
        for table in (e.seuil, e.reduction):
            if isinstance(table, dict) and set(table) != set(e.parties or connus):
                raise ValueError(f"{chemin.name}, {e.code}: a target by State must cover each of its parties")
    return t


@cache
def traites() -> dict[str, Traite]:
    return {p.stem: lire_traite(p) for p in sorted(RACINE.glob("*.toml")) if p.stem != "mesures"}
