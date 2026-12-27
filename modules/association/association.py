"""An association from day to day: fees, gifts and receipts, on top of what every institution with members does (`institution/`)."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import ClassVar

from modules.association.statuts import Statuts
from modules.comptabilite.regles import RECETTE
from modules.institution import institution as socle
from modules.institution.institution import (
    BUDGET,
    COMPTES,
    DISCUSSION,
    ELECTION,
    RESOLUTION,
    Institution,
    Reunion,
    d_un_bloc,
    lire_institution,
)
from modules.reglement import Irregularite

__all__ = ["BUDGET", "COMPTES", "DISCUSSION", "ELECTION", "RESOLUTION", "TARIFS", "Appel", "Association", "Don", "Reunion"]

TARIFS = "tarifs"
POINTS = socle.POINTS | {COMPTES: (("annee",), ("parts",)), TARIFS: (("montants", "depuis"), ())}


@dataclass
class Appel:
    """A fee asked for one period."""

    code: str
    membre: str
    tarif: str
    debut: date
    fin: date  # the first day after the period
    montant: int
    echeance: date
    piece: str | None  # the entry of the books, when a fee counts as soon as it is called
    versements: list[tuple[date, int]] = field(default_factory=list)
    dispense: date | None = None  # excused from that day: it counts as paid
    annule: bool = False  # called by mistake: it covers nothing

    def reste(self, jour: date = date.max) -> int:
        if self.annule or (self.dispense and self.dispense <= jour):
            return 0
        return self.montant - sum(m for j, m in self.versements if j <= jour)

    def paye(self, jour: date) -> bool:
        return not self.annule and self.reste(jour) <= 0


@dataclass(frozen=True)
class Don:
    jour: date
    donateur: str | None  # None for an anonymous gift
    montant: int
    piece: str
    appel: str | None = None  # the fee it pays, when it is one


def _le(c: dict, jour: date) -> date:
    """The day it happened, when it was written down later."""
    return date.fromisoformat(c["le"]) if "le" in c else jour


class Association(Institution):
    POINTS: ClassVar[dict] = POINTS
    A_REGLER: ClassVar[str] = "cotisation à régler"

    def __init__(self, statuts: Statuts, institution: str):
        super().__init__(statuts, institution)
        self.appels: dict[str, Appel] = {}
        self.dons: list[Don] = []
        self.recus: list[dict] = []
        self.montants: list[tuple[date, dict[str, int]]] = [(date.min, {t: statuts.montant(t) for t in statuts.tarifs})]

    # --- Members

    def _inscrire(self, jour: date, fiche: dict | str, auteur: str, tarif: str, distincte: bool) -> str:
        if tarif not in self.statuts.tarifs:
            raise Irregularite(f"Tarif inconnu : {tarif}. Prévus : {', '.join(self.statuts.tarifs)}")
        registre = self.statuts.fiches["organisations" if self.statuts.tarifs[tarif].organisation else "personnes"]
        membre = fiche if isinstance(fiche, str) else self.registres.inscrire(jour, registre, fiche, auteur, distincte=distincte)
        if membre == self.organisation or self._genre(membre) != registre:
            raise Irregularite(f"Le tarif « {self.statuts.tarifs[tarif].nom} » ne convient pas à cette fiche")
        self.registres.lier(jour, self.statuts.fiches["lien"], membre, self.organisation, auteur)
        return membre

    @d_un_bloc
    def adherer(
        self, jour: date, fiche: dict | str, tarif: str, auteur: str, montant=None, distincte: bool = False
    ) -> str:  # fmt: skip
        """Enrol a member and call the first fee. `fiche` is what the register asks, or the code of a record already there."""
        self._exiger(auteur, "inscrire", jour)
        membre = self._inscrire(jour, fiche, auteur, tarif, distincte)
        self._accueillir(jour, membre, tarif, montant, auteur)
        return membre

    def _accueillir(self, jour: date, membre: str, voulu: str, montant, auteur: str) -> None:
        self._appeler(jour, membre, voulu, self.statuts.periode.contenant(jour), montant, auteur)

    def a_jour(self, membre: str, jour: date) -> bool:
        """Whether a period paid by that day still covers it, tolerance included."""
        return any(
            a.debut <= jour and a.paye(jour) and jour <= self.statuts.tolerance.fin(a.fin - timedelta(days=1))
            for a in self.appels.values()
            if a.membre == membre
        )

    # --- Fees

    def tarif(self, code: str, jour: date) -> int:
        """A fee on a day, as last voted."""
        return next(m[code] for depuis, m in reversed(self.montants) if depuis <= jour and code in m)

    def _appeler(self, jour: date, membre: str, tarif: str, debut: date, montant, auteur: str) -> str:
        t, r = self.statuts.tarifs[tarif], self.comptes.regles
        du = self.tarif(tarif, max(jour, debut))
        if montant is not None:
            if (donne := r.lire_montant(montant)) != du and not (t.libre and donne > du):
                raise Irregularite(f"{t.nom} : {r.ecrire_montant(du)}{' au moins' if t.libre else ''}")
            du = donne
        if t.selon_age:
            if (age := self._age(membre, max(jour, debut))) is None:
                raise Irregularite(f"{t.nom} : ce tarif demande la date de naissance")
            if not (t.age_min or 0) <= age <= (t.age_max if t.age_max is not None else age):
                raise Irregularite(f"{t.nom} : ce tarif ne convient pas à {age} ans")
        fin = self.statuts.periode.fin(debut)
        if any(a.membre == membre and not a.annule and a.debut < fin and debut < a.fin for a in self.appels.values()):
            raise Irregularite("La cotisation de cette période est déjà appelée")
        echeance, code = self.statuts.echeance.fin(max(jour, debut)), f"C-{len(self.appels) + 1:05}"
        piece = None
        if self.statuts.appel_comptabilise and du:
            compte = self.statuts.comptes["cotisations"]
            piece = self.comptes.ordonner(
                jour, RECETTE, compte, self._exact(du), membre, "Cotisation", code, auteur, echeance=echeance
            )
        self._noter(
            jour, "appel", auteur,
            code=code, membre=membre, tarif=tarif, debut=debut, fin=fin, montant=du, echeance=echeance, piece=piece,
        )  # fmt: skip
        return code

    def _a_appel(self, c: dict, jour: date) -> None:
        dates = {k: date.fromisoformat(c[k]) for k in ("debut", "fin", "echeance")}
        self.appels[c["code"]] = Appel(**(c | dates))

    @d_un_bloc
    def renouveler(self, jour: date, auteur: str, horizon: int = 45, tarifs: Mapping[str, str] | None = None) -> dict[str, str]:
        """Call the next fee of every member whose period ends within `horizon` days, or has ended.

        Returns the members left aside, with the reason: someone who turned 18 needs another fee, given in `tarifs`.
        """
        self._exiger(auteur, "encaisser", jour)
        ecartes, tarifs = {}, tarifs or {}
        for membre in self.membres(jour):
            siens = [a for a in self.appels.values() if a.membre == membre and not a.annule]
            dernier = max(siens, key=lambda a: a.fin, default=None)
            if dernier and (dernier.fin - jour).days > horizon:
                continue
            tarif = tarifs.get(membre, dernier.tarif if dernier else None)
            if tarif not in self.statuts.tarifs:
                ecartes[membre] = "tarif à choisir"
                continue
            # Someone who comes back after a gap does not pay for it.
            trop_vieux = dernier is None or self.statuts.periode.fin(dernier.fin) <= jour
            debut = self.statuts.periode.contenant(jour) if trop_vieux else dernier.fin
            try:
                self._appeler(jour, membre, tarif, debut, None, auteur)
            except Irregularite as err:
                ecartes[membre] = str(err)
        return ecartes

    @d_un_bloc
    def dispenser(self, jour: date, appel: str, motif: str, auteur: str) -> None:
        """Excuse a member from a fee: the period counts as paid."""
        self._lever(jour, appel, motif, auteur, True)

    @d_un_bloc
    def annuler_appel(self, jour: date, appel: str, motif: str, auteur: str, tarif: str | None = None) -> str | None:
        """Take back a fee called by mistake, and call it again at another rate if one is given."""
        self._lever(jour, appel, motif, auteur, False)
        a = self.appels[appel]
        return self._appeler(jour, a.membre, tarif, a.debut, None, auteur) if tarif else None

    def _lever(self, jour: date, appel: str, motif: str, auteur: str, dispense: bool) -> None:
        self._exiger(auteur, "encaisser", jour)
        a = self._appel(appel)
        if a.annule or a.dispense or a.reste() != a.montant or (dispense and not a.montant):
            raise Irregularite("Cette cotisation est déjà réglée, au moins en partie, ou levée")
        if not motif.strip():
            raise Irregularite("Une dispense ou une annulation dit pourquoi, sans rien de personnel")
        if a.piece:
            self.comptes.contrepasser(jour, a.piece, "cotisation levée", auteur)
        self._noter(jour, "levee", auteur, appel=appel, motif=motif, dispense=dispense)

    def _a_levee(self, c: dict, jour: date) -> None:
        a = self.appels[c["appel"]]
        if c["dispense"]:
            a.dispense = jour
        else:
            a.annule = True

    def _appel(self, code: str) -> Appel:
        if code not in self.appels:
            raise Irregularite(f"Cotisation introuvable : {code}")
        return self.appels[code]

    @d_un_bloc
    def encaisser(self, jour: date, appel: str, compte: str, piece: str, auteur: str, montant=None, inscrit_le: date | None = None
    ) -> None:  # fmt: skip
        """A member pays, in full or in part, into an account of cash or bank."""
        ecrit, le = self._inscription(jour, inscrit_le)
        self._exiger(auteur, "encaisser", ecrit)
        a, r = self._appel(appel), self.comptes.regles
        m = a.reste() if montant is None else r.lire_montant(montant)
        if not 0 < m <= a.reste():
            raise Irregularite(f"Il reste {r.ecrire_montant(a.reste())} à régler. Le surplus s'inscrit comme un don")
        if a.piece:
            entree = self.comptes.regler(jour, a.piece, compte, auteur, montant=self._exact(m), piece=piece, inscrit_le=ecrit)
        else:
            entree = self._recevoir(jour, "cotisations", m, "Cotisation", piece, compte, auteur, ecrit)
        self._noter(ecrit, "versement", auteur, appel=appel, membre=a.membre, montant=m, piece=entree, **le)

    def _recevoir(
        self, jour: date, quoi: str, m: int, libelle: str, piece: str, compte: str, auteur: str, inscrit_le: date, projet=None
    ) -> str:  # fmt: skip
        code = self.statuts.comptes[quoi]
        return self.comptes.comptant(
            jour, RECETTE, code, self._exact(m), libelle, piece, compte, auteur, projet=projet, inscrit_le=inscrit_le
        )

    def _a_versement(self, c: dict, jour: date) -> None:
        jour = _le(c, jour)
        self.appels[c["appel"]].versements.append((jour, c["montant"]))
        self.dons.append(Don(jour, c["membre"], c["montant"], c["piece"], c["appel"]))

    @d_un_bloc
    def rejeter(self, jour: date, piece: str, motif: str, auteur: str, inscrit_le: date | None = None) -> None:
        """Undo a payment or a gift that failed, such as a cheque returned by the bank. The fee is due again."""
        ecrit, le = self._inscription(jour, inscrit_le)
        self._exiger(auteur, "encaisser", ecrit)
        if not any(d.piece == piece for d in self.dons):
            raise Irregularite(f"Aucun versement ne porte la référence {piece}")
        self.comptes.contrepasser(jour, piece, motif, auteur, inscrit_le=ecrit)
        self._noter(ecrit, "rejet", auteur, piece=piece, **le)

    def _a_rejet(self, c: dict, jour: date) -> None:
        jour = _le(c, jour)
        don = next(d for d in self.dons if d.piece == c["piece"])
        self.dons.remove(don)
        if don.appel:
            self.appels[don.appel].versements.append((jour, -don.montant))

    def relances(self, jour: date) -> list[tuple[Appel, int]]:
        """Unpaid fees past their date, with how many reminders are due by now. Nothing is sent."""
        membres = set(self.membres(jour))
        dus = []
        for a in self.appels.values():
            retard = (jour - a.echeance).days
            if a.membre in membres and a.reste(jour) > 0 and retard > 0:
                dus.append((a, sum(retard > n for n in self.statuts.relances)))
        return sorted(dus, key=lambda x: x[0].echeance)

    # --- Gifts

    @d_un_bloc
    def donner(
        self, jour: date, montant, compte: str, piece: str, auteur: str, donateur: str | None = None, projet: str | None = None,
        inscrit_le: date | None = None,
    ) -> None:  # fmt: skip
        """A gift of money. `donateur` is the code of a record, a member or not; without it, no receipt is possible."""
        ecrit, le = self._inscription(jour, inscrit_le)
        self._exiger(auteur, "encaisser", ecrit)
        if donateur is not None:
            self.registres.etat(donateur, jour)
        if (m := self.comptes.regles.lire_montant(montant)) <= 0:
            raise Irregularite("Un montant est positif")
        entree = self._recevoir(jour, "dons", m, "Don", piece, compte, auteur, ecrit, projet)
        self._noter(ecrit, "don", auteur, donateur=donateur, montant=m, piece=entree, **le)

    def _a_don(self, c: dict, jour: date) -> None:
        self.dons.append(Don(_le(c, jour), c["donateur"], c["montant"], c["piece"]))

    @d_un_bloc
    def etablir_recu(self, jour: date, donateur: str, annee: int, auteur: str) -> dict:
        """What the tax receipt of a donor must say for a calendar year. It is to be copied on the official form and signed.

        The association answers for its right to issue one. Keep a copy: once the record is erased, the name is gone from here.
        """
        self._exiger(auteur, "encaisser", jour)
        if not self.statuts.recus.habilitee:
            raise Irregularite("Les statuts ne disent pas que l'association peut établir des reçus fiscaux")
        if jour <= date(annee, 12, 31):
            raise Irregularite("Le reçu d'une année s'établit une fois l'année finie")
        if any((x["donateur"], x["annee"]) == (donateur, annee) for x in self.recus):
            raise Irregularite("Le reçu de cette année est déjà établi")
        siens = [
            d for d in self.dons
            if d.donateur == donateur and d.jour.year == annee and (self.statuts.recus.cotisations or d.appel is None)
        ]  # fmt: skip
        if not siens:
            raise Irregularite("Aucun don cette année-là")
        numero = f"{annee}-{1 + sum(x['annee'] == annee for x in self.recus):04}"
        self._noter(
            jour, "recu", auteur, numero=numero, donateur=donateur, annee=annee, montant=sum(d.montant for d in siens),
            versements=[[d.jour, d.montant] for d in siens],
        )  # fmt: skip
        return self.recus[-1]

    def _a_recu(self, c: dict, jour: date) -> None:
        self.recus.append(c)

    def dons_a_declarer(self, annee: int) -> tuple[int, int]:
        """How many receipts, and for how much in all: what the yearly declaration asks."""
        siens = [x for x in self.recus if x["annee"] == annee]
        return len(siens), sum(x["montant"] for x in siens)

    # --- What the general meeting decides here

    def _affectation(self, point: dict, resultat: int, repartition) -> Mapping[str, object]:
        return point.get("parts") or super()._affectation(point, resultat, repartition)

    def _decider_autre(self, point: dict, jour: date, auteur: str, acte: str) -> str | None:
        if point["genre"] != TARIFS:
            return None
        if inconnus := set(point["montants"]) - set(self.statuts.tarifs):
            raise Irregularite(f"Tarif inconnu : {', '.join(sorted(inconnus))}")
        montants = {k: self.comptes.regles.lire_montant(v) for k, v in point["montants"].items()}
        if min(montants.values()) < 0:
            raise Irregularite("Une cotisation n'est pas négative")
        self._noter(jour, "tarifs", auteur, montants=montants, depuis=point["depuis"], acte=acte)
        return "Cotisations fixées"

    def _a_tarifs(self, c: dict, jour: date) -> None:
        self.montants = sorted([*self.montants, (date.fromisoformat(c["depuis"]), c["montants"])], key=lambda x: x[0])

    # --- What waits

    def _taches(self, jour: date) -> list[tuple[date | None, str]]:
        taches = []
        if dus := self.relances(jour):
            taches.append((None, f"Relancer {len(dus)} cotisation(s) en retard"))
        appelees: dict[str, date] = {}
        for a in self.appels.values():
            if not a.annule:
                appelees[a.membre] = max(a.fin, appelees.get(a.membre, date.min))
        if n := sum(appelees.get(m, date.min) <= jour for m in self.membres(jour)):
            taches.append((None, f"Appeler la nouvelle cotisation de {n} membre(s)"))
        return taches


def lire_association(dossier: Path, statuts: Statuts, institution: str) -> Association:
    return lire_institution(Association, dossier, statuts, institution)
