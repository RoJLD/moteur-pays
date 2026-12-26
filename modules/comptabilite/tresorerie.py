"""Cash: how much there is, what is coming, which bills are late, and whether the bank agrees."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from modules.comptabilite.livre import Comptes, Facture
from modules.comptabilite.regles import DEPENSE


@dataclass(frozen=True)
class Mouvement:
    """A line of a bank statement, or a payment expected: money in is positive. In the smallest unit."""

    jour: date
    montant: int
    libelle: str
    numero: str | None = None  # the entry or the bill it comes from


@dataclass(frozen=True)
class Prevision:
    depart: int
    mouvements: list[tuple[Mouvement, int]]  # each with the cash left at the end of it

    @property
    def fin(self) -> int:
        return self.mouvements[-1][1] if self.mouvements else self.depart

    @property
    def creux(self) -> tuple[date | None, int]:
        """The lowest point and its day, None when it is the start. On one day, money out counts before money in."""
        bas = min(self.mouvements, key=lambda x: x[1], default=None)
        return (bas[0].jour, bas[1]) if bas and bas[1] < self.depart else (None, self.depart)

    @property
    def decouvert(self) -> date | None:
        """The first day without enough cash."""
        return next((m.jour for m, reste in self.mouvements if reste < 0), None)


def position(comptes: Comptes, jour: date, compte: str = "") -> int:
    """The cash at the end of a day, on every account or on one."""
    if not compte:
        return sum(m for j, m, _, _ in comptes.caisse if j <= jour)
    return sum(m.montant for m in _mouvements(comptes, compte) if m.jour <= jour)


def _mouvements(comptes: Comptes, compte: str) -> list[Mouvement]:
    lus = []
    for numero, e in comptes.pieces.items():
        c = e["contenu"]
        if montant := sum(x["debit"] - x["credit"] for x in c["lignes"] if x["compte"].startswith(compte)):
            lus.append(Mouvement(date.fromisoformat(e["jour"]), montant, c["libelle"], numero))
    return lus


def retards(comptes: Comptes, jour: date) -> list[Facture]:
    """Bills past their due date, ours and those of others, the oldest first."""
    ouvertes = [f for f in comptes.factures.values() if f.reste and f.echeance and f.echeance < jour]
    return sorted(ouvertes, key=lambda f: f.echeance)


def prevoir(comptes: Comptes, jour: date, fin: date, attendus: Iterable[Mouvement] = ()) -> Prevision:
    """Cash day by day from the bills already in the books, and what is expected beyond them: wages, taxes, subsidies.

    A late bill is taken as paid today. One without a due date too, which is the careful reading for what we owe; money owed
    to us without a due date is left out.
    """
    prevus = [m for m in attendus if jour < m.jour <= fin]
    for f in comptes.factures.values():
        if f.reste and (f.sens == DEPENSE or f.echeance):
            quand = max(f.echeance or jour, jour)
            if quand <= fin:
                prevus.append(Mouvement(quand, -f.reste if f.sens == DEPENSE else f.reste, f.libelle, f.numero))
    reste = depart = position(comptes, jour)
    suite = []
    for m in sorted(prevus, key=lambda m: (m.jour, m.montant)):
        reste += m.montant
        suite.append((m, reste))
    return Prevision(depart, suite)


@dataclass(frozen=True)
class Rapprochement:
    trouves: list[tuple[Mouvement, Mouvement]]  # bank, books
    banque_seule: list[Mouvement]  # to enter in the books
    livre_seul: list[Mouvement]  # not at the bank yet


def rapprocher(comptes: Comptes, compte: str, releve: Iterable[Mouvement], debut: date, fin: date, ecart: int = 5):
    """Match a bank statement with the books: same amount, days no more than `ecart` apart, the closest first.

    `releve` holds the lines from `debut` to `fin`. Two payments of the same amount close in time can be swapped: the totals
    stay right, not always the wording.
    """
    banque = list(releve)
    livre = [m for m in _mouvements(comptes, compte) if debut <= m.jour <= fin]
    paires = sorted(
        (abs((b.jour - m.jour).days), i, j)
        for i, b in enumerate(banque)
        for j, m in enumerate(livre)
        if b.montant == m.montant and abs((b.jour - m.jour).days) <= ecart
    )
    pris_b, pris_l, trouves = set(), set(), []
    for _, i, j in paires:
        if i not in pris_b and j not in pris_l:
            pris_b.add(i)
            pris_l.add(j)
            trouves.append((banque[i], livre[j]))
    trouves.sort(key=lambda p: p[0].jour)
    return Rapprochement(
        trouves,
        [b for i, b in enumerate(banque) if i not in pris_b],
        [m for j, m in enumerate(livre) if j not in pris_l],
    )
