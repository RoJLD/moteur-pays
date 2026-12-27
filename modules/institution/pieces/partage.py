"""A surplus shared out: a reserve first, then interest on shares, then dividends by what each member bought.

It works on shares and on sales, so it comes with both pieces.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from typing import ClassVar

from modules.comptabilite.livre import Ligne
from modules.institution.institution import COMPTES, d_un_bloc
from modules.institution.pieces.parts import Parts, StatutsParts
from modules.institution.pieces.ventes import StatutsVentes, Ventes, pour_cent
from modules.reglement import Irregularite, lire_part


@dataclass(frozen=True)
class ReglesPartage:
    reserve: Fraction  # least share of a surplus kept, until the reserves reach the capital
    interet_max: Fraction  # yearly, on the shares
    pertes_sur_reserves: bool = True  # whether the reserves absorb losses before the shares of whoever leaves

    def __post_init__(self):
        for champ in ("reserve", "interet_max"):
            object.__setattr__(self, champ, lire_part(getattr(self, champ)))


@dataclass(frozen=True, kw_only=True)
class StatutsPartage(StatutsVentes, StatutsParts):
    COMPTES_EN_PLUS: ClassVar[tuple[str, ...]] = ("legale", "statutaire", "dus")

    partage: ReglesPartage

    def __post_init__(self):
        self._objet("partage", ReglesPartage)
        super().__post_init__()


@dataclass(frozen=True)
class Repartition:
    """Where the surplus of a year goes, in the smallest unit. The parts add up to it."""

    pertes: int  # past losses made good first
    legale: int
    interets: dict[str, int]
    ristournes: dict[str, int]
    statutaire: int  # what is left stays in the cooperative: it is never shared out

    @property
    def dus(self) -> int:
        return sum(self.interets.values()) + sum(self.ristournes.values())


def au_prorata(total: int, poids: Mapping[str, int]) -> dict[str, int]:
    """Share an amount out, rounded down: the few cents left over stay in the cooperative."""
    somme = sum(poids.values())
    return {k: m for k, p in poids.items() if (m := total * p // somme)} if somme else {}


class Partage(Ventes, Parts):
    POINTS_EN_PLUS: ClassVar[dict] = {COMPTES: ((), ("interet", "ristournes"))}

    def __init__(self, statuts: StatutsPartage, institution: str):
        super().__init__(statuts, institution)
        self.a_verser: dict[str, int] = {}  # interest and dividends on purchases, once voted

    def reserves(self) -> int:
        c = self.statuts.comptes
        return -self.comptes.solde(c["legale"]) - self.comptes.solde(c["statutaire"])

    def _absorbe(self) -> int:
        return super()._absorbe() + (self.reserves() if self.statuts.partage.pertes_sur_reserves else 0)

    def repartir(self, annee: int, interet: str | Fraction = 0, ristournes=0) -> Repartition:
        """Share out the surplus of a year: past losses, then the reserve, then interest on shares, then dividends on purchases.

        `interet` is a yearly rate such as "2/100", and `ristournes` an amount. What the law or the statutes forbid is refused.
        """
        p, r = self.statuts.partage, self.comptes.regles
        taux, voulu = lire_part(interet), r.lire_montant(ristournes)
        if voulu < 0:
            raise Irregularite("Une ristourne n'est pas négative")
        if taux > p.interet_max:
            raise Irregularite(f"L'intérêt des parts ne dépasse pas {pour_cent(p.interet_max)}")
        resultat = self.comptes.resultat(annee)
        if resultat <= 0:
            if taux or voulu:
                raise Irregularite("Sans excédent, ni intérêt ni ristourne")
            return Repartition(0, 0, {}, {}, 0)
        pertes = min(resultat, max(0, self.comptes.solde(self.statuts.comptes["deficit"])))
        net = resultat - pertes
        # The capital at the end of that year: shares taken since then change nothing to what is put to the vote.
        capital = sum(m.parts for m in self.capital if m.jour <= self.comptes.exercice(annee).fin) * self.statuts.valeur
        manque = max(0, capital - self.reserves())
        legale = min(manque, -(-net * p.reserve.numerator // p.reserve.denominator))
        interets = self._interets(annee, taux)
        reste = net - legale - sum(interets.values())
        if reste < 0:
            raise Irregularite(f"L'intérêt des parts dépasse ce qui reste après la réserve : {r.ecrire_montant(net - legale)}")
        # A surplus made with other customers is not shared out.
        achats = self.achats(annee)
        des_membres = {k: v for k, v in achats.items() if k is not None}
        possible = min(reste, net * sum(des_membres.values()) // sum(achats.values()) if achats else 0)
        if voulu > possible:
            raise Irregularite(f"Les ristournes ne dépassent pas {r.ecrire_montant(possible)}")
        rendues = au_prorata(voulu, des_membres)
        return Repartition(pertes, legale, interets, rendues, reste - sum(rendues.values()))

    def _interets(self, annee: int, taux: Fraction) -> dict[str, int]:
        """On each share, for the days it was held in the year."""
        x = self.comptes.exercice(annee)
        duree, jours = (x.fin - x.debut).days + 1, {}
        for m in self.capital:
            if m.jour <= x.fin:
                tenus = (x.fin - max(m.jour, x.debut)).days + 1
                jours[m.membre] = jours.get(m.membre, 0) + m.parts * tenus
        dus = {k: int(taux * self.statuts.valeur * n / duree) for k, n in jours.items()}
        return {k: m for k, m in dus.items() if m > 0}

    def _repartition(self, point: dict) -> Repartition:
        return self.repartir(point["annee"], point.get("interet", 0), point.get("ristournes", 0))

    def _affectation(self, point: dict, resultat: int, repartition: Repartition) -> Mapping[str, object]:
        c, x = self.statuts.comptes, repartition
        if resultat <= 0:
            return {c["deficit"]: self._signe(resultat)}
        parts = {c["deficit"]: x.pertes, c["legale"]: x.legale, c["dus"]: x.dus, c["statutaire"]: x.statutaire}
        return {k: self._exact(m) for k, m in parts.items() if m}

    def _apres_affectation(self, point: dict, repartition: Repartition, jour: date, auteur: str, acte: str) -> None:
        x = repartition
        if x.dus:
            self._noter(jour, "partage", auteur, annee=point["annee"], interets=x.interets, ristournes=x.ristournes, acte=acte)

    def _a_partage(self, c: dict, jour: date) -> None:
        for table in (c["interets"], c["ristournes"]):
            for membre, m in table.items():
                self.a_verser[membre] = self.a_verser.get(membre, 0) + m

    @d_un_bloc
    def verser(self, jour: date, membre: str, piece: str, auteur: str) -> int:
        """Pay a member the interest and dividends voted. Returns the amount, in the smallest unit."""
        self._exiger(auteur, "encaisser", jour)
        if not (m := self.a_verser.get(membre)):
            raise Irregularite("Rien à verser à cette personne")
        c = self.statuts.comptes
        lignes = [Ligne(c["dus"], debit=self._exact(m)), Ligne(c["banque"], credit=self._exact(m))]
        self.comptes.ecrire(jour, "Intérêts et ristournes", lignes, piece, auteur)
        self._noter(jour, "reversement", auteur, membre=membre, montant=m)
        return m

    def _a_reversement(self, c: dict, jour: date) -> None:
        del self.a_verser[c["membre"]]

    def _dire(self, point: dict) -> list[str]:
        dits = super()._dire(point)
        if point["genre"] == COMPTES and (x := self._repartition(point)).legale + x.dus + x.statutaire:
            m = self.comptes.regles.ecrire_montant
            dits += [f"Mis en réserve : {m(x.legale + x.statutaire)}", f"Intérêts des parts : {m(sum(x.interets.values()))}"]
            dits += [f"Ristournes, selon les achats : {m(sum(x.ristournes.values()))}"]
        return dits

    def _avant_oubli(self, membre: str) -> None:
        super()._avant_oubli(membre)
        if self.a_verser.get(membre):
            raise Irregularite("Il reste une somme à verser à cette personne : sa fiche ne s'efface pas encore")

    def _taches(self, jour: date) -> list[tuple[date | None, str]]:
        taches = super()._taches(jour)
        if self.a_verser:
            taches.append((None, f"Verser intérêts et ristournes à {len(self.a_verser)} personne(s)"))
        return taches
