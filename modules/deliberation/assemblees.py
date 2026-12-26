"""Hold a meeting that counts: notice, agenda, proxies, quorum, votes, and the minutes that come out of it.

A sitting refuses what the rules of the body forbid at the moment it is tried, and says why. Votes are counted by `votes`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from fractions import Fraction
from pathlib import Path

from modules.deliberation.textes import empreinte
from modules.deliberation.votes import (
    SANS_APPORT,
    Classement,
    Consensus,
    Departage,
    Election,
    Majorite,
    Regle,
    Resultat,
    classer,
    elire,
    rechercher_consensus,
    trancher,
)
from modules.reglement import Delai, Irregularite, atteint, construire, lire_delai, lire_fiche, lire_part

URGENCE = "urgence"


@dataclass(frozen=True)
class Assemblee:
    """The rules of one body."""

    nom: str
    source: str
    convocation: Delai  # between the notice and the sitting
    urgence: Delai | None = None  # shorter notice; None when the body has no such procedure
    urgence_ratifiee: bool = True  # the sitting must first accept the urgency
    quorum: Fraction = Fraction(0)  # share of the members
    quorum_strict: bool = True
    quorum_representes: bool = False  # whether members present by proxy count
    seconde_convocation: int | None = None  # days before a new sitting that needs no quorum; None when there is none
    pouvoirs: int = 0  # proxies one member may hold
    hors_ordre_du_jour: bool = False  # whether a point can be added during the sitting

    def __post_init__(self):
        for champ in ("convocation", "urgence"):
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, lire_delai(valeur, champ))
        object.__setattr__(self, "quorum", lire_part(self.quorum))

    def requis(self, membres: int) -> int:
        """The smallest number of members that makes the quorum."""
        return next(n for n in range(membres + 1) if atteint(n, self.quorum, membres, self.quorum_strict and self.quorum > 0))


def lire_assemblee(chemin: Path) -> Assemblee:
    return construire(Assemblee, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Point:
    """One item of the agenda. `regle` is the way to decide on it; an item without one is only discussed."""

    code: str
    objet: str
    regle: Regle | None = None
    secret: bool = False
    texte: str | None = None  # fingerprint of the text put to the vote
    options: tuple[str, ...] = ()  # for a ranking


@dataclass(frozen=True)
class Convocation:
    institution: str  # "<country>/<code>", as in the model of institutions
    organe: str
    seance: date
    envoyee: date
    points: tuple[Point, ...]
    urgence: str | None = None  # why the notice is short
    apres_defaut_de_quorum: date | None = None  # day of the sitting that lacked a quorum

    def __post_init__(self):
        object.__setattr__(self, "points", tuple(self.points))
        codes = [p.code for p in self.points]
        if not codes:
            raise Irregularite("L'ordre du jour est vide")
        if len(set(codes)) != len(codes) or URGENCE in codes:
            raise ValueError(f"agenda codes must differ from one another and from « {URGENCE} »")


@dataclass
class _Issue:
    point: Point
    resultat: Resultat | None = None
    votes: list[dict] = field(default_factory=list)


class Seance:
    def __init__(
        self,
        regles: Assemblee,
        convocation: Convocation,
        membres: Sequence[str] | Mapping[str, Mapping[str, int]],
        president: str,
        secretaire: str | None = None,
    ):
        if president not in membres:
            raise Irregularite(f"{president} préside sans être membre")
        self.regles, self.convocation, self.membres = regles, convocation, membres
        self.president, self.secretaire = president, secretaire
        self.presents: set[str] = set()
        self.pouvoirs: dict[str, str] = {}  # absent member to the one who votes for them
        self.journal: list[str] = []
        self.issues = {p.code: _Issue(p) for p in convocation.points}
        self.levee = False
        self._verifier_convocation()

    # --- Notice

    def _verifier_convocation(self) -> None:
        c, r = self.convocation, self.regles
        delai = r.convocation
        if c.urgence is not None:
            if r.urgence is None:
                raise Irregularite("Les règles de cette assemblée ne prévoient pas de convocation en urgence")
            if not c.urgence.strip():
                raise Irregularite("Une convocation en urgence doit dire pourquoi")
            delai = r.urgence
        limite = delai.au_plus_tard(c.seance)
        if c.envoyee > limite:
            raise Irregularite(
                f"Convocation envoyée le {_jour(c.envoyee)}, trop tard pour le {_jour(c.seance)} : au plus tard le {_jour(limite)}"
            )
        if c.apres_defaut_de_quorum is not None:
            if r.seconde_convocation is None:
                raise Irregularite("Les règles de cette assemblée ne prévoient pas de seconde convocation sans quorum")
            if (c.seance - c.apres_defaut_de_quorum).days < r.seconde_convocation:
                raise Irregularite(f"La seconde séance se tient au moins {r.seconde_convocation} jours après la première")

    # --- Who is there

    def _ouverte(self) -> None:
        if self.levee:
            raise Irregularite("La séance est levée")

    def _membre(self, *noms: str) -> None:
        if inconnus := set(noms) - set(self.membres):
            raise Irregularite(f"Ne sont pas membres : {', '.join(sorted(inconnus))}")

    def arriver(self, *noms: str) -> None:
        self._ouverte()
        self._membre(*noms)
        for nom in sorted(set(noms) - self.presents):
            self.presents.add(nom)
            if self.pouvoirs.pop(nom, None):
                self.journal.append(f"{nom} arrive, son pouvoir prend fin")
            elif self._commencee():
                self.journal.append(f"{nom} arrive")

    def partir(self, nom: str) -> None:
        """Leave the sitting. The proxies this member held lapse, since nobody is there to use them."""
        self._ouverte()
        if nom not in self.presents:
            raise Irregularite(f"{nom} n'est pas présent")
        self.presents.discard(nom)
        self.journal.append(f"{nom} quitte la séance")
        for absent in sorted(a for a, porteur in self.pouvoirs.items() if porteur == nom):
            del self.pouvoirs[absent]
            self.journal.append(f"Le pouvoir de {absent} à {nom} prend fin")

    def donner_pouvoir(self, absent: str, porteur: str) -> None:
        self._ouverte()
        self._membre(absent, porteur)
        if absent in self.presents:
            raise Irregularite(f"{absent} est présent et vote en personne")
        if porteur not in self.presents:
            raise Irregularite(f"{porteur} est absent et ne peut pas porter de pouvoir")
        if absent in self.pouvoirs:
            raise Irregularite(f"{absent} a déjà donné pouvoir à {self.pouvoirs[absent]}")
        if sum(p == porteur for p in self.pouvoirs.values()) >= self.regles.pouvoirs:
            raise Irregularite(f"{porteur} ne peut pas porter plus de {self.regles.pouvoirs} pouvoir(s)")
        self.pouvoirs[absent] = porteur

    def presider(self, nom: str) -> None:
        """Hand the chair over, and the casting vote with it."""
        self._ouverte()
        if nom not in self.presents:
            raise Irregularite(f"{nom} n'est pas présent et ne peut pas présider")
        self.president = nom
        self.journal.append(f"{nom} prend la présidence")

    def _dans_l_ordre(self, noms) -> list[str]:
        """In the order of the list of members, which the body chooses."""
        return [m for m in self.membres if m in noms]

    def quorum(self, deports: Sequence[str] = ()) -> tuple[int, int]:
        """Members counted and members required. Someone who withdraws from an item is not counted for it."""
        comptes = self.presents | (set(self.pouvoirs) if self.regles.quorum_representes else set())
        requis = 0 if self.convocation.apres_defaut_de_quorum else self.regles.requis(len(self.membres))
        return len(comptes - set(deports)), requis

    # --- Agenda

    def _commencee(self) -> bool:
        return any(i.votes for i in self.issues.values()) or bool(self.journal)

    def ajouter_point(self, point: Point) -> None:
        self._ouverte()
        if not self.regles.hors_ordre_du_jour:
            raise Irregularite(f"« {point.objet} » ne figure pas à l'ordre du jour, et les règles interdisent d'ajouter un point")
        if point.code in self.issues or point.code == URGENCE:
            raise ValueError(f"agenda code already used: {point.code}")
        self.issues[point.code] = _Issue(point)
        self.journal.append(f"Point ajouté en séance : {point.objet}")

    def fixer_texte(self, code: str, texte: str) -> None:
        """Give the fingerprint of the text about to be voted on, once the amendments to it are settled."""
        self._ouverte()
        if code not in self.issues:
            raise Irregularite(f"Le point « {code} » n'est pas à l'ordre du jour")
        issue = self.issues[code]
        if issue.votes:
            raise Irregularite(f"Le vote sur « {issue.point.objet} » a commencé : son texte ne change plus")
        issue.point = replace(issue.point, texte=texte)

    def ratifier_urgence(self, regle: Majorite, bulletins: Mapping[str, str]) -> Resultat:
        if self.convocation.urgence is None:
            raise Irregularite("La séance n'a pas été convoquée en urgence")
        if URGENCE in self.issues:
            raise Irregularite("L'urgence a déjà été soumise au vote")
        self._pret(())
        issue = _Issue(Point(URGENCE, f"Urgence de la séance : {self.convocation.urgence}", regle))
        resultat = self._compter(issue, bulletins, (), 1, SANS_APPORT, None)
        self.issues = {URGENCE: issue} | self.issues
        if not resultat.adopte:
            self.journal.append("L'urgence n'est pas reconnue : les autres points sont renvoyés à une autre séance")
        return resultat

    def _pret(self, deports: Sequence[str]) -> None:
        self._ouverte()
        if self.president not in self.presents:
            raise Irregularite(f"{self.president} doit présider et n'est pas là")
        comptes, requis = self.quorum(deports)
        if comptes < requis:
            raise Irregularite(f"Quorum non atteint : {comptes} membres comptés, {requis} requis")

    # --- Votes

    def voter(
        self,
        code: str,
        bulletins: Mapping[str, object],
        deports: Sequence[str] = (),
        tour: int = 1,
        apport: Departage = SANS_APPORT,
        motifs: Mapping[str, str] | None = None,
    ) -> Resultat:
        """Vote on an item. `bulletins` is by member, those voting by proxy included; `deports` take no part in it."""
        self._ouverte()
        if code not in self.issues or code == URGENCE:
            raise Irregularite(f"Le point « {code} » n'est pas à l'ordre du jour")
        issue = self.issues[code]
        if issue.point.regle is None:
            raise Irregularite(f"« {issue.point.objet} » est un point de discussion, sans vote")
        if self.convocation.urgence is not None and self.regles.urgence_ratifiee:
            ratification = self.issues.get(URGENCE)
            if ratification is None or not ratification.resultat.adopte:
                raise Irregularite("L'assemblée doit d'abord reconnaître l'urgence")
        if tour != len(issue.votes) + 1:
            raise Irregularite(f"Le prochain tour sur « {issue.point.objet} » est le {len(issue.votes) + 1}")
        if issue.votes and not self._a_poursuivre(issue):
            raise Irregularite(f"« {issue.point.objet} » a déjà été tranché")
        self._membre(*deports)
        self._pret(deports)
        return self._compter(issue, bulletins, deports, tour, apport, motifs)

    @staticmethod
    def _a_poursuivre(issue: _Issue) -> bool:
        """Whether the rule plans another round: the last one settled nothing, and it was not a tie."""
        r = issue.point.regle
        tours = len(r.tours) if isinstance(r, Election) else r.tours if isinstance(r, Consensus) else 1
        ouvert = issue.resultat.issue is None and not issue.resultat.ex_aequo or issue.resultat.issue == "à reprendre"
        return ouvert and len(issue.votes) < tours

    def _compter(self, issue, bulletins, deports, tour, apport, motifs) -> Resultat:
        votants = (self.presents | set(self.pouvoirs)) - set(deports)
        if intrus := set(bulletins) - votants:
            raise Irregularite(f"Ne peuvent pas voter, absents sans pouvoir ou déportés : {', '.join(sorted(intrus))}")
        point, r = issue.point, issue.point.regle
        if isinstance(r, Majorite):
            resultat = trancher(r, bulletins, self.membres, self.presents - set(deports), self.president, point.secret)
        elif isinstance(r, Consensus):
            resultat = rechercher_consensus(r, tour, bulletins, self.membres, motifs)
        elif isinstance(r, Election):
            resultat = elire(r, tour, list(bulletins.values()), apport)
        elif isinstance(r, Classement):
            resultat = classer(r, point.options, list(bulletins.values()), apport)
        else:
            raise TypeError(f"no way to count with {r!r}")
        issue.resultat = resultat
        issue.votes.append(
            {
                "tour": tour,
                "issue": resultat.issue,
                "motif": resultat.motif,
                "decompte": dict(resultat.decompte),
                "etapes": list(resultat.etapes),
                "ex_aequo": list(resultat.ex_aequo),
                "votants": len(bulletins),
                "quorum": dict(zip(("comptes", "requis"), self.quorum(deports), strict=True)),
                "presents": self._dans_l_ordre(self.presents),
                "pouvoirs": dict(sorted(self.pouvoirs.items())),
                "deports": sorted(deports),
                # Who voted what is kept for a public vote only.
                "bulletins": None if point.secret else {v: _bulletin(b) for v, b in sorted(bulletins.items())},
            }
        )
        return resultat

    # --- Minutes

    def lever(self) -> dict:
        """End the sitting and return its minutes, as plain data with a fingerprint."""
        self._ouverte()
        self.levee = True
        c = self.convocation
        pv = {
            "institution": c.institution,
            "organe": c.organe,
            "regles": self.regles.nom,
            "seance": c.seance.isoformat(),
            "convocation": c.envoyee.isoformat(),
            "urgence": c.urgence,
            "apres_defaut_de_quorum": c.apres_defaut_de_quorum and c.apres_defaut_de_quorum.isoformat(),
            "president": self.president,
            "secretaire": self.secretaire,
            "membres": len(self.membres),
            "presents": self._dans_l_ordre(self.presents),
            "pouvoirs": dict(sorted(self.pouvoirs.items())),
            "absents": self._dans_l_ordre(set(self.membres) - self.presents - set(self.pouvoirs)),
            "incidents": list(self.journal),
            "points": [
                {
                    "code": code,
                    "objet": i.point.objet,
                    "regle": i.point.regle and i.point.regle.nom,
                    "texte": i.point.texte,
                    "secret": i.point.secret,
                    "issue": i.resultat and i.resultat.issue,
                    "votes": i.votes,
                }
                for code, i in self.issues.items()
            ],
        }
        return pv | {"empreinte": empreinte(pv)}


def _bulletin(b) -> str | list[str]:
    return "blanc" if b is None else b if isinstance(b, str) else list(b)


def _jour(j: date | str) -> str:
    return (date.fromisoformat(j) if isinstance(j, str) else j).strftime("%d/%m/%Y")


def verifier_proces_verbal(pv: dict) -> bool:
    return pv.get("empreinte") == empreinte({k: v for k, v in pv.items() if k != "empreinte"})


def rediger(pv: dict) -> str:
    """The minutes as a page to read. The data remains the reference."""
    lignes = [
        f"# Procès-verbal, {pv['organe']}, séance du {_jour(pv['seance'])}",
        f"Convocation envoyée le {_jour(pv['convocation'])}. Règles appliquées : {pv['regles']}.",
    ]
    if pv["urgence"]:
        lignes.append(f"Convocation en urgence : {pv['urgence']}.")
    if pv["apres_defaut_de_quorum"]:
        lignes.append(f"Seconde convocation, sans quorum, après la séance du {_jour(pv['apres_defaut_de_quorum'])}.")
    lignes += [
        f"- Présidence : {pv['president']}" + (f"\n- Secrétariat : {pv['secretaire']}" if pv["secretaire"] else ""),
        f"- Présents à la fin de la séance, {len(pv['presents'])} sur {pv['membres']} : {', '.join(pv['presents']) or 'personne'}",
    ]
    if pv["pouvoirs"]:
        lignes.append(f"- Pouvoirs : {', '.join(f'{a} à {b}' for a, b in pv['pouvoirs'].items())}")
    if pv["absents"]:
        lignes.append(f"- Absents : {', '.join(pv['absents'])}")
    lignes += [f"- {i}" for i in pv["incidents"]]
    for n, p in enumerate(pv["points"], 1):
        lignes.append(f"## {n}. {p['objet']}")
        if not p["regle"]:
            lignes.append("Point de discussion, sans vote.")
        elif not p["votes"]:
            lignes.append("Le vote n'a pas eu lieu.")
        for v in p["votes"]:
            tour = f"Tour {v['tour']}. " if len(p["votes"]) > 1 else ""
            compte = ", ".join(f"{k} {n}" for k, n in v["decompte"].items())
            egalite = f" Ex æquo : {', '.join(v['ex_aequo'])}." if v["ex_aequo"] else ""
            lignes.append(f"{tour}{'Scrutin secret. ' if p['secret'] else ''}{compte}. {v['motif']}.{egalite}")
            q = v["quorum"]
            lignes.append(f"Quorum : {q['comptes']} membres comptés, {q['requis']} requis.")
            if v["deports"]:
                lignes.append(f"N'ont pas pris part au vote : {', '.join(v['deports'])}.")
        if p["votes"]:
            lignes.append(f"**Résultat : {p['issue'] or 'non tranché'}.**")
    lignes.append(f"Empreinte : `{pv['empreinte']}`")
    return "\n\n".join(lignes).replace("\n\n- ", "\n- ") + "\n"
