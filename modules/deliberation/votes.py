"""Turn ballots into a decision, under a rule given as data. No country, body or threshold is written here.

Four methods: `majorite` (for or against), `election` (one name, in rounds), `classement` (ranked options) and `consensus`
(objections). Counts are exact fractions. A tie that the rule does not settle is reported as a tie, never settled quietly.
"""

import hashlib
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from pathlib import Path

from modules.reglement import Irregularite, atteint, construire, lire_fiche, lire_part

ADOPTE, REJETE, A_REPRENDRE = "adopté", "rejeté", "à reprendre"
POUR, CONTRE, ABSTENTION = "pour", "contre", "abstention"
ACCORD, RESERVE, OBJECTION = "accord", "réserve", "objection"
BASES = ("exprimes", "votants", "presents", "membres")
DEPARTAGES = ("premiers_choix", "ordre", "tirage")


@dataclass(frozen=True)
class Resultat:
    issue: str | None  # adopted, rejected, to be reworked, or the option chosen; None when nothing is settled
    motif: str
    decompte: dict[str, int | str]
    ex_aequo: tuple[str, ...] = ()
    etapes: tuple[str, ...] = ()

    @property
    def adopte(self) -> bool:
        return self.issue == ADOPTE


# --- For or against


@dataclass(frozen=True)
class Condition:
    """The votes in favour must reach a share of a base. A country may require several at once, on different weights."""

    part: Fraction
    base: str = "exprimes"
    strict: bool = True  # more than the share, or at least the share
    poids: str | None = None  # None counts one vote each
    minorite_de_blocage: int = 0  # met anyway when fewer members than this do not vote in favour

    def __post_init__(self):
        object.__setattr__(self, "part", lire_part(self.part))
        if self.base not in BASES:
            raise ValueError(f"unknown base {self.base}, choose among {', '.join(BASES)}")


@dataclass(frozen=True)
class Majorite:
    nom: str
    source: str
    conditions: tuple[Condition, ...]
    voix_preponderante: bool = False  # on a tie, the chair's own vote decides, except in a secret ballot
    participation: Fraction | None = None  # share of the members who must take part, abstentions included
    participation_stricte: bool = True

    def __post_init__(self):
        lues = [c if isinstance(c, Condition) else construire(Condition, c, "conditions") for c in self.conditions]
        object.__setattr__(self, "conditions", tuple(lues))
        if not lues:
            raise ValueError("at least one condition is needed")
        if self.participation is not None:
            object.__setattr__(self, "participation", lire_part(self.participation))
        simple = len(lues) == 1 and lues[0] == Condition(Fraction(1, 2))
        if self.voix_preponderante and not simple:
            raise ValueError("a casting vote only makes sense with more than half of the votes cast")


def trancher(
    regle: Majorite,
    bulletins: Mapping[str, str],
    membres: Collection[str] | Mapping[str, Mapping[str, int]],
    presents: Collection[str] | None = None,
    president: str | None = None,
    secret: bool = False,
) -> Resultat:
    """Count the ballots. `membres` is everyone entitled to vote, with their weights if the rule uses any."""
    _verifier_votants(bulletins, membres, (POUR, CONTRE, ABSTENTION))
    presents = set(bulletins) if presents is None else set(presents)
    if absents := presents - set(membres):
        raise Irregularite(f"Présents sans être membres : {', '.join(sorted(absents))}")
    camps = {c: {v for v, choix in bulletins.items() if choix == c} for c in (POUR, CONTRE, ABSTENTION)}
    bases = {
        "exprimes": camps[POUR] | camps[CONTRE],
        "votants": set(bulletins),
        "presents": presents,
        "membres": set(membres),
    }
    decompte = {c: len(v) for c, v in camps.items()} | {"membres": len(membres)}
    if regle.participation is not None and not atteint(
        len(bulletins), regle.participation, len(membres), regle.participation_stricte
    ):
        return Resultat(REJETE, f"Participation insuffisante : {len(bulletins)} votants sur {len(membres)} membres", decompte)
    if not camps[POUR]:
        return Resultat(REJETE, "Aucune voix pour", decompte)

    etapes, remplies = [], True
    for c in regle.conditions:
        voix, total = (sum(_poids(membres, v, c.poids) for v in qui) for qui in (camps[POUR], bases[c.base]))
        remplie = atteint(voix, c.part, total, c.strict)
        texte = f"{voix} pour {total} {_nom_base(c)}, {'plus de' if c.strict else 'au moins'} {c.part} requis"
        if not remplie and len(membres) - len(camps[POUR]) < c.minorite_de_blocage:
            remplie, texte = True, texte + f", mais moins de {c.minorite_de_blocage} membres s'y opposent"
        etapes.append(f"{texte} : {'atteint' if remplie else 'non atteint'}")
        remplies &= remplie
    if len(camps[POUR]) == len(camps[CONTRE]) and regle.voix_preponderante:
        if not secret and president is not None and bulletins.get(president) in (POUR, CONTRE):
            issue = ADOPTE if bulletins[president] == POUR else REJETE
            return Resultat(
                issue, "Partage des voix, tranché par la voix prépondérante de la présidence", decompte, (), (*etapes,)
            )
        return Resultat(REJETE, "Partage des voix, sans voix prépondérante applicable", decompte, (), (*etapes,))
    motif = "Majorité requise atteinte" if remplies else "Majorité requise non atteinte"
    return Resultat(ADOPTE if remplies else REJETE, motif, decompte, (), tuple(etapes))


def _nom_base(c: Condition) -> str:
    base = {"exprimes": "exprimés", "votants": "votants", "presents": "présents", "membres": "membres"}[c.base]
    return base + (f" ({c.poids})" if c.poids else "")


def _poids(membres, votant: str, poids: str | None) -> int:
    if poids is None:
        return 1
    if not isinstance(membres, Mapping) or poids not in membres[votant]:
        raise ValueError(f"the rule needs the weight « {poids} » of {votant}")
    return membres[votant][poids]


def _verifier_votants(bulletins: Mapping[str, object], membres: Collection[str], choix: Sequence[str] | None = None) -> None:
    if intrus := set(bulletins) - set(membres):
        raise Irregularite(f"N'ont pas le droit de vote : {', '.join(sorted(intrus))}")
    if choix and (faux := {str(c) for c in bulletins.values()} - set(choix)):
        raise Irregularite(f"Bulletin inconnu : {', '.join(sorted(faux))}. Choix possibles : {', '.join(choix)}")


# --- Ties


@dataclass(frozen=True)
class Departage:
    """What the body supplies to settle a tie: an order set beforehand (age, seniority), or a public seed to draw lots.

    The seed must be one that nobody can choose once the ballots are known. Anyone can then redo the draw.
    """

    ordre: tuple[str, ...] = ()
    graine: str | None = None


SANS_APPORT = Departage()


def _departager(
    ex_aequo: Collection[str], criteres: Sequence[str], apport: Departage, premiers: Mapping[str, int], dernier: bool = False
) -> list[str]:
    """Narrow a tie down, criterion after criterion. With `dernier`, look for the one to drop rather than to keep."""
    reste = sorted(ex_aequo)
    for critere in criteres:
        if len(reste) == 1:
            break
        if critere == "premiers_choix":
            rang = {o: -premiers.get(o, 0) for o in reste}
        elif critere == "ordre":
            if manquants := set(reste) - set(apport.ordre):
                raise ValueError(f"the order that settles ties leaves out {', '.join(sorted(manquants))}")
            rang = {o: apport.ordre.index(o) for o in reste}
        else:
            if apport.graine is None:
                continue  # not drawn yet: the tie is reported
            rang = {o: hashlib.sha256(f"{apport.graine}\n{o}".encode()).hexdigest() for o in reste}
        choisi = (max if dernier else min)(rang.values())
        reste = [o for o in reste if rang[o] == choisi]
    return reste


def _lire_departage(criteres: Sequence[str]) -> tuple[str, ...]:
    if inconnus := set(criteres) - set(DEPARTAGES):
        raise ValueError(f"unknown way to settle a tie: {', '.join(sorted(inconnus))}")
    return tuple(criteres)


# --- One name, in rounds


@dataclass(frozen=True)
class Election:
    nom: str
    source: str
    tours: tuple[str, ...]  # "absolue" or "relative", one for each round
    departage: tuple[str, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "tours", tuple(self.tours))
        object.__setattr__(self, "departage", _lire_departage(self.departage))
        if "premiers_choix" in self.departage:
            raise ValueError("first choices cannot settle a tie between equal numbers of votes")
        if not self.tours or set(self.tours) - {"absolue", "relative"}:
            raise ValueError("each round is `absolue` or `relative`")


def elire(regle: Election, tour: int, bulletins: Sequence[str | None], apport: Departage = SANS_APPORT) -> Resultat:
    """Count one round. None is a blank ballot. An issue of None with a tie means it is not settled; without, a new round."""
    if not 1 <= tour <= len(regle.tours):
        raise Irregularite(f"Le tour {tour} n'est pas prévu : {len(regle.tours)} au plus")
    voix = Counter(b for b in bulletins if b is not None)
    exprimes = sum(voix.values())
    decompte = dict(sorted(voix.items(), key=lambda x: (-x[1], x[0]))) | {"blancs": len(bulletins) - exprimes}
    if not voix:
        return Resultat(None, "Aucun suffrage exprimé", decompte)
    tete = [o for o, n in voix.items() if n == max(voix.values())]
    if regle.tours[tour - 1] == "absolue":
        if 2 * voix[tete[0]] > exprimes:
            return Resultat(tete[0], f"Majorité absolue au tour {tour}", decompte)
        suite = "un nouveau tour est nécessaire" if tour < len(regle.tours) else "aucun autre tour n'est prévu"
        return Resultat(None, f"Pas de majorité absolue au tour {tour}, {suite}", decompte)
    return _conclure(tete, f"Majorité relative au tour {tour}", decompte, regle.departage, apport, {})


def _conclure(tete, motif, decompte, criteres, apport, premiers, etapes=()) -> Resultat:
    reste = _departager(tete, criteres, apport, premiers)
    if len(reste) > 1:
        return Resultat(None, "Égalité que la règle ne tranche pas", decompte, tuple(reste), tuple(etapes))
    if len(tete) > 1:
        motif += f", après départage entre {', '.join(sorted(tete))}"
    return Resultat(reste[0], motif, decompte, (), tuple(etapes))


# --- Ranked options


@dataclass(frozen=True)
class Classement:
    nom: str
    source: str
    calcul: str  # alternatif, condorcet or borda
    departage: tuple[str, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "departage", _lire_departage(self.departage))
        if self.calcul not in CALCULS:
            raise ValueError(f"unknown calculation {self.calcul}, choose among {', '.join(CALCULS)}")


def classer(
    regle: Classement, options: Collection[str], bulletins: Sequence[Sequence[str]], apport: Departage = SANS_APPORT
) -> Resultat:
    """Choose one option. A ballot lists options from best to worst; those it leaves out are all equal, below the others."""
    if not options or len(set(options)) != len(options):
        raise ValueError("options must be given, once each")
    for b in bulletins:
        if len(set(b)) != len(b) or set(b) - set(options):
            raise Irregularite(f"Bulletin nul : {', '.join(b)}. Chaque option existante se classe une seule fois")
    bulletins = [b for b in bulletins if b]
    if not bulletins:
        return Resultat(None, "Aucun suffrage exprimé", {})
    premiers = Counter(b[0] for b in bulletins)
    return CALCULS[regle.calcul](sorted(options), bulletins, premiers, regle.departage, apport)


def _alternatif(options, bulletins, premiers, criteres, apport) -> Resultat:
    """Drop the last option and pass its ballots on, until one has more than half of the ballots still in play."""
    en_lice, etapes = list(options), []
    while True:
        voix = Counter({o: 0 for o in en_lice})
        voix.update(next(o for o in b if o in en_lice) for b in bulletins if set(b) & set(en_lice))
        etapes.append(", ".join(f"{o} {n}" for o, n in sorted(voix.items(), key=lambda x: (-x[1], x[0]))))
        tete, n = max(voix.items(), key=lambda x: x[1])
        if 2 * n > sum(voix.values()):
            return Resultat(tete, f"Majorité absolue après {len(etapes)} dépouillement(s)", dict(voix), (), tuple(etapes))
        if len(set(voix.values())) == 1 and len(en_lice) <= 2:
            return _conclure(en_lice, "Report des voix", dict(voix), criteres, apport, premiers, etapes)
        # Options that nobody has left at the top can all go at once: none of them can change the order of the others.
        derniers = [o for o in en_lice if voix[o] == min(voix.values())]
        if min(voix.values()) > 0:
            derniers = _departager(derniers, criteres, apport, premiers, dernier=True)
            if len(derniers) > 1:
                motif = "Égalité pour l'élimination, que la règle ne tranche pas"
                return Resultat(None, motif, dict(voix), tuple(derniers), tuple(etapes))
        en_lice = [o for o in en_lice if o not in derniers]


def _condorcet(options, bulletins, premiers, criteres, apport) -> Resultat:
    """The option that beats each other one by one. Without any, Schulze's method compares the strongest chains of wins."""
    d = {(a, b): 0 for a in options for b in options if a != b}
    for bulletin in bulletins:
        rang = {o: i for i, o in enumerate(bulletin)}
        for a, b in d:
            d[a, b] += rang.get(a, len(options)) < rang.get(b, len(options))
    duels = {f"{a} / {b}": f"{d[a, b]} à {d[b, a]}" for a, b in combinations(options, 2)}
    for a in options:
        if all(d[a, b] > d[b, a] for b in options if b != a):
            return Resultat(a, "Bat chaque autre option en duel", duels)
    p = {k: n if n > d[k[::-1]] else 0 for k, n in d.items()}
    for i in options:
        for (a, b), force in p.items():
            if i not in (a, b):
                p[a, b] = max(force, min(p[a, i], p[i, b]))
    tete = [a for a in options if all(p[a, b] >= p[b, a] for b in options if b != a)]
    motif = "Aucune option ne bat toutes les autres ; plus forte chaîne de victoires (Schulze)"
    return _conclure(tete, motif, duels, criteres, apport, premiers)


def _borda(options, bulletins, premiers, criteres, apport) -> Resultat:
    """Points by rank. The options a ballot leaves out share its remaining points, so that every ballot weighs the same."""
    points = {o: Fraction(0) for o in options}
    for b in bulletins:
        for i, o in enumerate(b):
            points[o] += len(options) - 1 - i
        for o in set(options) - set(b):
            points[o] += Fraction(len(options) - len(b) - 1, 2)
    tete = [o for o in options if points[o] == max(points.values())]
    decompte = {o: str(n) for o, n in sorted(points.items(), key=lambda x: (-x[1], x[0]))}
    return _conclure(tete, "Plus grand nombre de points", decompte, criteres, apport, premiers)


CALCULS = {"alternatif": _alternatif, "condorcet": _condorcet, "borda": _borda}


# --- Consensus


@dataclass(frozen=True)
class Consensus:
    nom: str
    source: str
    objections_admises: int = 0
    objection_motivee: bool = True  # an objection without a reason only counts as a reservation
    accords: Fraction = Fraction(0)  # share of the members who must agree outright, reservations left out
    tours: int = 1  # after this many attempts, the proposal is dropped, or voted on if the body has planned it
    repli: str | None = None  # name of the rule file to vote with after the last attempt

    def __post_init__(self):
        object.__setattr__(self, "accords", lire_part(self.accords))
        if self.tours < 1 or self.objections_admises < 0:
            raise ValueError("at least one attempt, and no negative number of objections")


def rechercher_consensus(
    regle: Consensus, tour: int, avis: Mapping[str, str], membres: Collection[str], motifs: Mapping[str, str] | None = None
) -> Resultat:
    """Each member agrees, agrees with a reservation, objects or abstains. `motifs` holds the reasons for objecting."""
    _verifier_votants(avis, membres, (ACCORD, RESERVE, OBJECTION, ABSTENTION))
    if not 1 <= tour <= regle.tours:
        raise Irregularite(f"L'essai {tour} n'est pas prévu : {regle.tours} au plus")
    motifs = {v: m.strip() for v, m in (motifs or {}).items() if m.strip()}
    objections = sorted(v for v, a in avis.items() if a == OBJECTION)
    if regle.objection_motivee:
        objections = [v for v in objections if v in motifs]
    accords = sum(a == ACCORD for a in avis.values())
    decompte = {
        ACCORD: accords,
        RESERVE: sum(a in (RESERVE, OBJECTION) for a in avis.values()) - len(objections),
        OBJECTION: len(objections),
        ABSTENTION: sum(a == ABSTENTION for a in avis.values()),
        "membres": len(membres),
    }
    etapes = tuple(f"{v} : {motifs.get(v, 'sans motif')}" for v in objections)
    if not accords:
        obstacle = "Personne n'a donné son accord"
    elif len(objections) > regle.objections_admises:
        obstacle = f"{len(objections)} objection(s), {regle.objections_admises} admise(s)"
    elif accords < regle.accords * len(membres):
        obstacle = f"{accords} accords sur {len(membres)} membres, au moins {regle.accords} requis"
    else:
        return Resultat(ADOPTE, "Consensus", decompte, (), etapes)
    if tour < regle.tours:
        return Resultat(A_REPRENDRE, f"{obstacle}. Essai {tour} sur {regle.tours}", decompte, (), etapes)
    if regle.repli:
        return Resultat(None, f"{obstacle}. La règle prévoit un vote : {regle.repli}", decompte, (), etapes)
    return Resultat(REJETE, obstacle, decompte, (), etapes)


# --- Rule files

METHODES = {"majorite": Majorite, "election": Election, "classement": Classement, "consensus": Consensus}
Regle = Majorite | Election | Classement | Consensus


def lire_regle(chemin: Path) -> Regle:
    fiche = lire_fiche(chemin)
    methode = fiche.pop("methode", None)
    if methode not in METHODES:
        raise ValueError(f"{chemin.name}: unknown `methode`, choose among {', '.join(METHODES)}")
    return construire(METHODES[methode], fiche, chemin.name)
