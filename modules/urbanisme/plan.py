"""Does a project respect the plan? Zones and their limits, restrictions laid over them, and a verdict for each rule.

A plan is a file: zones, each with contours, forbidden uses and limits on measures, and `servitudes` laid over them, such as a
flood area or the surroundings of a monument. Every limit may have dates, so that a plan changes without a new file.

Some measures are worked out from the drawings: `emprise` (share of the land built over), `recul_limites` and `recul_voie`
(metres to the neighbours, and to land that belongs to no plot, usually the street). `hauteur` is the project's own. Any other
name works if the project gives it; if not, the rule is reported as one to check, never as respected.
"""

import tomllib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from modules.reglement import Irregularite, construire
from modules.urbanisme.cadastre import TOLERANCE, Cadastre
from modules.urbanisme.geometrie import Forme, aire, aire_commune, bords, cotes, distance, lire_forme, separees
from socle.periode import Periode

RESPECTE, ENFREINT, A_VERIFIER = "respecté", "enfreint", "à vérifier"


@dataclass(frozen=True)
class Limite:
    mesure: str
    nom: str
    source: str
    max: float | None = None
    min: float | None = None
    par: str | None = None  # the limit applies for each unit of this measure, such as parking places for each home
    usages: tuple[str, ...] = ()  # for these uses only; all of them when empty
    unite: str = ""
    debut: date | None = None
    fin: date | None = None

    def __post_init__(self):
        if self.max is None and self.min is None:
            raise ValueError(f"{self.nom}: a limit needs `max` or `min`")
        if self.par and self.max is not None:
            raise ValueError(f"{self.nom}: `par` goes with `min` alone")
        object.__setattr__(self, "usages", tuple(self.usages))
        Periode(self.debut, self.fin)


@dataclass(frozen=True)
class Secteur:
    """A zone, or a restriction laid over zones."""

    code: str
    nom: str
    contours: tuple[Forme, ...]
    source: str = ""
    urbaine: bool = False
    interdits: tuple[str, ...] = ()
    regles: tuple[Limite, ...] = ()
    protege: bool = False  # works need more permissions and more time here
    accord: str = ""  # who must agree before the decision
    silence_refus: bool = False  # no answer means refusal here
    debut: date | None = None
    fin: date | None = None

    def au(self, jour: date) -> bool:
        return Periode(self.debut, self.fin).contient(jour)

    def touche(self, formes: list[Forme]) -> float:
        """Square metres of these shapes that lie in the area. Contours of one area must not overlap."""
        return sum(aire_commune(c, f) for c in self.contours for f in formes if not separees(c, f))


@dataclass(frozen=True)
class Plan:
    nom: str
    source: str
    usages: dict[str, str]
    zones: tuple[Secteur, ...]
    servitudes: tuple[Secteur, ...] = ()


def _secteurs(fiche: dict, usages: dict, ou: str) -> tuple[Secteur, ...]:
    lus = []
    for code, x in fiche.items():
        x, ici = dict(x), f"{ou}: {code}"
        x["contours"] = tuple(lire_forme(c, ici) for c in x.get("contours", ()))
        x["interdits"] = tuple(x.get("interdits", ()))
        x["regles"] = tuple(construire(Limite, r, ici) for r in x.get("regles", ()))
        s = construire(Secteur, x | {"code": code}, ici)
        if not s.contours:
            raise ValueError(f"{ici}: needs `contours`")
        if inconnus := {*s.interdits, *(u for r in s.regles for u in r.usages)} - set(usages):
            raise ValueError(f"{ici}: unknown use: {', '.join(sorted(inconnus))}")
        lus.append(s)
    return tuple(lus)


def lire_plan(chemin: Path) -> Plan:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if inconnus := set(fiche) - {"nom", "source", "usages", "zones", "servitudes"}:
        raise ValueError(f"{chemin.name}: unknown fields: {', '.join(sorted(inconnus))}")
    usages = fiche["usages"]
    zones = _secteurs(fiche["zones"], usages, chemin.name)
    return Plan(fiche["nom"], fiche["source"], usages, zones, _secteurs(fiche.get("servitudes", {}), usages, chemin.name))


@dataclass(frozen=True)
class Projet:
    nom: str
    parcelles: tuple[str, ...]
    usage: str
    contours: tuple[Forme, ...] = ()  # what is built, drawn on the ground; empty when nothing is
    deja_bati: float = 0.0  # square metres already built over on this land, and kept
    mesures: dict[str, float] = field(default_factory=dict)  # `hauteur`, `places`, `logements`...
    travaux: dict[str, float] = field(default_factory=dict)  # what the rules on permits ask, see `autorisation.py`

    @property
    def emprise(self) -> float:
        return sum(map(aire, self.contours))


def lire_projet(fiche: dict, ou: str) -> Projet:
    fiche = dict(fiche)
    fiche["contours"] = tuple(lire_forme(c, ou) for c in fiche.get("contours", ()))
    fiche["parcelles"] = tuple(fiche.get("parcelles", ()))
    return construire(Projet, fiche, ou)


@dataclass(frozen=True)
class Constat:
    regle: str
    verdict: str
    detail: str
    source: str


@dataclass(frozen=True)
class Avis:
    """What the plan says of a project. `secteurs` are the zones and restrictions that apply to it."""

    jour: date
    terrain: float
    mesures: dict[str, float]
    zones: tuple[Secteur, ...]
    servitudes: tuple[Secteur, ...]
    constats: tuple[Constat, ...]

    @property
    def conforme(self) -> bool | None:
        """None when no rule is broken but some still have to be checked."""
        verdicts = {c.verdict for c in self.constats}
        return False if ENFREINT in verdicts else None if A_VERIFIER in verdicts else True

    @property
    def urbaine(self) -> bool:
        return bool(self.zones) and all(z.urbaine for z in self.zones)

    @property
    def protege(self) -> bool:
        return any(s.protege for s in self.servitudes)

    @property
    def accords(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(s.accord for s in self.servitudes if s.accord))

    @property
    def silence_refus(self) -> bool:
        return any(s.silence_refus for s in self.servitudes)


def nombre(x: float) -> str:
    return f"{x:,.2f}".replace(",", " ").replace(".", ",").rstrip("0").rstrip(",")


def _juger(limite: Limite, mesures: dict[str, float], ou: str) -> Constat:
    def constat(verdict: str, detail: str) -> Constat:
        return Constat(f"{limite.nom} ({ou})", verdict, detail, limite.source)

    manquantes = [m for m in (limite.mesure, limite.par) if m and m not in mesures]
    if manquantes:
        return constat(A_VERIFIER, f"le projet ne dit pas : {', '.join(manquantes)}")
    valeur, unite = mesures[limite.mesure], limite.unite and f" {limite.unite}"
    facteur = 100 if limite.unite == "%" else 1
    minimum = None if limite.min is None else limite.min * (mesures[limite.par] if limite.par else 1)
    bornes = []
    if minimum is not None:
        bornes.append(f"au moins {nombre(minimum * facteur)}{unite}")
    if limite.max is not None:
        bornes.append(f"au plus {nombre(limite.max * facteur)}{unite}")
    # Distances come from drawings: a millimetre is not a breach.
    passe = (minimum is None or valeur >= minimum - 1e-3) and (limite.max is None or valeur <= limite.max + 1e-3)
    return constat(RESPECTE if passe else ENFREINT, f"{nombre(valeur * facteur)}{unite}, pour {' et '.join(bornes)}")


def examiner(plan: Plan, cadastre: Cadastre, projet: Projet, jour: date) -> Avis:
    """Hold a project against every rule in force that day.

    Where a building stands on two zones it must respect both, its footprint being compared with the whole land. Actual plans
    may share the land out between zones instead: whoever reads the verdict checks.
    """
    if projet.usage not in plan.usages:
        raise Irregularite(f"Usage inconnu : {projet.usage}. Prévus : {', '.join(plan.usages)}")
    if not projet.parcelles or len(set(projet.parcelles)) != len(projet.parcelles):
        raise Irregularite("Un projet porte sur une ou plusieurs parcelles différentes")
    terrain = [cadastre.active(c, jour).contour for c in projet.parcelles]
    surface, bati = sum(map(aire, terrain)), list(projet.contours)
    dehors = projet.emprise - sum(aire_commune(b, t) for b in bati for t in terrain)
    if dehors > TOLERANCE:
        raise Irregularite(f"Le projet sort de son terrain, de {nombre(dehors)} m²")
    if any(aire_commune(a, b) > TOLERANCE for i, a in enumerate(bati) for b in bati[i + 1 :]):
        raise Irregularite("Deux parties du projet se chevauchent")
    if projet.emprise + projet.deja_bati > surface + TOLERANCE:
        raise Irregularite("Le bâti dépasse la surface du terrain")

    mesures = {"emprise": (projet.emprise + projet.deja_bati) / surface}
    if bati:
        voisins = [p.contour for c, p in cadastre.au(jour).items() if c not in projet.parcelles]
        mitoyens, libres = bords(terrain, voisins)
        murs = [s for b in bati for s in cotes(b)]
        for nom, bord in (("recul_limites", mitoyens), ("recul_voie", libres)):
            if (d := distance(murs, bord)) is not None:
                mesures[nom] = d
    if doubles := set(mesures) & set(projet.mesures):
        raise Irregularite(f"Mesures lues sur les plans, à ne pas donner : {', '.join(sorted(doubles))}")
    mesures |= projet.mesures

    vises = bati or terrain
    en_vigueur = [z for z in plan.zones if z.au(jour)]
    zones = tuple(z for z in en_vigueur if z.touche(vises) > TOLERANCE)
    servitudes = tuple(s for s in plan.servitudes if s.au(jour) and s.touche(vises) > TOLERANCE)
    constats = []
    hors = sum(map(aire, vises)) - sum(z.touche(vises) for z in zones)
    if hors > TOLERANCE:
        constats.append(Constat("Zone", A_VERIFIER, f"{nombre(hors)} m² ne sont dans aucune zone du plan", plan.source))
    for s in (*zones, *servitudes):
        source = s.source or plan.source
        if projet.usage in s.interdits:
            constats.append(Constat(f"Usage ({s.nom})", ENFREINT, f"{plan.usages[projet.usage]} : interdit ici", source))
        for r in s.regles:
            sans_objet = r.mesure in ("recul_limites", "recul_voie") and r.mesure not in mesures
            if not sans_objet and Periode(r.debut, r.fin).contient(jour) and (not r.usages or projet.usage in r.usages):
                constats.append(_juger(r, mesures, s.nom))
        if s.accord:
            constats.append(Constat(f"Accord ({s.nom})", A_VERIFIER, f"à demander : {s.accord}", source))
    return Avis(jour, surface, mesures, zones, servitudes, tuple(constats))
