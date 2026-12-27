"""A cooperative from day to day: shares, sales, and a surplus shared out by what each member bought, not by what each owns.

Members, offices, meetings and accounts work as in every institution with members (`institution/`).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from pathlib import Path
from typing import ClassVar

from modules.comptabilite.livre import Ligne
from modules.comptabilite.regles import RECETTE
from modules.cooperative.statuts import StatutsCooperative
from modules.institution import institution as socle
from modules.institution.institution import COMPTES, Institution, d_un_bloc, lire_institution
from modules.reglement import Irregularite, lire_part


@dataclass(frozen=True)
class Mouvement:
    """Shares subscribed, or given back when negative."""

    jour: date
    membre: str
    parts: int


@dataclass(frozen=True)
class Vente:
    jour: date
    membre: str | None  # None for a customer who is not a member
    montant: int
    piece: str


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


class Cooperative(Institution):
    POINTS: ClassVar[dict] = socle.POINTS | {COMPTES: (("annee",), ("interet", "ristournes"))}
    A_REGLER: ClassVar[str] = "parts à souscrire"

    def __init__(self, statuts: StatutsCooperative, institution: str):
        super().__init__(statuts, institution)
        self.capital: list[Mouvement] = []
        self.ventes: list[Vente] = []
        self.a_rembourser: dict[str, int] = {}  # shares of those who left
        self.a_verser: dict[str, int] = {}  # interest and dividends on purchases, once voted
        self.revue: date | None = None  # last review

    # --- Shares

    def _inscrire(self, jour: date, fiche: dict | str, auteur: str, voulu: int, distincte: bool) -> str:
        organisation = isinstance(fiche, str) and self._genre(fiche) == self.statuts.fiches["organisations"]
        return self._lier(jour, fiche, auteur, organisation, distincte)

    def _lier(self, jour: date, fiche: dict | str, auteur: str, organisation: bool, distincte: bool) -> str:
        registre = self.statuts.fiches["organisations" if organisation else "personnes"]
        membre = fiche if isinstance(fiche, str) else self.registres.inscrire(jour, registre, fiche, auteur, distincte=distincte)
        if membre == self.organisation or self._genre(membre) != registre:
            raise Irregularite("Cette fiche ne peut pas être celle d'un membre")
        if self._adhesion(membre, jour):
            raise Irregularite("Cette fiche est déjà celle d'un membre : souscrire d'autres parts")
        self.registres.lier(jour, self.statuts.fiches["lien"], membre, self.organisation, auteur)
        return membre

    @d_un_bloc
    def adherer(
        self, jour: date, fiche: dict | str, parts: int, auteur: str, organisation: bool = False, distincte: bool = False
    ) -> str:  # fmt: skip
        """Enrol a member, who pays the shares the same day. `fiche` is what the register asks, or the code of a record."""
        self._exiger(auteur, "inscrire", jour)
        if isinstance(fiche, str):
            organisation = self._genre(fiche) == self.statuts.fiches["organisations"]
        membre = self._lier(jour, fiche, auteur, organisation, distincte)
        self._accueillir(jour, membre, parts, None, auteur)
        return membre

    def _accueillir(self, jour: date, membre: str, voulu: int, montant, auteur: str) -> None:
        organisation = self._genre(membre) == self.statuts.fiches["organisations"]
        minimum = self.statuts.parts.minimum_organisation if organisation else self.statuts.parts.minimum
        if type(voulu) is int and voulu < minimum:
            raise Irregularite(f"Il faut souscrire {minimum} part(s) au moins")
        self._souscrire(jour, membre, voulu, auteur)

    @d_un_bloc
    def souscrire(self, jour: date, membre: str, parts: int, auteur: str) -> None:
        """A member takes more shares, paid the same day. This gives no more votes."""
        self._exiger(auteur, "encaisser", jour)
        if self._adhesion(membre, jour) is None:
            raise Irregularite("Cette fiche n'est pas celle d'un membre")
        self._souscrire(jour, membre, parts, auteur)

    def _souscrire(self, jour: date, membre: str, parts: int, auteur: str) -> None:
        if type(parts) is not int or parts < 1:
            raise Irregularite("On souscrit un nombre entier de parts")
        somme, c = self._exact(parts * self.statuts.valeur), self.statuts.comptes
        lignes = [Ligne(c["banque"], debit=somme), Ligne(c["capital"], credit=somme)]
        self.comptes.ecrire(jour, "Souscription de parts", lignes, f"Souscription {len(self.capital) + 1}", auteur)
        self._noter(jour, "souscription", auteur, membre=membre, parts=parts)

    def _a_souscription(self, c: dict, jour: date) -> None:
        self.capital.append(Mouvement(jour, c["membre"], c["parts"]))

    def parts(self, membre: str, jour: date = date.max) -> int:
        return sum(m.parts for m in self.capital if m.membre == membre and m.jour <= jour)

    def a_jour(self, membre: str, jour: date) -> bool:
        return self.parts(membre, jour) > 0

    def montant_capital(self) -> int:
        return -self.comptes.solde(self.statuts.comptes["capital"])

    def plus_haut_capital(self) -> int:
        """The most it ever was at the end of a day."""
        haut = total = 0
        jours: dict[date, int] = {}
        for m in self.capital:
            jours[m.jour] = jours.get(m.jour, 0) + m.parts
        for jour in sorted(jours):
            total += jours[jour]
            haut = max(haut, total)
        return haut * self.statuts.valeur

    def _au_depart(self, jour: date, membre: str, auteur: str) -> None:
        self._noter(jour, "retrait", auteur, membre=membre, parts=self.parts(membre))

    def _a_retrait(self, c: dict, jour: date) -> None:
        self.a_rembourser[c["membre"]] = c["parts"]

    def valeur_de_retrait(self, parts: int) -> int:
        """What these shares give back: what was paid for them, less their share of the losses on the balance sheet."""
        c = self.statuts.comptes
        pertes = max(0, self.comptes.solde(c["deficit"]) + self.comptes.solde(self.comptes.regles.resultat["deficit"]))
        if self.statuts.partage.pertes_sur_reserves:
            pertes = max(0, pertes - self.reserves())
        nominal, capital = parts * self.statuts.valeur, self.montant_capital()
        # Rounded up, so that those who stay do not bear the fraction of a cent.
        return max(0, nominal - -(-pertes * nominal // capital)) if capital else 0

    @d_un_bloc
    def rembourser(self, jour: date, membre: str, piece: str, auteur: str) -> int:
        """Give back the shares of someone who left. Returns what was paid, in the smallest unit."""
        self._exiger(auteur, "encaisser", jour)
        if not (parts := self.a_rembourser.get(membre)):
            raise Irregularite("Aucune part à rembourser à cette personne")
        nominal, plancher = parts * self.statuts.valeur, self.statuts.parts.plancher
        if plancher is not None and self.montant_capital() - nominal < plancher * self.plus_haut_capital():
            raise Irregularite("Ce remboursement ferait passer le capital sous son plancher : attendre d'autres souscriptions")
        du, c = self.valeur_de_retrait(parts), self.statuts.comptes
        lignes = [Ligne(c["capital"], debit=self._exact(nominal))]
        lignes += [Ligne(c["banque"], credit=self._exact(du))] if du else []
        lignes += [Ligne(c["deficit"], credit=self._exact(nominal - du))] if nominal != du else []
        self.comptes.ecrire(jour, "Remboursement de parts", lignes, piece, auteur)
        self._noter(jour, "remboursement", auteur, membre=membre, parts=parts, montant=du)
        return du

    def _a_remboursement(self, c: dict, jour: date) -> None:
        self.capital.append(Mouvement(jour, c["membre"], -c["parts"]))
        del self.a_rembourser[c["membre"]]

    def _avant_oubli(self, membre: str) -> None:
        if self.a_rembourser.get(membre) or self.a_verser.get(membre):
            raise Irregularite("Il reste une somme à verser à cette personne : sa fiche ne s'efface pas encore")

    # --- Sales

    @d_un_bloc
    def vendre(self, jour: date, montant, compte: str, piece: str, auteur: str, membre: str | None = None) -> str:
        """A sale, or the total of several: to a member, whose purchases count for the share-out, or to other customers."""
        self._exiger(auteur, "vendre", jour)
        if membre is not None and self._adhesion(membre, jour) is None:
            raise Irregularite("Cette fiche n'est pas celle d'un membre : enregistrer une vente à un client")
        m = self.comptes.regles.lire_montant(montant)
        entree = self.comptes.comptant(jour, RECETTE, self.statuts.comptes["ventes"], montant, "Ventes", piece, compte, auteur)
        self._noter(jour, "vente", auteur, membre=membre, montant=m, piece=entree)
        return entree

    def _a_vente(self, c: dict, jour: date) -> None:
        self.ventes.append(Vente(jour, c["membre"], c["montant"], c["piece"]))

    @d_un_bloc
    def annuler_vente(self, jour: date, piece: str, motif: str, auteur: str) -> None:
        self._exiger(auteur, "vendre", jour)
        if not any(v.piece == piece for v in self.ventes):
            raise Irregularite(f"Aucune vente ne porte la référence {piece}")
        self.comptes.contrepasser(jour, piece, motif, auteur)
        self._noter(jour, "annulation", auteur, piece=piece)

    def _a_annulation(self, c: dict, jour: date) -> None:
        self.ventes = [v for v in self.ventes if v.piece != c["piece"]]

    def achats(self, annee: int) -> dict[str | None, int]:
        """What each member bought in a year of accounts, and under None what other customers did."""
        x, achats = self.comptes.exercice(annee), {}
        for v in self.ventes:
            if x.debut <= v.jour <= x.fin:
                achats[v.membre] = achats.get(v.membre, 0) + v.montant
        return achats

    def part_des_clients(self, annee: int) -> Fraction:
        achats = self.achats(annee)
        return Fraction(achats.get(None, 0), total) if (total := sum(achats.values())) else Fraction(0)

    # --- The surplus

    def reserves(self) -> int:
        c = self.statuts.comptes
        return -self.comptes.solde(c["legale"]) - self.comptes.solde(c["statutaire"])

    def repartir(self, annee: int, interet: str | Fraction = 0, ristournes=0) -> Repartition:
        """Share out the surplus of a year: past losses, then the reserve, then interest on shares, then dividends on purchases.

        `interet` is a yearly rate such as "2/100", and `ristournes` an amount. What the law or the statutes forbid is refused.
        """
        p, r = self.statuts.partage, self.comptes.regles
        taux, voulu = lire_part(interet), r.lire_montant(ristournes)
        if voulu < 0:
            raise Irregularite("Une ristourne n'est pas négative")
        if taux > p.interet_max:
            raise Irregularite(f"L'intérêt des parts ne dépasse pas {_pour_cent(p.interet_max)}")
        resultat = self.comptes.resultat(annee)
        if resultat <= 0:
            if taux or voulu:
                raise Irregularite("Sans excédent, ni intérêt ni ristourne")
            return Repartition(0, 0, {}, {}, 0)
        pertes = min(resultat, max(0, self.comptes.solde(self.statuts.comptes["deficit"])))
        net = resultat - pertes
        manque = max(0, self.montant_capital() - self.reserves())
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

    # --- What waits

    @d_un_bloc
    def noter_revision(self, jour: date, reference: str, auteur: str) -> None:
        """Note that an approved reviewer checked that it works as a cooperative should."""
        self._exiger(auteur, "declarer", jour)
        if not reference.strip():
            raise Irregularite("Une révision porte la référence de son rapport")
        self._noter(jour, "revision", auteur, reference=reference)

    def _a_revision(self, c: dict, jour: date) -> None:
        self.revue = jour

    def _taches(self, jour: date) -> list[tuple[date | None, str]]:
        s, taches = self.statuts, []
        if self.a_rembourser:
            taches.append((None, f"Rembourser les parts de {len(self.a_rembourser)} ancien(s) membre(s)"))
        if self.a_verser:
            taches.append((None, f"Verser intérêts et ristournes à {len(self.a_verser)} personne(s)"))
        for annee, x in self.comptes.exercices.items():
            if not x.clos and s.clients.part_max is not None and (part := self.part_des_clients(annee)) > s.clients.part_max:
                texte = (
                    f"Ventes {x.nom} aux non-membres : {_pour_cent(part)} du total, pour {_pour_cent(s.clients.part_max)} permis"
                )
                taches.append((None, texte))
        if s.revision and ((limite := s.revision.fin(self.revue or self._fondation())) - jour).days <= 180:
            taches.append((limite, "Faire faire la révision coopérative"))
        return taches


def _pour_cent(part: Fraction) -> str:
    return f"{float(part * 100):.1f}".replace(".0", "").replace(".", ",") + " %"


def lire_cooperative(dossier: Path, statuts: StatutsCooperative, institution: str) -> Cooperative:
    return lire_institution(Cooperative, dossier, statuts, institution)
