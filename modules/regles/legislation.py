"""Taxes and benefits as dated rules, each version tied to the text it comes from. Nothing here names a country.

A reform is a file read after the country's own: whatever version it gives wins while it is in force, and the country's
version applies again before and after.
"""

import tomllib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from modules.regles.formules import Formule, lire_formule
from socle.periode import Periode

GENRES = ("entites", "donnees", "parametres", "baremes", "regles")


@dataclass(frozen=True)
class Entite:
    nom: str
    membres: str | None = None  # the entity it groups: a household groups persons


@dataclass(frozen=True)
class Donnee:
    """What is known about a case before any rule applies."""

    nom: str
    entite: str
    defaut: float | None = None  # without one, a case that leaves it out is refused


@dataclass(frozen=True)
class Version:
    periode: Periode
    contenu: float | tuple[tuple[float, float], ...] | Formule
    source: str | None = None  # the article, as one would cite it
    lien: str | None = None
    fichier: str = ""


@dataclass
class Texte:
    """A figure, a scale or a rule through time. Each file adds a layer, the last one first."""

    nom: str
    entite: str | None = None  # for rules only
    unite: str | None = None
    couches: list[list[Version]] = field(default_factory=list)

    def au(self, jour: date) -> Version | None:
        for couche in self.couches:
            for v in couche:
                if v.periode.contient(jour):
                    return v
        return None

    @property
    def versions(self) -> list[Version]:
        return [v for couche in self.couches for v in couche]


@dataclass
class Legislation:
    entites: dict[str, Entite] = field(default_factory=dict)
    donnees: dict[str, Donnee] = field(default_factory=dict)
    parametres: dict[str, Texte] = field(default_factory=dict)
    baremes: dict[str, Texte] = field(default_factory=dict)
    regles: dict[str, Texte] = field(default_factory=dict)

    def entite_de(self, nom: str) -> str | None:
        """The entity that a piece of data or a rule describes; None when it is neither."""
        x = self.donnees.get(nom) or self.regles.get(nom)
        return x.entite if x else None

    def lacunes(self) -> list[str]:
        """Versions that do not say which text they come from."""
        return [
            f"{genre}.{code}, version of {v.periode.debut or 'unknown start'} in {v.fichier}: no source"
            for genre in ("parametres", "baremes", "regles")
            for code, t in getattr(self, genre).items()
            for v in t.versions
            if not v.source
        ]


def _bareme(tranches: list, ou: str) -> tuple[tuple[float, float], ...]:
    """[threshold, rate] pairs: each rate applies to the part above its threshold, up to the next one."""
    if not tranches or any(not isinstance(t, list) or len(t) != 2 for t in tranches):
        raise ValueError(f"{ou}: `tranches` is a list of [threshold, rate]")
    seuils = [s for s, _ in tranches]
    if seuils != sorted(set(seuils)):
        raise ValueError(f"{ou}: thresholds must rise")
    return tuple((float(s), float(t)) for s, t in tranches)


CONTENUS = {"parametres": "valeur", "baremes": "tranches", "regles": "formule"}


def _couche(genre: str, code: str, versions: list[dict], fichier: str) -> list[Version]:
    ou, cle = f"{fichier}: {genre}.{code}", CONTENUS[genre]
    lues = []
    for v in sorted(versions, key=lambda v: v.get("debut") or date.min):
        if inconnus := set(v) - {"debut", "fin", "source", "lien", cle}:
            raise ValueError(f"{ou}: unknown fields: {', '.join(sorted(inconnus))}")
        if cle not in v:
            raise ValueError(f"{ou}: a version needs `{cle}`")
        lues.append(v)
    resultat = []
    for v, suivante in zip(lues, [*lues[1:], {}], strict=True):
        debut, fin, apres = v.get("debut"), v.get("fin"), suivante.get("debut")
        if suivante and (apres is None or apres == debut or (fin and fin > apres)):
            raise ValueError(f"{ou}: two versions overlap on {apres or 'an unknown start'}")
        try:
            periode = Periode(debut, fin or apres)
            if genre == "regles":
                contenu = lire_formule(v[cle])
            else:
                contenu = _bareme(v[cle], ou) if genre == "baremes" else float(v[cle])
        except (TypeError, ValueError, AttributeError) as e:
            raise ValueError(f"{ou}: {e}") from e
        resultat.append(Version(periode, contenu, v.get("source"), v.get("lien"), fichier))
    return resultat


def _ajouter(loi: Legislation, fiche: dict, fichier: str) -> None:
    if inconnus := set(fiche) - {*GENRES, "nom", "raison"}:
        raise ValueError(f"{fichier}: unknown sections: {', '.join(sorted(inconnus))}")
    for genre, classe in (("entites", Entite), ("donnees", Donnee)):
        for code, champs in fiche.get(genre, {}).items():
            connus = getattr(loi, genre)
            try:
                connus[code] = classe(**(vars(connus[code]) if code in connus else {}) | champs)
            except TypeError as e:
                raise ValueError(f"{fichier}: {genre}.{code}: {e}") from e
    for genre in CONTENUS:
        textes = getattr(loi, genre)
        for code, champs in fiche.get(genre, {}).items():
            champs = dict(champs)
            versions = champs.pop("versions", [])
            if inconnus := set(champs) - {"nom", "entite", "unite"}:
                raise ValueError(f"{fichier}: {genre}.{code}: unknown fields: {', '.join(sorted(inconnus))}")
            if code not in textes:
                if "nom" not in champs or (genre == "regles") != ("entite" in champs):
                    raise ValueError(f"{fichier}: {genre}.{code}: needs `nom`" + (", `entite`" if genre == "regles" else " only"))
                textes[code] = Texte(champs["nom"])
            for k, v in champs.items():
                setattr(textes[code], k, v)
            if versions:
                textes[code].couches.insert(0, _couche(genre, code, versions, fichier))


def _verifier(loi: Legislation) -> None:
    """Every name a formula uses must exist, once, on the right entity."""
    vus: dict[str, str] = {}
    for genre in GENRES[1:]:
        for code in getattr(loi, genre):
            if code in vus:
                raise ValueError(f"{code} is both in {vus[code]} and {genre}")
            vus[code] = genre
    for code, e in loi.entites.items():
        if e.membres and (e.membres not in loi.entites or loi.entites[e.membres].membres):
            raise ValueError(f"entites.{code}: `membres` must be an entity that groups nothing itself")
    for genre in ("donnees", "regles"):
        for code, x in getattr(loi, genre).items():
            if x.entite not in loi.entites:
                raise ValueError(f"{genre}.{code}: unknown entity {x.entite}")
    for code, regle in loi.regles.items():
        ici = regle.entite
        membres = loi.entites[ici].membres
        for v in regle.versions:

            def refuser(quoi: str, v=v, code=code):
                raise ValueError(f"{v.fichier}: regles.{code}: {quoi} in: {v.contenu.texte}")

            for nom in v.contenu.noms:
                if nom not in loi.parametres and loi.entite_de(nom) != ici:
                    refuser(f"`{nom}` is not known for {ici}")
            for fonction, nom in v.contenu.appels:
                if fonction == "bareme":
                    if nom not in loi.baremes:
                        refuser(f"unknown scale `{nom}`")
                elif not membres or loi.entite_de(nom) != membres:
                    refuser(f"`{nom}` is not known for the members of {ici}")
            for groupe, nom in v.contenu.groupes:
                if groupe not in loi.entites or loi.entites[groupe].membres != ici or loi.entite_de(nom) != groupe:
                    refuser(f"`{groupe}.{nom}` cannot be read from {ici}")


def lire_legislation(*chemins: Path | str) -> Legislation:
    """Read a country's files, then any reform, in that order."""
    loi = Legislation()
    for chemin in (Path(c) if isinstance(c, str) else c for c in chemins):  # or anything with a name and a text to read
        _ajouter(loi, tomllib.loads(chemin.read_text(encoding="utf-8")), chemin.name)
    _verifier(loi)
    return loi
