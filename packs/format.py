"""The pack format, version 1: a country, or one institution in it, described by files alone.

`pack.toml` is the only required file:

    format = 1
    nom = "France"
    monnaie = "€"
    parent = "fr"                    # only for an institution described inside a country
    institutions = ["institutions.toml"]

    [jeux.budget]                    # one table per publication of flows
    nom = "Budget de l'État"
    source = "Loi de finances pour 2026"
    etape = "vote"                   # prevu, vote or execute
    fichier = "budget.csv"           # annee,de,vers,operation,montant and, if known, fonction,detail,programme

    [programmes]                     # only if entries name the budget's own programmes
    liste = "programmes.toml"        # the country's list: missions, then programmes
    fonctions = "fonctions.toml"     # how each programme translates into the shared list of functions

The national accounts of a country that has them are added by themselves, see `packs/flux_publics.py`.
"""

import csv
import io
import tomllib
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from packs import flux_publics
from socle.grand_livre import Ecriture, Jeu
from socle.institutions import Institutions, lire_institutions
from socle.nomenclature import Correspondance, Nomenclature, commune, lire_correspondance, lire_nomenclature

ICI = Path(__file__).parent
FORMAT = 1
COLONNES = ("annee", "de", "vers", "operation", "montant", "fonction", "detail", "programme")
CHAMPS = {"format", "nom", "monnaie", "parent", "institutions", "jeux", "programmes"}


@dataclass(frozen=True)
class Pack:
    code: str
    nom: str
    monnaie: str
    institutions: Institutions
    jeux: dict[str, Jeu] = field(default_factory=dict)
    parent: str | None = None
    programmes: Nomenclature | None = None
    fonctions: Correspondance | None = None

    def erreurs(self) -> list[str]:
        inconnus = {
            f"{j.nom} : programme inconnu, {x.programme}"
            for j in self.jeux.values()
            for x in j.ecritures
            if x.programme is not None and (self.programmes is None or x.programme not in self.programmes)
        }
        return (
            self.institutions.erreurs() + [e for j in self.jeux.values() for e in j.erreurs(self.institutions)] + sorted(inconnus)
        )

    def par_fonction(self, ecritures: Iterable[Ecriture]) -> dict[str | None, float]:
        """Amounts by shared function: the one the source gives, else the programme's. None gathers what has neither."""
        total: dict[str | None, float] = defaultdict(float)
        for x in ecritures:
            parts = {x.fonction: 1.0}
            if x.fonction is None and self.fonctions:
                parts = self.fonctions.parts.get(x.programme, parts)
            for fonction, part in parts.items():
                total[fonction] += x.montant * part
        return dict(total)


class Livre:
    """Adds up the lines that differ only by details left out, then writes them in millions."""

    def __init__(self):
        self.montants: dict[tuple, float] = defaultdict(float)

    def ecrire(self, annee, de, vers, operation, montant, fonction="", detail="", programme=""):
        self.montants[annee, de, vers, operation, fonction, detail, programme] += montant

    def texte(self) -> str:
        tampon = io.StringIO()
        w = csv.writer(tampon, lineterminator="\n")
        w.writerow(COLONNES)
        for (annee, de, vers, operation, *reste), montant in sorted(self.montants.items()):
            if abs(montant) >= 500:  # the ledger keeps thousandths of a million
                w.writerow((annee, de, vers, operation, f"{montant / 1e6:.3f}", *reste))
        return tampon.getvalue()


def lire_ecritures(chemin: Path) -> list[Ecriture]:
    with chemin.open(encoding="utf-8", newline="") as f:
        return [
            Ecriture(
                int(x["annee"]), x["de"], x["vers"], x["operation"], float(x["montant"]),
                x.get("fonction") or None, x.get("detail") or None, x.get("programme") or None,
            )
            for x in csv.DictReader(f)
        ]  # fmt: skip


def lire_pack(dossier: Path, *reformes: Path) -> Pack:
    """Read one pack. Each reform is an institutions file read after the pack's own."""
    x = tomllib.loads((dossier / "pack.toml").read_text(encoding="utf-8"))
    if x.get("format") != FORMAT:
        raise ValueError(f"{dossier.name}: format {x.get('format')} is not supported, expected {FORMAT}")
    if inconnus := set(x) - CHAMPS:
        raise ValueError(f"{dossier.name}: unknown field {', '.join(sorted(inconnus))}")
    parent = x.get("parent")
    chemins = [dossier / f for f in x.get("institutions", [])]
    if parent:  # an institution keeps its country's vocabulary and institutions, and adds its own
        haut = tomllib.loads((ICI / parent / "pack.toml").read_text(encoding="utf-8"))
        chemins = [ICI / parent / f for f in haut.get("institutions", [])] + chemins
    jeux = {
        code: Jeu(j["nom"], j["source"], j["etape"], lire_ecritures(dossier / j["fichier"]))
        for code, j in x.get("jeux", {}).items()
    }
    if dossier.parent == ICI and dossier.name in flux_publics.DECRITS:
        jeux["comptes_nationaux"] = flux_publics.charger(dossier.name)
    programmes = fonctions = None
    if "programmes" in x:
        programmes = lire_nomenclature(dossier / x["programmes"]["liste"])
        fonctions = lire_correspondance(dossier / x["programmes"]["fonctions"], programmes, commune("fonctions"))
    return Pack(dossier.name, x["nom"], x["monnaie"], lire_institutions(*chemins, *reformes), jeux, parent, programmes, fonctions)


def pays() -> list[str]:
    return sorted(p.parent.name for p in ICI.glob("*/pack.toml"))
