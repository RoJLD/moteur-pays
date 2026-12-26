"""The institutions of a country: who exists, at which level, in charge of what, and tied to whom, each with its dates.

The levels, kinds and powers are the country's own words, declared in its files. Only the roles and the usual relations are
given here, and a country can add to both. Who pays whom is not a relation: it belongs to the ledger of flows.
"""

import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field, fields, replace
from datetime import date
from pathlib import Path

from socle.nomenclature import commune
from socle.periode import Periode


@dataclass(frozen=True)
class Libelle:
    """An entry of a vocabulary: a kind of institution or a role."""

    nom: str


@dataclass(frozen=True)
class Echelon:
    nom: str
    rang: int  # 0 is the widest; two levels may share a rank


@dataclass(frozen=True)
class Competence:
    nom: str
    parent: str | None = None
    fonction: str | None = None  # code of the shared list of functions, to set spending beside the power


@dataclass(frozen=True)
class TypeRelation:
    nom: str  # reads "de <nom> vers"
    inverse: str  # reads "vers <inverse> de"
    sans_cycle: bool = False
    unique: bool = False  # at most one at a time for a given `de`
    simultane: bool = True  # both ends must exist while the relation holds


@dataclass(frozen=True)
class Acteur:
    nom: str
    nature: str
    echelon: str
    debut: date | None = None
    fin: date | None = None
    source: str | None = None
    secteur: str | None = None  # national accounts code
    nombre: int | None = None  # set when the entry stands for many alike, such as all municipalities
    modele: str | None = None  # the entry it is one case of, whose powers it shares: one city among all municipalities
    identifiants: dict[str, str] = field(default_factory=dict)

    @property
    def periode(self) -> Periode:
        return Periode(self.debut, self.fin)


@dataclass(frozen=True)
class Attribution:
    """An institution's role in one power."""

    acteur: str
    competence: str
    role: str
    debut: date | None = None
    fin: date | None = None
    source: str | None = None

    @property
    def cle(self) -> tuple[str, str, str]:
        return self.acteur, self.competence, self.role

    @property
    def periode(self) -> Periode:
        return Periode(self.debut, self.fin)


@dataclass(frozen=True)
class Relation:
    type: str
    de: str
    vers: str
    debut: date | None = None
    fin: date | None = None
    source: str | None = None

    @property
    def cle(self) -> tuple[str, str, str]:
        return self.type, self.de, self.vers

    @property
    def periode(self) -> Periode:
        return Periode(self.debut, self.fin)


ROLES = {
    "decide": Libelle("décide"),
    "finance": Libelle("finance"),
    "execute": Libelle("met en œuvre"),
    "controle": Libelle("contrôle"),
}
TYPES_RELATION = {
    "fait_partie_de": TypeRelation("fait partie de", "comprend", sans_cycle=True, unique=True),
    "membre_de": TypeRelation("est membre de", "a pour membre", sans_cycle=True),
    "tutelle": TypeRelation("exerce la tutelle sur", "est sous la tutelle de", sans_cycle=True),
    "controle": TypeRelation("contrôle", "est contrôlé par"),
    "nomme": TypeRelation("nomme", "est nommé par"),
    "elit": TypeRelation("élit", "est élu par"),
    "succede_a": TypeRelation("succède à", "a pour successeur", sans_cycle=True, simultane=False),
}
VOCABULAIRES = {
    "echelons": Echelon,
    "natures": Libelle,
    "roles": Libelle,
    "competences": Competence,
    "types_relation": TypeRelation,
    "acteurs": Acteur,
}
LIENS = {"attributions": Attribution, "relations": Relation}


@dataclass
class Institutions:
    echelons: dict[str, Echelon] = field(default_factory=dict)
    natures: dict[str, Libelle] = field(default_factory=dict)
    competences: dict[str, Competence] = field(default_factory=dict)
    acteurs: dict[str, Acteur] = field(default_factory=dict)
    attributions: list[Attribution] = field(default_factory=list)
    relations: list[Relation] = field(default_factory=list)
    roles: dict[str, Libelle] = field(default_factory=lambda: dict(ROLES))
    types_relation: dict[str, TypeRelation] = field(default_factory=lambda: dict(TYPES_RELATION))

    def au(self, jour: date) -> "Institutions":
        """What is in force on a given day."""
        return replace(
            self,
            acteurs={c: a for c, a in self.acteurs.items() if a.periode.contient(jour)},
            attributions=[x for x in self.attributions if x.periode.contient(jour)],
            relations=[x for x in self.relations if x.periode.contient(jour)],
        )

    def liens(self, acteur: str) -> list[tuple[str, str]]:
        """Every relation of an institution, read from its side: (wording, other institution)."""
        return [(self.types_relation[r.type].nom, r.vers) for r in self.relations if r.de == acteur] + [
            (self.types_relation[r.type].inverse, r.de) for r in self.relations if r.vers == acteur
        ]

    def secteur_de(self, acteur: str) -> str | None:
        """The national accounts sector of an institution, or of the closest body it is part of."""
        vus = set()
        while acteur in self.acteurs and acteur not in vus:
            if secteur := self.acteurs[acteur].secteur:
                return secteur
            vus.add(acteur)
            acteur = next((r.vers for r in self.relations if r.type == "fait_partie_de" and r.de == acteur), None)
        return None

    def sous_competences(self, code: str) -> set[str]:
        """A power and everything under it."""
        trouve, reste = set(), [code]
        while reste:
            if (x := reste.pop()) not in trouve:
                trouve.add(x)
                reste += [c for c, y in self.competences.items() if y.parent == x]
        return trouve

    def responsables(self, competence: str, role: str | None = None) -> list[Attribution]:
        """Who has a role in a power or in any part of it."""
        codes = self.sous_competences(competence)
        return [x for x in self.attributions if x.competence in codes and role in (None, x.role)]

    def a_competence(self, acteur: str, competence: str, jour: date, role: str | None = None) -> bool:
        """Whether an institution, existing that day, has a role in a power: given to it, or to the entry it is a case of.

        Holding a power gives every part of it. An organ does not inherit the powers of the body it sits in.
        """
        if acteur not in self.acteurs or competence not in self.competences:
            raise KeyError(f"unknown institution or power: {acteur}, {competence}")
        ce_jour, porteurs, code = self.au(jour), set(), acteur
        while code in ce_jour.acteurs and code not in porteurs:
            porteurs.add(code)
            code = ce_jour.acteurs[code].modele
        return any(
            x.acteur in porteurs and role in (None, x.role) and competence in self.sous_competences(x.competence)
            for x in ce_jour.attributions
        )

    def erreurs(self) -> list[str]:
        """What cannot be true. An empty list says the description is coherent, not that it is right."""
        e = []
        for c, a in self.acteurs.items():
            if a.nature not in self.natures:
                e.append(f"{c} : nature inconnue, {a.nature}")
            if a.echelon not in self.echelons:
                e.append(f"{c} : échelon inconnu, {a.echelon}")
            if a.secteur is not None and a.secteur not in commune("secteurs"):
                e.append(f"{c} : secteur inconnu, {a.secteur}")
            if a.modele is not None and a.modele not in self.acteurs:
                e.append(f"{c} : modèle inconnu, {a.modele}")
        e += [f"{c} : modèle pris dans une boucle" for c in _en_boucle((c, a.modele) for c, a in self.acteurs.items())]
        for c, x in self.competences.items():
            if x.parent is not None and x.parent not in self.competences:
                e.append(f"{c} : compétence parente inconnue, {x.parent}")
            if x.fonction is not None and x.fonction not in commune("fonctions"):
                e.append(f"{c} : fonction inconnue, {x.fonction}")
        e += [f"{c} : compétence prise dans une boucle" for c in _en_boucle((c, x.parent) for c, x in self.competences.items())]
        for x in self.attributions:
            nom = " / ".join(x.cle)
            for valeur, connus in zip(x.cle, (self.acteurs, self.competences, self.roles), strict=True):
                if valeur not in connus:
                    e.append(f"{nom} : {valeur} n'est pas déclaré")
            if x.acteur in self.acteurs and x.periode.deborde(self.acteurs[x.acteur].periode):
                e.append(f"{nom} : dure hors de l'existence de {x.acteur}")
        for x in self.relations:
            nom = " / ".join(x.cle)
            type_ = self.types_relation.get(x.type)
            if type_ is None:
                e.append(f"{nom} : type de relation inconnu")
            for bout in (x.de, x.vers):
                if bout not in self.acteurs:
                    e.append(f"{nom} : {bout} n'est pas déclaré")
                elif type_ and type_.simultane and x.periode.deborde(self.acteurs[bout].periode):
                    e.append(f"{nom} : dure hors de l'existence de {bout}")
        e += self._doublons() + self._boucles()
        return e

    def _doublons(self) -> list[str]:
        """The same link twice at once, or two at once where only one can hold."""
        e = []
        groupes: dict[tuple, list] = {}
        for x in self.attributions:
            groupes.setdefault(x.cle, []).append(x)
        for x in self.relations:
            type_ = self.types_relation.get(x.type)
            groupes.setdefault((x.type, x.de) if type_ and type_.unique else x.cle, []).append(x)
        for cle, liens in groupes.items():
            if any(a.periode.chevauche(b.periode) for i, a in enumerate(liens) for b in liens[i + 1 :]):
                e.append(f"{' / '.join(cle)} : déclaré plusieurs fois pour une même date")
        return e

    def _boucles(self) -> list[str]:
        """Loops on any single day: two bodies may swap places over time."""
        e = []
        for code, type_ in self.types_relation.items():
            liens = [r for r in self.relations if r.type == code]
            if not type_.sans_cycle:
                continue
            # The set of links in force only grows on a start date, so those days are enough.
            jours = sorted({r.debut or date.min for r in liens})
            en_boucle = {c for j in jours for c in _en_boucle((r.de, r.vers) for r in liens if r.periode.contient(j))}
            e += [f"{c} : pris dans une boucle, {type_.nom}" for c in sorted(en_boucle)]
        return e

    def lacunes(self) -> list[str]:
        """What is still to be documented: entries without a source or a start date."""
        entrees = list(self.acteurs.items())
        entrees += [(" / ".join(x.cle), x) for x in (*self.attributions, *self.relations)]
        return [f"{nom} : sans source" for nom, x in entrees if not x.source] + [
            f"{nom} : date de début inconnue" for nom, x in entrees if x.debut is None
        ]


def _en_boucle(aretes: Iterable[tuple[str, str | None]]) -> list[str]:
    """The nodes that can come back to themselves."""
    suivants: dict[str, set[str]] = {}
    for a, b in aretes:
        if b is not None:
            suivants.setdefault(a, set()).add(b)
    resultat = []
    for depart, voisins in suivants.items():
        vus, reste = set(), list(voisins)
        while reste:
            if (x := reste.pop()) not in vus:
                vus.add(x)
                reste += suivants.get(x, ())
        if depart in vus:
            resultat.append(depart)
    return resultat


def _construire(classe: type, valeurs: dict, ou: str):
    inconnus = set(valeurs) - {f.name for f in fields(classe)}
    if inconnus:
        raise ValueError(f"{ou}: unknown field {', '.join(sorted(inconnus))}")
    try:
        x = classe(**valeurs)
        if hasattr(x, "periode"):
            x.periode  # noqa: B018  (refuses impossible dates)
    except (TypeError, ValueError) as err:
        raise ValueError(f"{ou}: {err}") from err
    return x


def _reprendre(connus: list[dict], x: dict, cle: tuple[str, ...], ou: str) -> dict | None:
    """The earlier file's link that this one amends: the same ends, and the same start if one is given."""
    memes = [y for y in connus if all(y.get(k) == x.get(k) for k in cle)]
    if "debut" in x:
        return next((y for y in memes if y.get("debut") == x["debut"]), None)
    if len(memes) > 1:
        raise ValueError(f"{ou}: several periods match, give the start date of the one to change")
    return memes[0] if memes else None


def lire_institutions(*chemins: Path) -> Institutions:
    """Read one or several files. A later file completes the earlier ones, or changes only the fields it repeats.

    A reform is therefore a short file read after the country's own, which stays as it is.
    """
    vocabulaires: dict[str, dict[str, dict]] = {k: {} for k in VOCABULAIRES}
    liens: dict[str, list[dict]] = {k: [] for k in LIENS}
    for chemin in chemins:
        contenu = tomllib.loads(chemin.read_text(encoding="utf-8"))
        if inconnues := set(contenu) - set(VOCABULAIRES) - set(LIENS):
            raise ValueError(f"{chemin.name}: unknown section {', '.join(sorted(inconnues))}")
        for section, connus in vocabulaires.items():
            for code, x in contenu.get(section, {}).items():
                connus[code] = connus.get(code, {}) | x
        for section, classe in LIENS.items():
            cle = ("acteur", "competence", "role") if classe is Attribution else ("type", "de", "vers")
            avant = list(liens[section])  # links of one same file never amend each other
            for x in contenu.get(section, []):
                ou = f"{chemin.name}, {section}, {' / '.join(str(x.get(k)) for k in cle)}"
                ancien = _reprendre(avant, x, cle, ou)
                if ancien is None:
                    liens[section].append(dict(x))
                else:
                    ancien.update(x)
    lu = {s: {c: _construire(VOCABULAIRES[s], x, f"{s}.{c}") for c, x in v.items()} for s, v in vocabulaires.items()}
    lu["roles"] = ROLES | lu["roles"]
    lu["types_relation"] = TYPES_RELATION | lu["types_relation"]
    return Institutions(**lu, **{s: [_construire(LIENS[s], x, f"{s}, {x}") for x in v] for s, v in liens.items()})
