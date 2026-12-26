"""From a text to the rule a computer applies: find where the text says each figure of the code, and what it says that is not coded.

A text and its code are written by different hands, and an amendment changes one without the other. Here every figure changed in
the code must be written in the text, and every rate or amount of the text that no rule takes up is pointed out. The match is on
figures and their unit only: whether the right rule was changed remains for a person to read.
"""

import re
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from modules.deliberation.textes import Texte
from modules.reglement import Irregularite
from modules.regles.legislation import Legislation

PARAMETRES, BAREMES = "parametres", "baremes"
CHANGEMENTS_MAX = 40
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
ESPACES = "[ \u00a0\u202f]"
NOMBRE = re.compile(
    rf"(?<![\w.,])(\d{{1,3}}(?:{ESPACES}\d{{3}})+|\d+)(?:[.,](\d+))?(?:{ESPACES}?(%|€|pour{ESPACES}cent\b|euros?\b))?(?!\w)",
    re.IGNORECASE,
)
DATE = re.compile(rf"\b(\d{{1,2}})(?:er)?{ESPACES}({'|'.join(MOIS)}){ESPACES}(\d{{4}})\b", re.IGNORECASE)


@dataclass(frozen=True)
class Changement:
    """One figure or one scale, before and after."""

    genre: str
    code: str
    nom: str
    unite: str | None
    avant: float | tuple[tuple[float, float], ...]
    apres: float | tuple[tuple[float, float], ...]

    def nouveaux(self) -> list[tuple[Decimal, str]]:
        """The figures that change, as a text would write them: a rate in %, an amount in euros."""
        if self.genre == PARAMETRES:
            x = _exact(self.apres)
            return [(100 * x, "%") if self.unite == "part" else (x, "€" if self.unite == "€" else "")]
        anciens = dict(self.avant) if len(self.avant) == len(self.apres) else {}
        chiffres = []
        for i, (seuil, taux) in enumerate(self.apres):
            memes = self.avant[i] if anciens else (None, None)
            chiffres += [(_exact(seuil), "€")] * (seuil != memes[0] and seuil > 0)
            chiffres += [(100 * _exact(taux), "%")] * (taux != memes[1] and (taux > 0 or bool(anciens)))
        return chiffres


def _exact(x: float) -> Decimal:
    return Decimal(repr(round(x, 10))).normalize()


@dataclass(frozen=True)
class Lien:
    """Where the text says a figure: (article, paragraph), or nothing."""

    chiffre: Decimal
    unite: str
    lieu: tuple[str, int] | None


@dataclass(frozen=True)
class Concordance:
    liens: tuple[tuple[Changement, tuple[Lien, ...]], ...]
    non_codes: tuple[tuple[str, int, str], ...]  # (article, paragraph, figure) that no rule takes up

    @property
    def complete(self) -> bool:
        """Every figure of the code is in the text."""
        return all(x.lieu for _, liens in self.liens for x in liens)


def lire_changements(texte: str, loi: Legislation, jour: date) -> list[Changement]:
    """The figures that a rule file changes, against the law of that day. New formulas are refused: only figures are read."""
    try:
        fiche = tomllib.loads(texte)
    except tomllib.TOMLDecodeError as e:
        raise Irregularite(f"Le fichier des règles n'est pas lisible : {e}") from e
    if set(fiche) - {PARAMETRES, BAREMES, "nom", "raison"}:
        raise Irregularite(
            "Ce fichier crée ou réécrit des règles. Seuls les chiffres et les barèmes de la loi peuvent changer ici"
        )
    sortie = []
    for genre, cle in ((PARAMETRES, "valeur"), (BAREMES, "tranches")):
        for code, champs in fiche.get(genre, {}).items():
            connu = getattr(loi, genre).get(code)
            versions = champs.get("versions") if isinstance(champs, dict) else None
            if connu is None or not isinstance(versions, list) or len(versions) != 1 or cle not in versions[0]:
                raise Irregularite(f"Règle inconnue ou mal écrite : {code}")
            avant, apres = connu.au(jour).contenu, versions[0][cle]
            try:
                apres = float(apres) if genre == PARAMETRES else tuple((float(s), float(t)) for s, t in apres)
            except (TypeError, ValueError) as e:
                raise Irregularite(f"Ce qui remplace « {connu.nom} » n'est pas lisible") from e
            nombres = [apres] if genre == PARAMETRES else [x for t in apres for x in t]
            if not nombres or not all(0 <= x < 1e9 for x in nombres):
                raise Irregularite(f"Ce qui remplace « {connu.nom} » sort de ce qui a un sens")
            if apres != avant:
                sortie.append(Changement(genre, code, connu.nom, connu.unite, avant, apres))
    if len(sortie) > CHANGEMENTS_MAX:
        raise Irregularite(f"Une réforme change au plus {CHANGEMENTS_MAX} chiffres")
    return sortie


def _chiffres(alinea: str) -> list[tuple[Decimal, str]]:
    trouves = []
    for m in NOMBRE.finditer(DATE.sub(" ", alinea)):
        unite = (m[3] or "").lower()
        unite = "%" if unite.startswith(("%", "pour")) else "€" if unite else ""
        trouves.append((Decimal(re.sub(ESPACES, "", m[1]) + (f".{m[2]}" if m[2] else "")).normalize(), unite))
    return trouves


def confronter(changements: Sequence[Changement], texte: Texte) -> Concordance:
    ecrits = [
        (article, i, x, u)
        for article, alineas in texte.articles.items()
        for i, a in enumerate(alineas, 1)
        for x, u in _chiffres(a)
    ]
    pris, liens = set(), []
    for c in changements:
        siens = []
        for x, unite in c.nouveaux():
            # An amount may be written without its unit, as in a table, but never with another one. A rate needs its %.
            ici = [(a, i, y, u) for a, i, y, u in ecrits if y == x and (u == unite or (u == "" and unite != "%"))]
            pris.update(ici)
            siens.append(Lien(x, unite, (ici[0][0], ici[0][1]) if ici else None))
        liens.append((c, tuple(siens)))
    restes = [(a, i, ecrire(x, u)) for a, i, x, u in ecrits if u and (a, i, x, u) not in pris]
    return Concordance(tuple(liens), tuple(dict.fromkeys(restes)))


def ecrire(x: Decimal, unite: str) -> str:
    entier, _, decimales = f"{x:f}".partition(".")
    entier = f"{int(entier):,}".replace(",", "\u202f")
    return entier + (f",{decimales}" if decimales else "") + (f"\u00a0{unite}" if unite else "")


def date_ecrite(texte: Texte, article: str) -> date | None:
    """The only date written in an article, if there is just one."""
    trouvees = {(int(m[3]), MOIS.index(m[2].lower()) + 1, int(m[1])) for a in texte.articles[article] for m in DATE.finditer(a)}
    try:
        return date(*trouvees.pop()) if len(trouvees) == 1 else None
    except ValueError:
        return None


def en_toml(nom: str, changements: Sequence[Changement], jour: date, source: str) -> str:
    """The rule file as `modules/regles` reads it."""
    return _toml(nom, [(c, jour, source) for c in changements])


def coder(texte: Texte, numero: str, changements: Sequence[Changement], en_vigueur: date) -> str:
    """The coded version of an act in force: each rule cites the paragraph that sets it, and starts on the date it gives."""
    concordance = confronter(changements, texte)
    if not concordance.complete:
        raise Irregularite("La règle codée contient des chiffres que le texte ne dit pas")
    lignes = []
    for c, liens in concordance.liens:
        lieux = list(dict.fromkeys(x.lieu for x in liens))
        debut = max(date_ecrite(texte, lieux[0][0]) or en_vigueur, en_vigueur) if lieux else en_vigueur
        source = ", ".join([numero, *(f"article {a}, alinéa {i}" for a, i in lieux)])
        lignes.append((c, debut, source))
    return _toml(f"{numero}, {texte.titre}", lignes)


def _toml(nom: str, lignes) -> str:
    def chaine(x: str) -> str:
        echappe = x.replace("\\", "\\\\").replace('"', '\\"')
        return '"' + "".join(k if k.isprintable() else " " for k in echappe) + '"'

    blocs = [f"nom = {chaine(nom)}"]
    for c, debut, source in lignes:
        valeur = f"valeur = {c.apres!r}" if c.genre == PARAMETRES else f"tranches = {[list(t) for t in c.apres]!r}"
        blocs.append(f"[[{c.genre}.{c.code}.versions]]\ndebut = {debut}\n{valeur}\nsource = {chaine(source)}")
    return "\n\n".join(blocs) + "\n"
