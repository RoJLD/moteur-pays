"""Compare two versions of a text, amend one, and keep each argument attached to the passage it is about.

An amendment points at the version it was written for, by article and paragraph number. Those numbers keep their meaning
while other amendments are adopted, so nobody has to rewrite theirs. One whose target is gone falls, and says why.
"""

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from itertools import combinations

from modules.reglement import Irregularite

SUPPRIMER, REMPLACER, MOTS, INSERER = "supprimer", "remplacer", "remplacer_mots", "inserer"
SUPPRIMER_ARTICLE, REMPLACER_ARTICLE, INSERER_ARTICLE = "supprimer_article", "remplacer_article", "inserer_article"
# From the general to the particular, then what adds without removing
FORMES = (SUPPRIMER_ARTICLE, REMPLACER_ARTICLE, SUPPRIMER, REMPLACER, MOTS, INSERER, INSERER_ARTICLE)
SUR_ARTICLE = {SUPPRIMER_ARTICLE, REMPLACER_ARTICLE, INSERER_ARTICLE}
CRITERES = ("place", "forme", "ecart", "depot")


def empreinte(contenu) -> str:
    """A fingerprint of any plain data: the same content always gives the same one, whatever the machine."""
    return hashlib.sha256(json.dumps(contenu, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class Texte:
    titre: str
    articles: dict[str, tuple[str, ...]]  # number, such as "2 bis", to its paragraphs

    def __post_init__(self):
        for numero, alineas in self.articles.items():
            if not alineas or not all(a.strip() for a in alineas):
                raise ValueError(f"article {numero} is empty or has an empty paragraph")

    @property
    def empreinte(self) -> str:
        # Articles as a list: their order is part of the text.
        return empreinte([self.titre, [[n, list(a)] for n, a in self.articles.items()]])

    def en_markdown(self) -> str:
        return "\n\n".join([f"# {self.titre}"] + [p for n, a in self.articles.items() for p in (f"## Article {n}", *a)]) + "\n"


def lire_texte(markdown: str) -> Texte:
    """Read a title, then articles under `## Article <number>`, whose paragraphs are separated by an empty line."""
    titre, articles, courant = "", {}, None
    for bloc in re.split(r"\n\s*\n", markdown.strip()):
        ligne = " ".join(bloc.split())
        if m := re.fullmatch(r"## Article (.+)", ligne):
            courant = m[1]
            if courant in articles:
                raise ValueError(f"article {courant} appears twice")
            articles[courant] = []
        elif ligne.startswith("# ") and not titre and courant is None:
            titre = ligne[2:]
        elif ligne.startswith("#") or courant is None:
            raise ValueError(f"expected a title, then `## Article 1` and its paragraphs, found: {ligne[:60]}")
        else:
            articles[courant].append(ligne)
    if not titre or not articles:
        raise ValueError("a text needs a title and at least one article")
    return Texte(titre, {n: tuple(a) for n, a in articles.items()})


# --- Amendments


@dataclass(frozen=True)
class Operation:
    """One change. To insert, `alinea` or `article` names what comes just before, 0 or "" meaning at the very start."""

    type: str
    article: str
    alinea: int | None = None
    texte: tuple[str, ...] = ()  # new paragraphs; for `remplacer_mots`, the new words
    mots: str = ""  # words to replace, which must appear exactly once in the paragraph
    nouveau: str = ""  # number of the article inserted

    def __post_init__(self):
        object.__setattr__(self, "texte", tuple(self.texte))
        if self.type not in FORMES:
            raise ValueError(f"unknown change {self.type}, choose among {', '.join(FORMES)}")
        if (self.type in SUR_ARTICLE) != (self.alinea is None):
            raise ValueError(f"{self.type}: a paragraph number is {'not expected' if self.type in SUR_ARTICLE else 'needed'}")
        if self.type in (REMPLACER, INSERER, REMPLACER_ARTICLE, INSERER_ARTICLE) and not (
            self.texte and all(t.strip() for t in self.texte)
        ):
            raise ValueError(f"{self.type}: the new text is needed")
        if self.type == MOTS and (not self.mots or len(self.texte) > 1):
            raise ValueError(f"{MOTS}: give the words to replace and at most one string instead")
        if self.type == INSERER_ARTICLE and not self.nouveau:
            raise ValueError(f"{INSERER_ARTICLE}: the new article needs a number")


@dataclass(frozen=True)
class Amendement:
    numero: str
    auteur: str
    base: str  # fingerprint of the version it was written for
    operations: tuple[Operation, ...]
    expose: str = ""

    def __post_init__(self):
        object.__setattr__(self, "operations", tuple(self.operations))
        if not self.operations:
            raise ValueError(f"amendment {self.numero} changes nothing")


@dataclass(frozen=True)
class SousAmendement:
    """Changes words of an amendment before it is voted on. It cannot itself be amended."""

    numero: str
    auteur: str
    amendement: str
    mots: str
    texte: str


def sous_amender(amendement: Amendement, sous: SousAmendement) -> Amendement:
    if sous.amendement != amendement.numero:
        raise Irregularite(f"Le sous-amendement {sous.numero} porte sur l'amendement {sous.amendement}")
    lieux = [
        (i, j) for i, o in enumerate(amendement.operations) for j, t in enumerate(o.texte) for _ in range(t.count(sous.mots))
    ]
    if not sous.mots or len(lieux) != 1:
        raise Irregularite(
            f"Sous-amendement {sous.numero} : « {sous.mots} » figure {len(lieux)} fois dans l'amendement, une seule attendue"
        )
    i, j = lieux[0]
    o = amendement.operations[i]
    texte = tuple(t.replace(sous.mots, sous.texte) if k == j else t for k, t in enumerate(o.texte))
    operations = list(amendement.operations)
    operations[i] = Operation(o.type, o.article, o.alinea, texte, o.mots, o.nouveau)
    return Amendement(amendement.numero, amendement.auteur, amendement.base, tuple(operations), amendement.expose)


class _Tombe(Exception):
    pass


@dataclass
class _Chantier:
    """The text being amended. Each paragraph remembers its number in the starting version; an added one has none."""

    articles: list[tuple[str, list[tuple[int | None, str]]]]
    base: dict[str, tuple[str, ...]]

    @classmethod
    def ouvrir(cls, texte: Texte) -> "_Chantier":
        return cls([(n, list(enumerate(a, 1))) for n, a in texte.articles.items()], texte.articles)

    def copie(self) -> "_Chantier":
        return _Chantier([(n, list(a)) for n, a in self.articles], self.base)

    def _article(self, numero: str) -> int:
        for i, (n, _) in enumerate(self.articles):
            if n == numero:
                return i
        raise _Tombe(f"l'article {numero} n'existe plus" if numero in self.base else f"l'article {numero} n'existe pas")

    def _alinea(self, alineas, o: Operation) -> int:
        trouves = [i for i, (n, _) in enumerate(alineas) if n == o.alinea]
        if not trouves:
            deja = o.article in self.base and 1 <= o.alinea <= len(self.base[o.article])
            raise _Tombe(f"l'alinéa {o.alinea} de l'article {o.article} n'existe {'plus' if deja else 'pas'}")
        return trouves[-1]

    def appliquer(self, o: Operation) -> None:
        if o.type == INSERER_ARTICLE:
            if o.nouveau in self.base or any(n == o.nouveau for n, _ in self.articles):
                raise _Tombe(f"le numéro d'article {o.nouveau} est déjà pris")
            i = self._article(o.article) + 1 if o.article else 0
            while i < len(self.articles) and self.articles[i][0] not in self.base:
                i += 1  # after the articles already added at the same place
            self.articles.insert(i, (o.nouveau, [(None, t) for t in o.texte]))
            return
        i = self._article(o.article)
        alineas = self.articles[i][1]
        if o.type in (SUPPRIMER_ARTICLE, REMPLACER_ARTICLE):
            if alineas != list(enumerate(self.base.get(o.article, ()), 1)):
                raise _Tombe(f"l'article {o.article} a déjà été modifié")
            if o.type == SUPPRIMER_ARTICLE:
                del self.articles[i]
            else:
                alineas[:] = [(None, t) for t in o.texte]
        elif o.type == INSERER:
            j = self._alinea(alineas, o) + 1 if o.alinea else 0
            while j < len(alineas) and alineas[j][0] is None:
                j += 1
            alineas[j:j] = [(None, t) for t in o.texte]
        else:
            j = self._alinea(alineas, o)
            actuel = alineas[j][1]
            if o.type == MOTS:
                if (n := actuel.count(o.mots)) != 1:
                    raise _Tombe(
                        f"« {o.mots} » figure {n} fois à l'alinéa {o.alinea} de l'article {o.article}, une seule attendue"
                    )
                nouveau = " ".join(actuel.replace(o.mots, "".join(o.texte)).split())
                if not nouveau:
                    raise _Tombe(f"l'alinéa {o.alinea} de l'article {o.article} serait vide")
                alineas[j] = (o.alinea, nouveau)
            else:
                if actuel != self.base[o.article][o.alinea - 1]:
                    raise _Tombe(f"l'alinéa {o.alinea} de l'article {o.article} a déjà été modifié")
                # The last new paragraph keeps the number, so that an insertion planned after it still finds its place.
                alineas[j : j + 1] = [(None, t) for t in o.texte[:-1]] + [(o.alinea, t) for t in o.texte[-1:]]


@dataclass(frozen=True)
class Application:
    texte: Texte
    appliques: tuple[str, ...]
    tombes: dict[str, str] = field(default_factory=dict)  # amendment number to the reason it fell


def appliquer(texte: Texte, amendements: Sequence[Amendement]) -> Application:
    """Apply adopted amendments, in the order of their adoption. Each applies whole or falls whole."""
    chantier, appliques, tombes = _Chantier.ouvrir(texte), [], {}
    if len({a.numero for a in amendements}) != len(amendements):
        raise Irregularite("Deux amendements portent le même numéro")
    for a in amendements:
        if a.base != texte.empreinte:
            raise Irregularite(f"L'amendement {a.numero} a été écrit pour une autre version du texte")
        essai = chantier.copie()
        try:
            for o in a.operations:
                essai.appliquer(o)
            essai.articles = [(n, x) for n, x in essai.articles if x]  # an article left without paragraphs goes
            if not essai.articles:
                raise _Tombe("il ne resterait rien du texte")
        except _Tombe as raison:
            tombes[a.numero] = str(raison)
        else:
            chantier = essai
            appliques.append(a.numero)
    resultat = Texte(texte.titre, {n: tuple(t for _, t in x) for n, x in chantier.articles})
    return Application(resultat, tuple(appliques), tombes)


def ordre_de_discussion(
    texte: Texte, amendements: Sequence[Amendement], criteres: Sequence[str] = ("place", "forme", "ecart")
) -> list[Amendement]:
    """The order to discuss them in: place in the text, general before particular, furthest from the text first.

    The body chooses the criteria and their order. The order they were given in, that is of tabling, settles the rest.
    """
    if inconnus := set(criteres) - set(CRITERES):
        raise ValueError(f"unknown criterion: {', '.join(sorted(inconnus))}")
    places = {n: i for i, n in enumerate(texte.articles, 1)}

    def cle(rang: int, a: Amendement):
        def debut(o: Operation):
            apres = o.type == INSERER_ARTICLE
            return places.get(o.article, 0), apres, o.alinea or 0

        premiere = min(a.operations, key=lambda o: (debut(o), FORMES.index(o.type)))
        amende = appliquer(texte, [a]).texte
        ecart = -1 + SequenceMatcher(None, _mots(texte), _mots(amende), autojunk=False).ratio()
        valeurs = {"place": debut(premiere), "forme": FORMES.index(premiere.type), "ecart": ecart, "depot": rang}
        return [valeurs[c] for c in criteres] + [rang]

    return [a for _, a in sorted(((cle(i, a), a) for i, a in enumerate(amendements)), key=lambda x: x[0])]


def incompatibles(texte: Texte, amendements: Sequence[Amendement]) -> list[tuple[str, str]]:
    """The pairs where adopting one makes the other fall: they are best discussed together."""
    seuls = [a for a in amendements if appliquer(texte, [a]).appliques]
    return [(a.numero, b.numero) for a, b in combinations(seuls, 2) if appliquer(texte, [a, b]).tombes]


def _mots(texte: Texte) -> list[str]:
    return [m for n, a in texte.articles.items() for m in (f"## {n}", *" ¶ ".join(a).split())]


# --- Two versions side by side


@dataclass(frozen=True)
class Changement:
    article: str
    type: str  # one of the operation types
    alinea: int | None  # number in the earlier version; for an addition, the paragraph just before
    avant: tuple[str, ...]
    apres: tuple[str, ...]


def comparer(avant: Texte, apres: Texte) -> list[Changement]:
    """What changed from one version to the next, article by article, then paragraph by paragraph."""
    communs = [n for n in avant.articles if n in apres.articles]
    if communs != [n for n in apres.articles if n in avant.articles]:
        raise ValueError("articles were put in another order: renumber them first, then compare")
    changements = []
    for n in _fusion(list(avant.articles), list(apres.articles)):
        a, b = avant.articles.get(n, ()), apres.articles.get(n, ())
        if not b:
            changements.append(Changement(n, SUPPRIMER_ARTICLE, None, a, ()))
        elif not a:
            changements.append(Changement(n, INSERER_ARTICLE, None, (), b))
        else:
            for genre, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
                if genre == "insert":
                    changements.append(Changement(n, INSERER, i1, (), b[j1:j2]))
                elif genre == "delete":
                    changements += [Changement(n, SUPPRIMER, i + 1, (a[i],), ()) for i in range(i1, i2)]
                elif genre == "replace":
                    # Paired one to one; the last one takes what is left on either side.
                    paires = min(i2 - i1, j2 - j1)
                    for k in range(paires):
                        fin = j2 if k == paires - 1 else j1 + k + 1
                        changements.append(Changement(n, REMPLACER, i1 + k + 1, (a[i1 + k],), b[j1 + k : fin]))
                    changements += [Changement(n, SUPPRIMER, i + 1, (a[i],), ()) for i in range(i1 + paires, i2)]
    return changements


def _fusion(avant: list[str], apres: list[str]) -> list[str]:
    """Both lists of articles in one, each new article kept after the one it follows."""
    resultat = list(avant)
    for i, n in enumerate(apres):
        if n not in avant:
            resultat.insert(resultat.index(apres[i - 1]) + 1 if i else 0, n)
    return resultat


def amendement_depuis(numero: str, auteur: str, avant: Texte, apres: Texte, expose: str = "") -> Amendement:
    """The amendment that turns one version into the other, for someone who edits the text rather than writes changes."""
    if avant.titre != apres.titre:
        raise ValueError("an amendment cannot change the title")
    operations, precedent, ordre = [], "", list(apres.articles)
    for c in comparer(avant, apres):
        if c.type == INSERER_ARTICLE:
            # After the last article of the earlier version that stands before it; those added there keep their order.
            anciens = [n for n in ordre[: ordre.index(c.article)] if n in avant.articles]
            precedent = anciens[-1] if anciens else ""
            operations.append(Operation(INSERER_ARTICLE, precedent, None, c.apres, nouveau=c.article))
        else:
            operations.append(Operation(c.type, c.article, c.alinea, c.apres))
    return Amendement(numero, auteur, avant.empreinte, tuple(operations), expose)


def souligner(avant: str, apres: str) -> str:
    """One paragraph with what was removed in ~~strikethrough~~ and what was added in **bold**."""
    a, b, morceaux = avant.split(), apres.split(), []
    for genre, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if genre == "equal":
            morceaux.append(" ".join(a[i1:i2]))
        else:
            morceaux += [f"~~{' '.join(a[i1:i2])}~~"] * (i2 > i1) + [f"**{' '.join(b[j1:j2])}**"] * (j2 > j1)
    return " ".join(morceaux)


# --- Arguments


@dataclass(frozen=True)
class Argument:
    auteur: str
    sens: str  # pour, contre or question
    propos: str
    base: str  # fingerprint of the version it was written about
    article: str
    alinea: int

    def __post_init__(self):
        if self.sens not in ("pour", "contre", "question"):
            raise ValueError(f"unknown stance {self.sens}")


def situer(argument: Argument, base: Texte, courant: Texte) -> tuple[str, int | None]:
    """Where the passage argued about stands now: `intact`, `modifié` or `disparu`, with its present paragraph number."""
    if argument.base != base.empreinte:
        raise Irregularite("Cet argument porte sur une autre version du texte")
    if not 1 <= argument.alinea <= len(base.articles.get(argument.article, ())):
        raise Irregularite(f"L'alinéa {argument.alinea} de l'article {argument.article} n'existe pas dans cette version")
    a, b, i = base.articles[argument.article], courant.articles.get(argument.article, ()), argument.alinea - 1
    for genre, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if i1 <= i < i2 and genre == "equal":
            return "intact", j1 + i - i1 + 1
        if i1 <= i < i2 and genre == "replace":
            # The closest paragraph among the new ones, provided that half of it is still there.
            proches = [SequenceMatcher(None, a[i].split(), b[j].split(), autojunk=False).ratio() for j in range(j1, j2)]
            if max(proches) >= 0.5:
                return "modifié", j1 + proches.index(max(proches)) + 1
    return "disparu", None
