"""Read an international organisation with the countries' own model: institutions, dated relations, a ledger, voting rules.

`pack.toml` has the format of every pack. Three files come beside it: `membres.csv` (who belongs, from when to when),
`poids.csv` (how much each vote weighs) and `decisions.toml` (which body decides what, under which rule).
"""

import csv
import tomllib
from dataclasses import dataclass, replace
from datetime import date
from functools import cache
from pathlib import Path

from modules.deliberation.votes import Consensus, Majorite, lire_regle
from modules.reglement import construire
from packs.format import Pack, lire_pack
from socle.grand_livre import par
from socle.institutions import Acteur, Relation
from socle.periode import Periode

ICI = Path(__file__).parent
RACINE = ICI.parents[1]
CONTRIBUTIONS = "contributions"


@dataclass(frozen=True)
class Poids:
    nom: str
    source: str
    defaut: int | None = None  # weight of a member that the table leaves out; without it, a missing weight is refused


@dataclass(frozen=True)
class Decision:
    code: str
    nom: str
    organe: str  # who decides
    electeurs: str  # the body whose members vote
    regle: str  # a file beside `decisions.toml`, else from the root of the repository


@dataclass(frozen=True)
class Organisation:
    code: str
    dossier: Path
    pack: Pack
    source_membres: str
    decisions: dict[str, Decision]
    poids: dict[str, Poids]
    valeurs: dict[tuple[str, str], list[tuple[Periode, int]]]  # (weight, State) -> its values over time

    @property
    def nom(self) -> str:
        return self.pack.nom

    def membres(self, jour: date, corps: str | None = None) -> list[str]:
        """The States that belong that day to the organisation, or to one of its bodies."""
        corps = corps or self.code
        return sorted(
            r.de
            for r in self.pack.institutions.relations
            if r.type == "membre_de" and r.vers == corps and r.periode.contient(jour)
        )

    def regle(self, code: str) -> Majorite | Consensus:
        return lire_regle(self._chemin(self.decisions[code]))

    def _chemin(self, d: Decision) -> Path:
        proche = self.dossier / d.regle
        return proche if proche.exists() else RACINE / d.regle

    def electeurs(self, code: str, jour: date) -> dict[str, dict[str, int]]:
        """Who votes on a decision that day, with the weights its rule uses."""
        regle = self.regle(code)
        utiles = {c.poids for c in regle.conditions if c.poids} if isinstance(regle, Majorite) else set()
        etats = self.membres(jour, self.decisions[code].electeurs)
        if not etats:
            raise ValueError(f"{self.nom} : aucun membre connu le {jour:%d/%m/%Y}")
        return {e: {p: self._valeur(p, e, jour) for p in utiles} for e in etats}

    def _valeur(self, poids: str, etat: str, jour: date) -> int:
        for periode, valeur in self.valeurs.get((poids, etat), []):
            if periode.contient(jour):
                return valeur
        if (defaut := self.poids[poids].defaut) is None:
            raise ValueError(f"{self.poids[poids].nom.lower()} inconnue le {jour:%d/%m/%Y} : {etats()[etat]}")
        return defaut

    def contributions(self) -> tuple[int | None, dict[str, float]]:
        """The latest year known and what each member pays, the largest first; nothing when members do not pay."""
        if CONTRIBUTIONS not in self.pack.jeux:
            return None, {}
        jeu = self.pack.jeux[CONTRIBUTIONS]
        return jeu.annees[-1], par(jeu.recettes({self.code}, jeu.annees[-1]), "de")

    def erreurs(self) -> list[str]:
        """What cannot be true, in the description, the ledger or the rules."""
        acteurs, e = self.pack.institutions.acteurs, self.pack.erreurs()
        for d in self.decisions.values():
            e += [f"{d.code} : {x} n'est pas déclaré" for x in (d.organe, d.electeurs) if x not in acteurs]
            if not self._chemin(d).exists():
                e.append(f"{d.code} : règle introuvable, {d.regle}")
                continue
            regle = self.regle(d.code)
            conditions = regle.conditions if isinstance(regle, Majorite) else ()
            e += [f"{d.code} : poids inconnu, {c.poids}" for c in conditions if c.poids and c.poids not in self.poids]
        for (poids, etat), valeurs in self.valeurs.items():
            if poids not in self.poids or etat not in acteurs:
                e.append(f"{poids}, {etat} : poids ou État inconnu")
            if any(a.chevauche(b) for i, (a, _) in enumerate(valeurs) for b, _ in valeurs[i + 1 :]):
                e.append(f"{poids}, {etat} : deux valeurs pour une même date")
        annee, versees = self.contributions()
        if annee:
            presents = set(self.membres(date(annee, 1, 1))) | set(self.membres(date(annee, 12, 31)))
            e += [f"{etat} : paie sans être membre en {annee}" for etat in versees if etat not in presents]
        return e


def _table(chemin: Path) -> list[dict[str, str]]:
    if not chemin.exists():
        return []
    with chemin.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _dates(x: dict[str, str]) -> dict[str, date | None]:
    return {c: date.fromisoformat(x[c]) if x[c] else None for c in ("debut", "fin")}


@cache
def etats() -> dict[str, str]:
    """States and customs territories: code and name. The codes are those of the country packs."""
    return {x["code"]: x["nom"] for x in _table(ICI / "etats.csv")}


def lire_organisation(dossier: Path) -> Organisation:
    fiche = tomllib.loads((dossier / "decisions.toml").read_text(encoding="utf-8"))
    if inconnus := set(fiche) - {"membres", "poids", "decisions"}:
        raise ValueError(f"{dossier.name}: unknown field {', '.join(sorted(inconnus))}")
    pack, source, noms = lire_pack(dossier), fiche["membres"], etats()
    relations = [Relation("membre_de", x["etat"], x["vers"], source=source, **_dates(x)) for x in _table(dossier / "membres.csv")]
    if inconnus := {r.de for r in relations} - set(noms):
        raise ValueError(f"{dossier.name}: {', '.join(sorted(inconnus))} missing from etats.csv")
    membres = {r.de: Acteur(noms[r.de], "etat", "etat", source=source) for r in relations}
    institutions = replace(
        pack.institutions,
        acteurs=pack.institutions.acteurs | membres,
        relations=pack.institutions.relations + relations,
    )
    valeurs: dict[tuple[str, str], list[tuple[Periode, int]]] = {}
    for x in _table(dossier / "poids.csv"):
        valeurs.setdefault((x["poids"], x["etat"]), []).append((Periode(**_dates(x)), int(x["valeur"])))
    decisions = [construire(Decision, d, dossier.name) for d in fiche["decisions"]]
    return Organisation(
        dossier.name,
        dossier,
        replace(pack, institutions=institutions),
        source,
        {d.code: d for d in decisions},
        {c: construire(Poids, p, f"{dossier.name}, {c}") for c, p in fiche.get("poids", {}).items()},
        valeurs,
    )


@cache
def organisations() -> dict[str, Organisation]:
    return {p.parent.name: lire_organisation(p.parent) for p in sorted(ICI.glob("*/pack.toml"))}
