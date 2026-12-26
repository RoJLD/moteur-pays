"""Who can stop a decision in an international organisation, and what a given set of votes would give.

The counting is `modules/deliberation/votes.py`, the same as for a parliament or a town council.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date

from modules.deliberation.votes import (
    ABSTENTION,
    ACCORD,
    CONTRE,
    OBJECTION,
    POUR,
    Majorite,
    Resultat,
    rechercher_consensus,
    trancher,
)
from modules.reglement import Irregularite
from packs.organisations.lecture import Organisation


@dataclass(frozen=True)
class Blocage:
    seuls: tuple[str, ...]  # members whose vote against is enough
    coalition: tuple[str, ...]  # one of the smallest groups that can stop the decision


def _compter(regle, membres: dict[str, dict[str, int]], contre: Collection[str], abstention: Collection[str] = ()) -> Resultat:
    if isinstance(regle, Majorite):
        choix = {m: CONTRE if m in contre else ABSTENTION if m in abstention else POUR for m in membres}
        return trancher(regle, choix, membres)
    avis = {m: OBJECTION if m in contre else ABSTENTION if m in abstention else ACCORD for m in membres}
    return rechercher_consensus(regle, 1, avis, list(membres))


def voter(o: Organisation, decision: str, jour: date, contre: Collection[str] = (), abstention: Collection[str] = ()) -> Resultat:
    """The result when the members named vote against or abstain, and all the others vote in favour."""
    membres = o.electeurs(decision, jour)
    if intrus := (set(contre) | set(abstention)) - set(membres):
        raise Irregularite(f"Ne votent pas ici : {', '.join(sorted(intrus))}")
    if deux := set(contre) & set(abstention):
        raise Irregularite(f"Votent deux fois : {', '.join(sorted(deux))}")
    return _compter(o.regle(decision), membres, contre, abstention)


def blocage(o: Organisation, decision: str, jour: date) -> Blocage:
    """Everyone else votes in favour. Taking the heaviest first gives the smallest group, for each condition in turn."""
    regle, membres = o.regle(decision), o.electeurs(decision, jour)
    seuls = tuple(m for m in membres if not _compter(regle, membres, {m}).adopte)
    poids = {c.poids for c in regle.conditions} if isinstance(regle, Majorite) else {None}
    groupes = []
    for p in sorted(poids, key=str):
        rang = sorted(membres, key=lambda m: (-membres[m][p] if p else 0, m))
        n = next(n for n in range(1, len(rang) + 1) if not _compter(regle, membres, set(rang[:n])).adopte)
        groupes.append(tuple(rang[:n]))
    return Blocage(seuls, min(groupes, key=len))


def parts(o: Organisation, decision: str, jour: date, etat: str) -> dict[str, float]:
    """A member's share of each base the rule counts: the members, one each, or a weight. Marks such as a veto are left out."""
    regle, membres = o.regle(decision), o.electeurs(decision, jour)
    poids = [c.poids for c in regle.conditions] if isinstance(regle, Majorite) else [None]
    sortie = {}
    for p in dict.fromkeys(poids):
        if p is None:
            sortie["Membres"] = 1 / len(membres)
        elif o.poids[p].defaut != 0:
            sortie[o.poids[p].nom] = membres[etat][p] / sum(m[p] for m in membres.values())
    return sortie
