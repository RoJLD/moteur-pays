"""An election by lists: who may vote, the secret of the ballot, the count, and the seats.

The roll and the ballot box never meet. The first knows who came, the second what was put in, and nothing links them, not even
the order. This follows a vote on paper; nothing here is meant for voting online.
"""

import random
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

from modules.reglement import Irregularite, atteint, construire, lire_fiche, lire_part

BLANC, NUL = "blanc", "nul"


@dataclass(frozen=True)
class ReglesElection:
    nom: str
    source: str
    age: int
    inscription: Mapping[str, int]  # `semaine`, `jour`: the nth such day of the week before the vote; Monday is 0
    derogation: int  # days before the vote, for those whose situation changed after that
    procurations: int  # that one person may hold
    reponse_radiation: int  # days left to answer before being taken off the roll
    prime: Fraction  # share of the seats that go first to the leading list
    seuil_sieges: Fraction  # of the votes cast, to share the rest
    seuil_second_tour: Fraction

    def __post_init__(self):
        for x in ("prime", "seuil_sieges", "seuil_second_tour"):
            object.__setattr__(self, x, lire_part(getattr(self, x)))
        if set(self.inscription) != {"semaine", "jour"}:
            raise ValueError("`inscription` gives `semaine` and `jour`")

    def limite(self, tour: date, derogation: bool = False) -> date:
        """The last day to register for a vote."""
        if derogation:
            return tour - timedelta(days=self.derogation)
        recul = (tour.weekday() - self.inscription["jour"]) % 7 or 7
        return tour - timedelta(days=recul + 7 * (self.inscription["semaine"] - 1))


def lire_election(chemin: Path) -> ReglesElection:
    return construire(ReglesElection, lire_fiche(chemin), chemin.name)


@dataclass
class ListeElectorale:
    """Who is on the roll, and since when. A person is an opaque code."""

    regles: ReglesElection
    premier_tour: date
    inscrits: dict[str, date] = field(default_factory=dict)  # code to the day of birth
    journal: list[dict] = field(default_factory=list)

    def inscrire(self, jour: date, personne: str, naissance: date, derogation: str = "") -> None:
        """`derogation` says what changed too late to register in time."""
        if personne in self.inscrits:
            raise Irregularite("Cette personne est déjà inscrite")
        limite = self.regles.limite(self.premier_tour, bool(derogation.strip()))
        if jour > limite:
            raise Irregularite(f"L'inscription pour ce vote a pris fin le {limite:%d/%m/%Y}")
        self.inscrits[personne] = naissance
        self.journal.append({"jour": jour, "genre": "inscription", "personne": personne, "motif": derogation})

    def radier(self, jour: date, personne: str, motif: str, auteur: str, prevenue_le: date) -> None:
        """Take someone off, once they were told and had time to object."""
        if personne not in self.inscrits:
            raise Irregularite("Cette personne n'est pas inscrite")
        if not motif.strip() or not auteur.strip():
            raise Irregularite("Une radiation dit pourquoi, et par qui")
        if jour <= prevenue_le + timedelta(days=self.regles.reponse_radiation):
            raise Irregularite("La personne doit être prévenue, et avoir le temps de répondre")
        naissance = self.inscrits.pop(personne)
        self.journal.append({"jour": jour, "genre": "radiation", "personne": personne, "motif": motif, "naissance": naissance})

    def retablir(self, jour: date, personne: str, decision: str) -> None:
        """A judge puts back someone taken off by mistake, up to the day of the vote."""
        radiation = next((e for e in reversed(self.journal) if e["genre"] == "radiation" and e["personne"] == personne), None)
        if radiation is None or personne in self.inscrits or not decision.strip():
            raise Irregularite("Un juge rétablit une personne radiée, par une décision")
        self.inscrits[personne] = radiation["naissance"]
        self.journal.append({"jour": jour, "genre": "rétablissement", "personne": personne, "motif": decision})

    def peut_voter(self, personne: str, jour: date) -> bool:
        n = self.inscrits.get(personne)
        return n is not None and jour.year - n.year - ((jour.month, jour.day) < (n.month, n.day)) >= self.regles.age


@dataclass
class Bureau:
    """A polling station for one round."""

    liste: ListeElectorale
    jour: date
    listes: tuple[str, ...]  # those one may vote for
    procurations: dict[str, str] = field(default_factory=dict)  # who is absent to who votes for them
    emarges: set[str] = field(default_factory=set)
    _urne: list[str] = field(default_factory=list, repr=False)
    clos: bool = False

    def donner_procuration(self, de: str, a: str) -> None:
        if de == a or not self.liste.peut_voter(de, self.jour) or not self.liste.peut_voter(a, self.jour):
            raise Irregularite("Une procuration va d'un électeur à un autre")
        if de in self.procurations or de in self.emarges:
            raise Irregularite("Cette personne a déjà voté, ou déjà donné procuration")
        if sum(x == a for x in self.procurations.values()) >= self.liste.regles.procurations:
            raise Irregularite("Cette personne porte déjà assez de procurations")
        self.procurations[de] = a

    def voter(self, electeur: str, bulletin: str, porteur: str | None = None) -> None:
        """`porteur` is whoever votes for an absent person. The ballot goes in at a random place, so that order says nothing."""
        if self.clos:
            raise Irregularite("Le vote est clos")
        if not self.liste.peut_voter(electeur, self.jour):
            raise Irregularite("Cette personne n'est pas électrice dans ce bureau")
        if electeur in self.emarges:
            raise Irregularite("Cette personne a déjà voté")
        if porteur is not None and self.procurations.get(electeur) != porteur:
            raise Irregularite("Aucune procuration ne le permet")
        self.emarges.add(electeur)
        self._urne.insert(random.SystemRandom().randint(0, len(self._urne)), bulletin)

    def depouiller(self) -> Counter:
        """Close, then count. A ballot for no known list is void."""
        self.clos = True
        if len(self._urne) != len(self.emarges):
            raise Irregularite("Le nombre d'enveloppes diffère de celui des émargements")
        return Counter(b if b in (*self.listes, BLANC) else NUL for b in self._urne)


@dataclass(frozen=True)
class Resultat:
    exprimes: int  # neither blank nor void
    sieges: dict[str, int]  # empty when a second round is needed
    second_tour: tuple[str, ...] = ()


def attribuer(regles: ReglesElection, voix: Mapping[str, int], sieges: int, tour: int = 1) -> Resultat:
    """A majority in the first round, or the lead in the second, gives the bonus. The rest goes by highest averages."""
    listes = {k: v for k, v in voix.items() if k not in (BLANC, NUL)}
    exprimes = sum(listes.values())
    if not exprimes or sieges < 1:
        raise Irregularite("Il faut des suffrages exprimés et des sièges")
    ordre = sorted(listes, key=lambda x: -listes[x])
    tete = ordre[0]
    if tour == 1 and not atteint(listes[tete], Fraction(1, 2), exprimes, strict=True):
        admises = [x for x in ordre if atteint(listes[x], regles.seuil_second_tour, exprimes, strict=False)]
        # Below the threshold there would be nobody to choose between: the two leading lists stay.
        return Resultat(exprimes, {}, tuple(admises if len(admises) > 1 else ordre[:2]))
    if len(ordre) > 1 and listes[ordre[1]] == listes[tete]:
        raise Irregularite("Deux listes à égalité en tête : la loi les départage par l'âge des candidats")
    moitie = regles.prime * sieges
    prime = int(moitie) + (moitie.denominator > 1 and sieges > 4)  # rounded up, but down for four seats or fewer
    acquis = Counter({tete: 0})
    admises = [x for x in ordre if atteint(listes[x], regles.seuil_sieges, exprimes, strict=False)]
    for _ in range(sieges - prime):
        moyennes = {x: Fraction(listes[x], acquis[x] + 1) for x in admises}
        meilleures = [x for x in admises if moyennes[x] == max(moyennes.values())]
        premieres = [x for x in meilleures if listes[x] == listes[meilleures[0]]]  # then the list with the most votes
        if len(premieres) > 1 and sum(acquis.values()) + len(premieres) > sieges - prime:
            raise Irregularite("Dernier siège à égalité : la loi le donne au candidat le plus âgé")
        acquis[premieres[0]] += 1
    acquis[tete] += prime
    return Resultat(exprimes, {x: acquis[x] for x in ordre if acquis[x]})
