"""A folder that holds what a town hall needs when its machines no longer answer. It opens anywhere, without network or account.

Inside: a page to read or print, a copy of the data, a notebook to fill in, and the program itself, which only needs Python. Kept on
a disk that is unplugged once the copy is made. The fingerprint of the whole is short enough to be written on paper elsewhere: that
paper, not the folder, is what tells an intact box from one that was changed.

The folder is not encrypted, and holds personal data. It is for a locked drawer, on an encrypted disk.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.commune.commune import PARTIES, Commune, lire_commune
from modules.commune.regles import lire_regles_commune
from modules.continuite.pages import page
from modules.continuite.regles import ReglesContinuite, lire_regles_continuite
from modules.reglement import Irregularite

RACINE = Path(__file__).parent.parent.parent
PROGRAMME = ("modules", "regles", "socle", "lancer.py", "LICENSE.md")
MANIFESTE = "manifeste.json"
CAHIER = """# Ce qui a été écrit sur papier, à saisir une fois les machines saines. Une fiche papier, un bloc [[fiches]].
# Un numéro par fiche, sans trou : une fiche gâchée s'inscrit avec genre = "annulee".
# Le jour est celui où la chose a eu lieu. L'auteur est la personne qui a fait l'acte, par son code.
code = "{code}"

# [[fiches]]
# numero = 1
# genre = "acte"
# jour = {jour}
# auteur = "code-de-l-officier"
# contenu = {{ registre = "naissance", numero = "N-{annee}-0001", valeurs = {{ nom = "…", prenoms = "…" }} }}

# [[fiches]]
# numero = 2
# genre = "presences"
# jour = {jour}
# auteur = "code-de-l-agent"
# contenu = {{ service = "cantine", presents = ["code-enfant-1", "code-enfant-2"] }}
"""


@dataclass(frozen=True)
class Boitier:
    dossier: Path
    jour: date
    institution: str
    empreinte: str  # to write on paper, away from the box


def _empreinte_fichier(chemin: Path) -> str:
    with chemin.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _fichiers(dossier: Path) -> dict[str, str]:
    """Every file but the list itself. Reading the program leaves traces, which do not count."""
    lus = {}
    for f in sorted(dossier.rglob("*")):
        nom = f.relative_to(dossier).as_posix()
        if f.is_symlink():
            lus[nom] = "lien"  # never followed: it could lead anywhere
        elif f.is_file() and nom != MANIFESTE and "__pycache__" not in f.parts:
            lus[nom] = _empreinte_fichier(f)
    return lus


def sceau(contenu: bytes) -> str:
    """Eight groups of four: short enough to copy by hand, too long to forge."""
    h = hashlib.sha256(contenu).hexdigest()[:32]
    return "-".join(h[i : i + 4] for i in range(0, 32, 4))


def fabriquer(
    commune: Commune, ou: Path, jour: date, regles: str, *, plan: str = "fr-commune", nom: str = "", noms: Mapping[str, str] | None = None,
    contacts: Mapping[str, str] | None = None, joindre: Mapping[str, Path] | None = None, programme: bool = True,
) -> Boitier:  # fmt: skip
    """Make a new box in `ou`, whole or not at all. `regles` names the file of `regles/communes` that the municipality follows.

    `noms` tells who is behind the codes, `contacts` the phone numbers, and `joindre` adds files, such as a copy of the app.
    """
    r = lire_regles_continuite(plan)
    if lire_regles_commune(regles) != commune.regles:
        raise Irregularite("Ces règles ne sont pas celles que suit la commune")
    if fautes := commune.verifier():
        raise Irregularite(f"La commune ne peut pas être copiée : ses journaux sont altérés. {fautes[0]}")
    if any(Path(x).name != x or not x or x.startswith(".") for x in joindre or ()):
        raise ValueError("joindre: plain file names only")
    if inconnus := set(contacts or ()) - set(r.appuis):
        raise ValueError(f"contacts: unknown {', '.join(sorted(inconnus))}, choose among {', '.join(r.appuis)}")
    cible, essai = ou / f"boitier-{jour.isoformat()}", ou / f"boitier-{jour.isoformat()}.partiel"
    if cible.exists():
        raise Irregularite("Un boîtier existe déjà pour ce jour")
    if essai.exists():
        shutil.rmtree(essai)
    essai.mkdir(parents=True, mode=0o700)
    try:
        commune.ecrire(essai / "donnees")
        fiche = {
            "jour": jour.isoformat(), "institution": commune.institution, "nom": nom, "regles": regles, "plan": plan,
            "employeur": commune.personnel.employeur, "tetes": {p: getattr(commune, p).tete for p in PARTIES} | {"conseil": commune.tete},
        }  # fmt: skip
        (essai / "commune.json").write_text(json.dumps(fiche, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        texte = page(commune, r, jour, nom or commune.institution, dict(noms or {}), dict(contacts or {}))
        (essai / "A-LIRE.html").write_text(texte, encoding="utf-8")
        (essai / "cahier.toml").write_text(CAHIER.format(code=jour.isoformat(), jour=jour, annee=jour.year), encoding="utf-8")
        for cle, fichier in (joindre or {}).items():
            (essai / "joints").mkdir(exist_ok=True)
            shutil.copyfile(fichier, essai / "joints" / cle)
        if programme:
            _copier_programme(essai / "programme", commune)
        manifeste = json.dumps({"jour": jour.isoformat(), "fichiers": _fichiers(essai)}, ensure_ascii=False, indent=1).encode()
        (essai / MANIFESTE).write_bytes(manifeste)
        relire(essai)  # a copy that was never read back is not one
        if programme:
            _essayer_programme(essai)
        os.replace(essai, cible)
    except BaseException:
        shutil.rmtree(essai, ignore_errors=True)
        raise
    return Boitier(cible, jour, commune.institution, sceau(manifeste))


def _copier_programme(vers: Path, commune: Commune) -> None:
    """The code, and the few files of `packs` that these rules read: a whole country is too heavy, and useless here."""
    vers.mkdir()
    lois = {f for r in commune.regles.regles_paie.values() for f in r.legislation} | {commune.comptes.regles.flux}
    for nom in sorted(f for f in lois if f and f.startswith("packs/")):
        (vers / nom).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(RACINE / nom, vers / nom)
    for nom in PROGRAMME:
        source = RACINE / nom
        if source.is_dir():
            shutil.copytree(source, vers / nom, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        elif source.exists():
            shutil.copyfile(source, vers / nom)


def _essayer_programme(boitier: Path) -> None:
    """Let the program of the box read the box, as on the day it is needed."""
    seul = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    commande = [sys.executable, "-B", "lancer.py", "continuite", "controler", ".."]
    essai = subprocess.run(
        commande, cwd=boitier / "programme", env=seul, capture_output=True, text=True, encoding="utf-8", timeout=120, check=False
    )
    if essai.returncode:
        raise Irregularite(f"Le programme copié ne sait pas relire le boîtier. {(essai.stdout + essai.stderr).strip()[-300:]}")


def controler(dossier: Path, empreinte: str | None = None, jour: date | None = None) -> list[str]:
    """What is wrong with a box. Without the fingerprint kept on paper, a careful forgery does not show. The notebook may be filled in."""
    try:
        brut = (dossier / MANIFESTE).read_bytes()
        attendus = json.loads(brut)["fichiers"]
        fait_le = date.fromisoformat(json.loads(brut)["jour"])
        plan = json.loads((dossier / "commune.json").read_text(encoding="utf-8"))["plan"]
    except (OSError, ValueError, KeyError, TypeError):
        return ["Ce dossier n'est pas un boîtier, ou sa liste de fichiers est abîmée"]
    fautes = []
    if empreinte is not None and "".join(empreinte.lower().split()).replace("-", "") != sceau(brut).replace("-", ""):
        fautes.append("L'empreinte n'est pas celle qui est notée sur papier : ne pas se servir de ce boîtier")
    lus = _fichiers(dossier)
    for nom in sorted((set(attendus) | set(lus)) - {"cahier.toml"}):
        if attendus.get(nom) != lus.get(nom):
            fautes.append(f"{nom} : {'manque' if nom not in lus else 'ajouté' if nom not in attendus else 'modifié'}")
    if jour and not fautes and jour > (limite := lire_regles_continuite(plan).fraicheur.fin(fait_le)):
        fautes.append(f"Ce boîtier date du {fait_le:%d/%m/%Y} : il fallait le refaire avant le {limite:%d/%m/%Y}")
    return fautes


def relire(dossier: Path) -> tuple[Commune, ReglesContinuite]:
    """Start again from a box: the municipality as it was, checked against what the box says of itself. This is also the trial to repeat."""
    if fautes := controler(dossier):
        raise Irregularite(f"Ce boîtier ne peut pas servir. {fautes[0]}")
    fiche = json.loads((dossier / "commune.json").read_text(encoding="utf-8"))
    c = lire_commune(dossier / "donnees", lire_regles_commune(fiche["regles"]), fiche["institution"], fiche["employeur"])
    tetes = {p: getattr(c, p).tete for p in PARTIES} | {"conseil": c.tete}
    if tetes != fiche["tetes"]:
        raise Irregularite("Les données du boîtier ne sont pas celles qu'il annonce")
    return c, lire_regles_continuite(fiche["plan"])


def rappels(regles: ReglesContinuite, jour: date, boitier: date | None, essai: date | None) -> list[tuple[date, str]]:
    """When to make the next box and the next trial. `essai` is the day someone last started again from one."""
    return sorted(
        [
            (regles.fraicheur.fin(boitier) if boitier else jour, "Refaire le boîtier de continuité"),
            (regles.essai.fin(essai) if essai else jour, "Essayer de repartir du boîtier, sur une machine à part"),
        ]
    )
