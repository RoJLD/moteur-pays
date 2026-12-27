"""The public data an assistant can search, read and calculate with: the files of this repository, and the engine itself.

Whatever is put in these folders counts as public.
"""

import os
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass
from functools import cache
from math import log

from modules.assistants.acces import PUBLIC, Lecture, Source
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite

DOSSIERS = ("hypotheses", "modules", "packs", "parametres", "plans", "reformes", "regles", "scenarios", "traites")
GENRES = {".md", ".toml", ".csv", ".json"}
LIGNES_MAX, SIGNES_MAX, LIGNE_MAX = 200, 12_000, 400
TROUVES = 10
AUTOUR = 3  # lines shown around what is found
CALCUL_MAX = 180  # seconds

# The commands of lancer.py that only calculate and print
COMMANDES = {
    "pays": "dette publique des pays, côte à côte",
    "controles": "les quatre contrôles du moteur ; option : code du pays",
    "plans": "plans de redressement de la France selon sept écoles",
    "modeles": "mêmes chocs que Mésange et ThreeME",
    "circuit": "effet d'une mesure sur l'activité, l'emploi, les prix, la dette ; options : tva=-0.5 prestations=0.5, ou reactions",
    "menages": "gagnants et perdants parmi 40 types de ménages ; options : tva=-0.5 prestations:modestes=0.5",
    "dsge": "les mêmes mesures quand ménages et entreprises anticipent",
    "equilibre": "branches qui grandissent ou reculent ; option : carbone=100",
    "territoires": "départements gagnants et perdants ; options : carbone=100 rendu",
    "branches": "38 branches, qui dépend de qui ; options : un code de branche, importations, carbone",
    "monde": "pays reliés par le commerce",
    "prospective": "la France en 2070 ; options : climat=transition productivite=ia",
    "generations": "retraites, santé et dette jusqu'en 2070",
    "cas-types": "impôts et prestations de ménages types ; option : un code de ménage ou un fichier de reformes/regles",
    "reforme": "coût, gagnants, activité et dette d'une réforme ; option : un fichier de reformes",
    "cout": "ce que coûtent de nouvelles règles ; option : un fichier de reformes/regles",
    "pauvrete": "pauvreté et inégalités ; option : un fichier de reformes/regles",
    "droit": "les démarches dont le droit se calcule",
    "regalien": "défense, police, justice : qui paie, ce que coûte une cible",
    "evaluation": "ce qu'une réforme promettait, et ce qu'on a observé",
    "organisations": "qui décide à l'ONU, au FMI, dans l'UE, à l'OTAN, à l'OMC",
    "traites": "qui a promis quoi, et qui tient parole",
    "faillites": "quel choc fait faillir des entreprises (une minute)",
}
OPTION = re.compile(r"[A-Za-z0-9_]+([:-][A-Za-z0-9_]+)*(=(-?\d+(\.\d+)?|[a-z0-9_]+))?")


@cache
def sources_publiques() -> dict[str, Source]:
    chemins = [*RACINE.glob("*.md"), *(x for d in DOSSIERS for x in (RACINE / d).rglob("*"))]
    return {
        code: Source(code, PUBLIC, x)
        for x in sorted(chemins)
        if x.suffix in GENRES and x.is_file() and not x.is_symlink()
        for code in [x.relative_to(RACINE).as_posix()]
    }


def simplifier(texte: str) -> str:
    """Lower case, without accents. One character stays one character, so that places keep their meaning."""
    return "".join(unicodedata.normalize("NFD", c)[0] for c in texte.lower())


@cache
def _simple(code: str) -> str:
    return simplifier(sources_publiques()[code].texte)


@dataclass(frozen=True)
class Trouvaille:
    source: str
    ligne: int
    extrait: str


def chercher(demande: str) -> list[Trouvaille]:
    """The passages that hold the most of these words, the rare ones first. No model is needed."""
    mots = {m[:-1] if len(m) > 4 and m[-1] in "sx" else m for m in re.findall(r"\w{2,}", simplifier(demande))}
    if not mots:
        return []
    motif = re.compile(rf"\b({'|'.join(sorted(mots, key=len, reverse=True))})")  # the start of a word: `taxe` finds `taxes`
    noms = {code: set(motif.findall(simplifier(code))) for code in sources_publiques()}
    dans = {code: noms[code] | set(motif.findall(_simple(code))) for code in noms}
    poids = {m: log(1.05 * len(dans) / n) for m in mots if (n := sum(m in x for x in dans.values()))}
    notes = []
    for code, presents in dans.items():
        if not presents:
            continue
        vus = {i: x for i, ligne in enumerate(_simple(code).split("\n")) if (x := set(motif.findall(ligne)))}

        def note(i: int, vus=vus) -> float:
            return sum(poids[m] for m in set().union(*(vus.get(j, ()) for j in range(i, i + AUTOUR))))

        i = max(vus, key=note, default=0)
        total = note(i) + sum(poids[m] for m in noms[code]) / 2 + sum(poids[m] for m in presents) / 4
        # A table repeats its words on every line: a text that explains them is worth more.
        notes.append((total * (0.6 if code.endswith((".csv", ".json")) else 1), code, i))
    trouves = []
    for _, code, i in sorted(notes, key=lambda x: (-x[0], x[1]))[:TROUVES]:
        debut = max(0, i - 1)
        lignes = sources_publiques()[code].texte.split("\n")[debut : i + AUTOUR + 1]
        trouves.append(Trouvaille(code, debut + 1, "\n".join(x[:LIGNE_MAX] for x in lignes)))
    return trouves


def lire(lecture: Lecture, code: str, ligne: int = 1) -> str:
    """Part of a public file, from a line."""
    if (source := sources_publiques().get(code)) is None:
        raise Irregularite(f"Aucune source publique ne s'appelle {code}. Cherchez-la d'abord")
    lignes = source.texte.split("\n")
    if not 1 <= ligne <= len(lignes):
        raise Irregularite(f"{code} a {len(lignes)} lignes")
    page, taille = [], 0
    for x in lignes[ligne - 1 : ligne - 1 + LIGNES_MAX]:
        x = x[:SIGNES_MAX]
        if page and taille + len(x) > SIGNES_MAX:
            break
        page.append(x)
        taille += len(x) + 1
    fin = ligne + len(page) - 1
    suite = f"\n[lignes {ligne} à {fin} sur {len(lignes)}]" if len(page) < len(lignes) else ""
    return lecture.ouvrir(source, "\n".join(page)) + suite


def calculer(lecture: Lecture, commande: str, options: list[str]) -> str:
    """Run the engine. Only what prints a result, with figures, codes or public files as options."""
    if commande not in COMMANDES:
        raise Irregularite(f"Calcul inconnu : {commande}. Au choix : {', '.join(COMMANDES)}")
    for x in options:
        if x not in sources_publiques() and not OPTION.fullmatch(x):
            raise Irregularite(f"Option refusée : {x}")
    lecture.exiger(PUBLIC)
    try:
        r = subprocess.run(
            [sys.executable, "lancer.py", commande, *options],
            cwd=RACINE, check=False, capture_output=True, text=True, encoding="utf-8", timeout=CALCUL_MAX,
            env={"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"} | _systeme(),
        )  # fmt: skip
    except subprocess.TimeoutExpired as e:
        raise Irregularite("Ce calcul est trop long") from e
    if not r.stdout.strip():
        raise Irregularite(f"Ce calcul n'a rien donné : {(r.stderr.strip().splitlines() or ['sans message'])[-1][:300]}")
    return lecture.noter(" ".join(["calcul", commande, *options]), r.stdout[:SIGNES_MAX])


def _systeme() -> dict[str, str]:
    """What Python needs to start on Windows, and nothing of the keys the environment may hold."""
    return {k: os.environ[k] for k in ("SYSTEMROOT", "PATH", "TEMP", "TMP") if k in os.environ}
