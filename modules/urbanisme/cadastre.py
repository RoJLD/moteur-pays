"""Plots of land through time: where each one is, which one it comes from, and who holds it.

A plot is never redrawn. Dividing or joining plots closes them and opens new ones, so any day can be asked again and any plot
traced back to the first. A division must cover exactly the plot it replaces.

Holders are codes, such as those of `modules/registres`, never names. What is written here proves nothing by itself: in many
countries, France among them, the land register for taxes is not the proof of ownership.
"""

import tomllib
from dataclasses import dataclass, field, replace
from datetime import date
from fractions import Fraction
from pathlib import Path

from modules.reglement import Irregularite, lire_part
from modules.urbanisme.geometrie import Forme, aire, aire_commune, lire_forme, separees

TOLERANCE = 0.5  # square metres


@dataclass(frozen=True)
class Parcelle:
    code: str
    contour: Forme
    depuis: date | None = None  # None when nobody knows
    fin: date | None = None  # the first day without it
    meres: tuple[str, ...] = ()
    acte: str = ""

    @property
    def aire(self) -> float:
        return aire(self.contour)

    def au(self, jour: date) -> bool:
        return (self.depuis is None or self.depuis <= jour) and (self.fin is None or jour < self.fin)


@dataclass(frozen=True)
class Detention:
    """Who holds a plot from a day on, and in what shares."""

    depuis: date | None
    parts: dict[str, Fraction]
    acte: str


@dataclass
class Cadastre:
    nom: str = "Cadastre"
    source: str = ""
    parcelles: dict[str, Parcelle] = field(default_factory=dict)
    detentions: dict[str, list[Detention]] = field(default_factory=dict)

    # --- Reading

    def lire(self, code: str) -> Parcelle:
        if code not in self.parcelles:
            raise Irregularite(f"Parcelle inconnue : {code}")
        return self.parcelles[code]

    def active(self, code: str, jour: date) -> Parcelle:
        p = self.lire(code)
        if not p.au(jour):
            raise Irregularite(f"La parcelle {code} n'existe pas au {jour:%d/%m/%Y}")
        return p

    def au(self, jour: date) -> dict[str, Parcelle]:
        return {c: p for c, p in self.parcelles.items() if p.au(jour)}

    def detenteurs(self, code: str, jour: date) -> dict[str, Fraction]:
        self.active(code, jour)
        parts: dict[str, Fraction] = {}
        for d in self.detentions.get(code, ()):
            if d.depuis is None or d.depuis <= jour:
                parts = d.parts
        return dict(parts)

    def origine(self, code: str) -> list[str]:
        """The plots this one comes from, nearest first."""
        vues: list[str] = []
        suite = list(self.lire(code).meres)
        while suite:
            if (c := suite.pop(0)) not in vues:
                vues.append(c)
                suite += self.parcelles[c].meres
        return vues

    def chevauchements(self, jour: date) -> list[tuple[str, str, float]]:
        """Plots that claim the same ground: either the map is wrong, or a border is disputed."""
        actives = list(self.au(jour).values())
        return [
            (p.code, q.code, commune)
            for i, p in enumerate(actives)
            for q in actives[i + 1 :]
            if not separees(p.contour, q.contour) and (commune := aire_commune(p.contour, q.contour)) > TOLERANCE
        ]

    # --- Writing

    def _ouvrir(self, p: Parcelle) -> None:
        if p.code in self.parcelles:
            raise Irregularite(f"Ce numéro a déjà servi : {p.code}")
        self.parcelles[p.code] = p

    def inscrire(self, code: str, contour: Forme, depuis: date | None = None, acte: str = "") -> None:
        self._ouvrir(Parcelle(code, contour, depuis, acte=acte))

    def _remplacer(self, jour: date, meres: list[str], filles: dict[str, Forme], acte: str) -> None:
        if not acte.strip():
            raise Irregularite("Une division ou une réunion cite l'acte qui la fonde")
        anciennes = [self.active(c, jour) for c in meres]
        if any(p.depuis == jour for p in anciennes):
            raise Irregularite("Une parcelle ne disparaît pas le jour où elle apparaît")
        if pris := [c for c in filles if c in self.parcelles]:
            raise Irregularite(f"Ce numéro a déjà servi : {', '.join(pris)}")
        parts = [self.detenteurs(c, jour) for c in meres]
        if any(p != parts[0] for p in parts):
            raise Irregularite("Des parcelles se réunissent quand elles ont les mêmes propriétaires, dans les mêmes parts")
        for p in anciennes:
            self.parcelles[p.code] = replace(p, fin=jour)
        for code, contour in filles.items():
            self._ouvrir(Parcelle(code, contour, jour, meres=tuple(meres), acte=acte))
            if parts[0]:
                self.detentions[code] = [Detention(jour, parts[0], acte)]

    def diviser(self, jour: date, code: str, filles: dict[str, Forme], acte: str) -> None:
        mere = self.active(code, jour)
        if len(filles) < 2:
            raise Irregularite("Une division donne au moins deux parcelles")
        formes = list(filles.values())
        for f, forme in filles.items():
            if aire(forme) - aire_commune(forme, mere.contour) > TOLERANCE:
                raise Irregularite(f"La parcelle {f} sort de celle qui est divisée")
        if any(aire_commune(a, b) > TOLERANCE for i, a in enumerate(formes) for b in formes[i + 1 :]):
            raise Irregularite("Deux des nouvelles parcelles se chevauchent")
        if abs(reste := mere.aire - sum(map(aire, formes))) > TOLERANCE:
            raise Irregularite(f"La division laisse {reste:.1f} m² sans parcelle")
        self._remplacer(jour, [code], filles, acte)

    def reunir(self, jour: date, codes: list[str], nouveau: str, acte: str) -> None:
        """Join plots into one. They keep their rings: nothing is lost if they do not touch."""
        if len(set(codes)) < 2 or len(set(codes)) != len(codes):
            raise Irregularite("Une réunion porte sur au moins deux parcelles différentes")
        contour = tuple(a for c in codes for a in self.active(c, jour).contour)
        self._remplacer(jour, list(codes), {nouveau: contour}, acte)

    def muter(self, jour: date, code: str, parts: dict[str, str | Fraction], acte: str) -> None:
        """A sale, a gift, an inheritance: new holders from this day on."""
        self.active(code, jour)
        lues = {qui: lire_part(p) for qui, p in parts.items()}
        if sum(lues.values()) != 1 or not all(lues.values()):
            raise Irregularite("Les parts des propriétaires font un tout")
        if not acte.strip():
            raise Irregularite("Un changement de propriétaire cite son acte")
        suite = self.detentions.setdefault(code, [])
        if suite and (derniere := suite[-1].depuis) and jour <= derniere:
            raise Irregularite("Un changement de propriétaire suit le précédent")
        suite.append(Detention(jour, lues, acte))


def lire_cadastre(chemin: Path) -> Cadastre:
    """`[parcelles.<code>]` holds `contour`, a list of rings, and may hold `depuis`, `acte` and `detenteurs`."""
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if inconnus := set(fiche) - {"nom", "source", "parcelles"}:
        raise ValueError(f"{chemin.name}: unknown fields: {', '.join(sorted(inconnus))}")
    c = Cadastre(fiche["nom"], fiche["source"])
    for code, x in fiche["parcelles"].items():
        if inconnus := set(x) - {"contour", "depuis", "acte", "detenteurs"}:
            raise ValueError(f"{chemin.name}: {code}: unknown fields: {', '.join(sorted(inconnus))}")
        c.inscrire(code, lire_forme(x["contour"], f"{chemin.name}: {code}"), x.get("depuis"), x.get("acte", ""))
        if parts := x.get("detenteurs"):
            lues = {qui: lire_part(p) for qui, p in parts.items()}
            if sum(lues.values()) != 1:
                raise ValueError(f"{chemin.name}: {code}: the shares do not add up to 1")
            c.detentions[code] = [Detention(x.get("depuis"), lues, x.get("acte", ""))]
    return c
