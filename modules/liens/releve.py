"""Find what is not linked yet, by reading the code and the data themselves.

Each family of gaps is a function that returns `Manque`. Only the links between engines need a file written by hand,
`attendus.toml`, because no program can guess what an engine should receive; the code then says whether it does.
"""

import ast
import re
import tomllib
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from ecran.carte import MESURES, NIVEAUX
from modules.reformes.reforme import CORRESPONDANCES
from packs.format import Pack, lire_pack, pays

RACINE = Path(__file__).parents[2]
ATTENDUS = Path(__file__).with_name("attendus.toml")
RELIE, MANQUE = "relié", "à relier"
# What each page is built from: every page imports these files, directly or through one another.
PAGES = {
    "écrans": ("ecran/construire.py", "ecran/simulateur.py", "ecran/analyses.py"),
    "carte et atlas": ("ecran/carte.py", "ecran/niveau_monde.py", "ecran/panneaux.py", "ecran/atlas.py"),
}
GABARITS = {
    "index.html": "gabarit.html", "plans.html": "plans.html", "simulateur.html": "simulateur.html",
    "atlas.html": "gabarit_atlas.html", "carte.html": "gabarit_carte.html",
}  # fmt: skip
AVEUX = re.compile(r"\b(not here|not done|left out|leaves out|not covered|not modelled|not computed)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Manque:
    quoi: str
    detail: str = ""
    poids: int = 0  # 0 when nobody judged it
    effort: int = 0


@dataclass(frozen=True)
class Lien:
    lit: str
    de: tuple[str, ...]
    quoi: str
    pourquoi: str = ""
    poids: int = 0
    effort: int = 0
    preuve: tuple[str, str, str] | None = None


@dataclass(frozen=True)
class Attendus:
    outils: frozenset[str]
    moteurs: tuple[str, ...]
    liens: tuple[Lien, ...]


@cache
def lire_attendus(chemin: Path = ATTENDUS) -> Attendus:
    x = tomllib.loads(chemin.read_text(encoding="utf-8"))
    liens = []
    for li in x["liens"]:
        lien = Lien(**li | {"de": tuple(li["de"]), "preuve": tuple(li["preuve"]) if "preuve" in li else None})
        if lien.preuve is None and not (lien.pourquoi and lien.poids in (1, 2, 3) and lien.effort in (1, 2, 3)):
            raise ValueError(f"{lien.lit}, {lien.quoi}: a missing link needs pourquoi, and poids and effort from 1 to 3")
        if inconnus := {lien.lit, *lien.de} - set(x["moteurs"]):
            raise ValueError(f"{lien.quoi}: not an engine: {', '.join(sorted(inconnus))}")
        liens.append(lien)
    return Attendus(frozenset(x["outils"]), tuple(x["moteurs"]), tuple(liens))


@cache
def importations() -> dict[str, frozenset[tuple[str, str]]]:
    """{file: (module, name) imported}, for all the code but the tests."""
    lues = {}
    for dossier in ("modules", "ecran", "app", "packs"):
        for f in sorted((RACINE / dossier).rglob("*.py")):
            arbre = ast.walk(ast.parse(f.read_text(encoding="utf-8")))
            noms = {(n.module, a.name) for n in arbre if isinstance(n, ast.ImportFrom) and n.module for a in n.names}
            lues[f.relative_to(RACINE).as_posix()] = frozenset(noms)
    lanceur = ast.walk(ast.parse((RACINE / "lancer.py").read_text(encoding="utf-8")))
    lues["lancer.py"] = frozenset((n.module, a.name) for n in lanceur if isinstance(n, ast.ImportFrom) for a in n.names)
    return lues


@cache
def _niveau(code: str) -> dict:
    return NIVEAUX[code]()


def _dossier(nom: str) -> str:
    """`circuit` for modules.circuit.modele or modules/circuit/modele.py."""
    morceaux = re.split(r"[./]", nom)
    return morceaux[1] if morceaux[0] == "modules" and len(morceaux) > 1 else ""


def modules() -> list[str]:
    return sorted(d.parent.name for d in (RACINE / "modules").glob("*/__init__.py") if d.parent != ATTENDUS.parent)


# Engines


def fausses_preuves(attendus: Attendus) -> list[str]:
    lues = importations()
    return [
        f"{li.lit}, {li.quoi} : {li.preuve[0]} n'importe plus {li.preuve[2]} de {li.preuve[1]}"
        for li in attendus.liens
        if li.preuve and tuple(li.preuve[1:]) not in lues.get(li.preuve[0], ())
    ]


def non_decrits(attendus: Attendus) -> list[str]:
    """A result that one engine takes from another, and that no line of `attendus.toml` explains."""
    decrits = {(_dossier(li.preuve[0]), *li.preuve[1:]) for li in attendus.liens if li.preuve}
    return [
        f"{_dossier(f)} lit {nom} de {module} ({f})"
        for f, noms in importations().items()
        for module, nom in sorted(noms)
        if _dossier(f) in attendus.moteurs
        and _dossier(module) in attendus.moteurs
        and _dossier(f) != _dossier(module)
        and nom not in attendus.outils
        and (_dossier(f), module, nom) not in decrits
    ]


def moteurs() -> list[Manque]:
    manquants = [li for li in lire_attendus().liens if not li.preuve]
    manquants.sort(key=lambda li: (-li.poids, li.effort, li.lit))
    return [Manque(f"{li.lit} ← {' ou '.join(li.de)} : {li.quoi}", li.pourquoi, li.poids, li.effort) for li in manquants]


def leviers() -> list[Manque]:
    """Measures a plan can hold and a reform cannot, and taxes that the map's simulator does not know."""
    connus = tomllib.loads((RACINE / "hypotheses" / "leviers.toml").read_text(encoding="utf-8"))
    sortie = [
        Manque(f"Mesure « {x['nom']} » : lue par les plans, refusée dans une réforme")
        for code, x in connus.items()
        if code not in CORRESPONDANCES
    ]
    x = _niveau("public")
    noeuds, annee, hors = x["noeuds"], x["annees"][-1], Counter()
    for de, _, _, montant, *_ in x["flux"][annee]:
        lignee = [de]
        while parent := noeuds[lignee[-1]].get("parent"):
            lignee.append(parent)
        if noeuds[de]["colonne"] == 0 and de != "emprunt" and not set(lignee) & set(MESURES):
            hors[noeuds[lignee[-1]]["nom"]] += montant
    return sortie + [
        Manque(f"Recettes sans simulation sur la carte : {nom}", f"{m:.0f} Md€ en {annee}")
        for nom, m in hors.most_common()
        if m >= 1
    ]


# Pages


def _lecteurs() -> dict[str, set[str]]:
    """{module: the modules and pages that take a result from it}."""
    sortie: dict[str, set[str]] = defaultdict(set)
    outils = lire_attendus().outils
    for f, noms in importations().items():
        page = next((p for p, fichiers in PAGES.items() if f in fichiers), "app" if f.startswith("app/") else _dossier(f))
        for m, n in noms:
            if page and _dossier(m) not in ("", page) and n not in outils:
                sortie[_dossier(m)].add(page)
    return sortie


def pages() -> list[Manque]:
    lecteurs, visibles, sortie = _lecteurs(), {"app", *PAGES}, []
    montres = {m for m in modules() if lecteurs[m] & visibles}
    lances = {_dossier(m) for m, _ in importations()["lancer.py"]}
    for module in modules():
        if module not in montres:
            par = sorted(lecteurs[module] & montres)
            ou = "en ligne de commande" if module in lances else "dans son exemple"
            detail = f"il sert à {', '.join(par)}, qui en a une" if par else f"visible seulement {ou}"
            sortie.append(Manque(f"{module} : aucune page à lui", detail))
    textes = {page: (RACINE / "ecran" / g).read_text(encoding="utf-8") for page, g in GABARITS.items()}
    for page, texte in textes.items():
        if absentes := [autre for autre in GABARITS if autre != page and autre not in texte]:
            sortie.append(Manque(f"{page} : aucun lien vers {', '.join(absentes)}"))
    return sortie


def ecritures() -> list[Manque]:
    """Modules that write what they pay or collect in the shared ledger, when no engine and no screen reads them."""
    lecteurs, visibles = _lecteurs(), {*lire_attendus().moteurs, *PAGES}
    sortie = []
    for module in modules():
        textes = [f.read_text(encoding="utf-8") for f in (RACINE / "modules" / module).glob("*.py")]
        if any("-> list[Ecriture]" in t or "-> Jeu" in t for t in textes) and not (lecteurs[module] - {module}) & visibles:
            sortie.append(
                Manque(f"{module} : ses paiements ne rejoignent aucun compte national", "aucun moteur ni aucune carte ne les lit")
            )
    return sortie


def carte() -> list[Manque]:
    """Levels of the map that open nothing, or that nothing opens; then what the level itself says is not published."""
    niveaux = {c: _niveau(c) for c in NIVEAUX}
    ouvre: dict[str, set[str]] = defaultdict(set)
    for c, x in niveaux.items():
        fiches = [*x.get("noeuds", {}).values(), *(li for f in x.get("familles", {}).values() for li in f["lignes"])]
        ouvre[c] = {n["ouvre"][0] for n in fiches if isinstance(n.get("ouvre"), (list, tuple))} - {c}
    sortie = []
    for c, x in niveaux.items():
        if not ouvre[c]:
            sortie.append(Manque(f"« {x['titre']} » n'ouvre aucun autre niveau"))
        if not any(c in vers for de, vers in ouvre.items() if de != c):
            sortie.append(Manque(f"« {x['titre']} » ne s'ouvre depuis aucun autre niveau"))
    return sortie + [Manque(f"{x['titre']} : {a['nom']}", a["raison"]) for x in niveaux.values() for a in x.get("absents", [])]


# Institutions


def _cle(nom: str) -> str:
    sans_accent = unicodedata.normalize("NFD", nom.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", sans_accent)


def _sans_flux(pack: Pack) -> list[str]:
    payes = {bout for j in pack.jeux.values() for x in j.ecritures for bout in (x.de, x.vers)}
    return [c for c in pack.institutions.acteurs if c not in payes]


def institutions() -> list[Manque]:
    sortie = []
    for code in pays():
        pack = lire_pack(RACINE / "packs" / code)
        inst = pack.institutions
        if not inst.acteurs:
            sortie.append(Manque(f"{pack.nom} : aucune institution décrite"))
            continue
        vides, total = _sans_flux(pack), len(inst.acteurs)
        roles = {x.acteur for x in inst.attributions}
        par_nature = Counter(inst.natures[inst.acteurs[c].nature].nom for c in vides)
        sortie.append(
            Manque(
                f"{pack.nom} : {len(vides)} institutions sur {total} sans aucun flux d'argent",
                ", ".join(f"{n} {nom}" for nom, n in par_nature.most_common()),
            )
        )
        sortie.append(
            Manque(f"{pack.nom} : {sum(c not in roles for c in inst.acteurs)} institutions sur {total} sans compétence")
        )
        sortie.append(Manque(f"{pack.nom} : {len(inst.lacunes())} entrées sans date de début ou sans source"))
    return sortie + _sans_flux_mais_sur_la_carte()


def _sans_flux_mais_sur_la_carte() -> list[Manque]:
    """French institutions that have an account on the map and none in the atlas."""
    pack = lire_pack(RACINE / "packs" / "fr")
    fiches = {_cle(m[1]) for f in _niveau("service")["familles"].values() for m in f["membres"]}
    noms = [a.nom for c in _sans_flux(pack) if _cle((a := pack.institutions.acteurs[c]).nom) in fiches]
    return [
        Manque(f"France : {len(noms)} institutions vides dans l'atlas ont pourtant des comptes sur la carte", ", ".join(noms))
    ]


# Countries


def tableau_des_pays() -> dict[str, list[str]]:
    """{what a pack can hold: the countries that hold it}, for what at least one country holds."""
    tableau: dict[str, set[str]] = defaultdict(set)
    for code in pays():
        for x in (RACINE / "packs" / code).iterdir():
            if (x.is_dir() or x.suffix == ".toml") and not x.name.startswith(("_", ".")):
                tableau[x.stem].add(code)
        prefixe = {f.parent.name for f in (RACINE / "regles").rglob(f"{code}*.toml") if re.match(rf"{code}[-.]", f.name)}
        for famille in prefixe:
            tableau[f"regles/{famille}"].add(code)
    return {k: sorted(v) for k, v in sorted(tableau.items(), key=lambda x: (-len(x[1]), x[0]))}


def par_pays() -> list[Manque]:
    tableau, tous = tableau_des_pays(), pays()
    partages = {k: v for k, v in tableau.items() if 1 < len(v) < len(tous)}
    sortie = [Manque(f"{k} : manque pour {', '.join(c for c in tous if c not in v)}") for k, v in partages.items()]
    seuls = defaultdict(list)
    for k, v in tableau.items():
        if len(v) == 1:
            seuls[v[0]].append(k)
    return sortie + [Manque(f"{len(v)} descriptions n'existent que pour {c}", ", ".join(v)) for c, v in seuls.items()]


# What the documentation already admits


def aveux() -> list[Manque]:
    """The limits written in the READMEs, in their own words: the sentence, or the list that it announces."""
    sortie = []
    for f in sorted((RACINE / "modules").rglob("README.md")):
        if f.parent == ATTENDUS.parent:
            continue
        ou = f.parent.relative_to(RACINE).as_posix()
        blocs = [" ".join(b.split()) for b in re.split(r"\n\s*\n|\n(?=\s*[-|] )", f.read_text(encoding="utf-8"))]
        for i, bloc in enumerate(blocs):
            phrases = [p for p in re.split(r"(?<=[.!?]) (?=[A-Z`*])", bloc.removeprefix("- ")) if AVEUX.search(p)]
            if phrases and phrases[-1].endswith(":"):
                for suite in blocs[i + 1 :]:
                    if not suite.startswith("- "):
                        break
                    sortie.append(Manque(f"{ou} : {suite.removeprefix('- ')}"))
                phrases.pop()
            sortie += [Manque(f"{ou} : {p}") for p in phrases]
    return sortie


FAMILLES: dict[str, tuple[str, Callable[[], Iterable[Manque]]]] = {
    "moteurs": ("Un moteur devrait recevoir le résultat d'un autre", moteurs),
    "leviers": ("Des mesures et des impôts que rien ne simule", leviers),
    "pages": ("Des calculs et des pages que l'on n'atteint pas", pages),
    "carte": ("Des niveaux de la carte sans passage, et ce que les sources ne publient pas", carte),
    "ecritures": ("Des paiements suivis un par un, jamais rapprochés des comptes du pays", ecritures),
    "institutions": ("Des institutions sans argent, sans rôle ou sans date", institutions),
    "pays": ("Ce qu'un pays a et que les autres n'ont pas", par_pays),
    "aveux": ("Les limites déjà écrites dans la documentation, en anglais", aveux),
}
