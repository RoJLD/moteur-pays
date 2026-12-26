"""What a State spends on its exclusive missions, at which level, through whom, and with how many people.

Two sources that do not add up to the same: the national accounts, alike in every country, count every level of government; a
State's own budget is finer and more recent, but only counts the State. They are shown side by side, never mixed.
"""

import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cache

from modules.dette_publique.scenarios import RACINE, charger_pack
from modules.regalien.extraire import NIVEAUX
from modules.reglement import construire
from packs.commun import Dossier
from packs.format import ICI, Pack, lire_pack

ENSEMBLE = "S13"
ORDRE = "GF03"  # public order as a whole, all that some countries publish


@dataclass(frozen=True)
class Domaine:
    nom: str
    fonctions: tuple[str, ...]
    note: str = ""


@dataclass(frozen=True)
class Description:
    """How one country organises a domain, in its own codes."""

    programmes: tuple[str, ...] = ()
    competences: tuple[str, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class FichePays:
    domaines: dict[str, Description] = field(default_factory=dict)
    budgets: tuple[str, ...] = ()
    payeurs: str = ""
    operateurs: str = ""
    emplois: dict = field(default_factory=dict)

    def __post_init__(self):
        lus = {c: construire(Description, x, c) for c, x in self.domaines.items()}
        if inconnus := set(lus) - set(domaines()):
            raise ValueError(f"unknown domains: {', '.join(sorted(inconnus))}")
        programmes = [p for x in lus.values() for p in x.programmes]
        if len(set(programmes)) != len(programmes):
            raise ValueError("a programme is counted in two domains")
        object.__setattr__(self, "domaines", lus)


@cache
def domaines() -> dict[str, Domaine]:
    fiche = tomllib.loads((RACINE / "modules" / "regalien" / "domaines.toml").read_text(encoding="utf-8"))
    return {c: construire(Domaine, x, c) for c, x in fiche.items()}


def pays_couverts() -> list[str]:
    return sorted(p.parents[2].name for p in (RACINE / "packs").glob("*/regalien/extraits/niveaux.csv"))


@cache
def fiche_pays(pays: str) -> FichePays:
    """Empty when the country has national accounts but no description of its own."""
    chemin = RACINE / "packs" / pays / "regalien" / "domaines.toml"
    if not chemin.exists():
        return FichePays()
    return construire(FichePays, tomllib.loads(chemin.read_text(encoding="utf-8")), f"{pays}, {chemin.name}")


@cache
def pack(pays: str) -> Pack:
    return lire_pack(ICI / pays)


# --- National accounts


@cache
def depenses(pays: str) -> dict[int, dict[str, dict[str, float]]]:
    """{year: {level of government: {function: millions}}}"""
    if pays not in pays_couverts():
        raise ValueError(f"Pas de dépenses par niveau pour {pays}. Couverts : {', '.join(pays_couverts())}")
    sortie: dict[int, dict[str, dict[str, float]]] = {}
    for x in Dossier(RACINE / "packs" / pays / "regalien").lire("niveaux"):
        if x["valeur"] is not None:
            cle = dict(m.split("=", 1) for m in x["cle"].split(";"))
            sortie.setdefault(x["annee"], {}).setdefault(cle["SECTOR"], {})[cle["EXPENDITURE"]] = x["valeur"]
    return dict(sorted(sortie.items()))


def _pib(pays: str, annee: int) -> float:
    return charger_pack(pays).charger().apu[annee].pib


def derniere_annee(pays: str) -> int:
    """The last year with both spending and GDP."""
    apu = charger_pack(pays).charger().apu
    return max(a for a, x in depenses(pays).items() if a in apu and "GF02" in x.get(ENSEMBLE, {}))


def montant(pays: str, fonctions: Iterable[str], annee: int, niveau: str = ENSEMBLE) -> float | None:
    """Millions, or None when the country does not publish that detail."""
    lus = depenses(pays).get(annee, {}).get(niveau, {})
    fonctions = tuple(fonctions)
    return sum(lus[f] for f in fonctions) if fonctions and all(f in lus for f in fonctions) else None


def part_du_pib(pays: str, fonctions: Iterable[str], annee: int) -> float | None:
    m = montant(pays, fonctions, annee)
    return None if m is None else 100 * m / _pib(pays, annee)


def niveaux(pays: str, fonctions: Iterable[str], annee: int) -> dict[str, float]:
    """Share of each level in what they all spend. Money one level gives another is counted twice, hence shares and no total."""
    fonctions = tuple(fonctions)
    lus = {n: m for n in NIVEAUX if (m := montant(pays, fonctions, annee, n))}
    total = sum(lus.values())
    return {n: m / total for n, m in lus.items()} if total else {}


# --- The State's own budget


@dataclass(frozen=True)
class Budget:
    nom: str
    etape: str
    annee: int
    par_programme: dict[str, float]  # millions

    @property
    def total(self) -> float:
        return sum(self.par_programme.values())


def budgets(pays: str, domaine: str) -> list[Budget]:
    fiche, p = fiche_pays(pays), pack(pays)
    programmes = fiche.domaines.get(domaine, Description()).programmes
    sortie = []
    for code in fiche.budgets if programmes else ():
        jeu = p.jeux[code]
        (annee,) = jeu.annees
        lus = {x: sum(e.montant for e in jeu.ecritures if e.programme == x) for x in programmes}
        sortie.append(Budget(jeu.nom, jeu.etape, annee, lus))
    return sortie


def emplois(pays: str, domaine: str) -> float | None:
    """Jobs paid by the State, for the year named in the country's file."""
    fiche = fiche_pays(pays)
    if not fiche.emplois or not (programmes := fiche.domaines.get(domaine, Description()).programmes):
        return None
    lus = {x["programme"]: float(x["emplois"]) for x in Dossier(RACINE / "packs" / pays / "regalien").lire_table("emplois")}
    return sum(lus.get(p, 0.0) for p in programmes)


@dataclass(frozen=True)
class Organisation:
    responsables: dict[str, str]  # code to name of those that decide or carry it out
    operateurs: tuple[tuple[str, float], ...]  # what the State pays each of them, in millions, largest first


def organisation(pays: str, domaine: str) -> Organisation:
    fiche, p = fiche_pays(pays), pack(pays)
    d = fiche.domaines.get(domaine, Description())
    noms = p.institutions.acteurs
    codes = [x.acteur for c in d.competences for x in p.institutions.responsables(c)]
    if fiche.payeurs:
        codes += [x.de for x in p.jeux[fiche.payeurs].ecritures if x.programme in d.programmes]
    verse: dict[str, float] = {}
    if fiche.operateurs:
        for x in p.jeux[fiche.operateurs].ecritures:
            if x.programme in d.programmes:
                verse[x.vers] = verse.get(x.vers, 0.0) + x.montant
    return Organisation(
        {c: noms[c].nom for c in dict.fromkeys(codes)},
        tuple((noms[c].nom, m) for c, m in sorted(verse.items(), key=lambda x: -x[1])),
    )


def services(pays: str, ministere: str) -> list[str]:
    """What an institution is made of. One ministry can run several domains, and nothing says which service is for which."""
    i = pack(pays).institutions
    return [i.acteurs[r.de].nom for r in i.relations if r.type == "fait_partie_de" and r.vers == ministere]
