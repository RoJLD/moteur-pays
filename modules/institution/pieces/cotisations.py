"""Fees: called for a period, paid in full or in part, reminded, renewed, and set by the general meeting."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import ClassVar

from modules.comptabilite.regles import RECETTE
from modules.institution.institution import d_un_bloc
from modules.institution.pieces.encaissements import Don, Encaissements, le_jour
from modules.institution.statuts import StatutsInstitution
from modules.reglement import Delai, Irregularite

TARIFS = "tarifs"
TRENTE_JOURS, AUCUN_DELAI = Delai(jours=30), Delai()


@dataclass(frozen=True)
class Tarif:
    nom: str
    montant: int | str  # exact: 40 or "12.50"
    age_min: int | None = None
    age_max: int | None = None
    organisation: bool = False  # for an organisation, not a person
    libre: bool = False  # the member may give more

    @property
    def selon_age(self) -> bool:
        return self.age_min is not None or self.age_max is not None


@dataclass(frozen=True)
class Periode:
    """What a fee covers."""

    mois: int = 12
    debut: tuple[int, int] | None = None  # month and day it starts for all; None, the day each member joins

    def __post_init__(self):
        if type(self.mois) is not int or self.mois < 1:
            raise ValueError("a period lasts a whole number of months")
        if self.debut is not None:
            object.__setattr__(self, "debut", tuple(self.debut))
            date(2001, *self.debut)
            if 12 % self.mois:
                raise ValueError("periods that start on a fixed day must fit in a year")

    def fin(self, debut: date) -> date:
        """The first day after it."""
        return Delai(mois=self.mois).fin(debut)

    def contenant(self, jour: date) -> date:
        """The first day of the period of someone who joins that day."""
        if self.debut is None:
            return jour
        debut = date(jour.year - 1, *self.debut)
        while (suivant := self.fin(debut)) <= jour:
            debut = suivant
        return debut


@dataclass(frozen=True, kw_only=True)
class StatutsCotisations(StatutsInstitution):
    COMPTES_EN_PLUS: ClassVar[tuple[str, ...]] = ("cotisations",)
    DELAIS_EN_PLUS: ClassVar[tuple[str, ...]] = ("echeance", "tolerance")

    tarifs: dict[str, Tarif]
    periode: Periode = Periode()
    echeance: Delai = TRENTE_JOURS
    tolerance: Delai = AUCUN_DELAI
    relances: tuple[int, ...] = ()
    appel_comptabilise: bool = False

    def __post_init__(self):
        self._objets("tarifs", Tarif)
        self._objet("periode", Periode)
        object.__setattr__(self, "relances", tuple(sorted(self.relances)))
        super().__post_init__()

    def _verifier(self) -> None:
        if not self.tarifs:
            raise ValueError("fees need at least one rate, even of 0")
        super()._verifier()
        for code in self.tarifs:
            self.montant(code)

    def _selon_age(self) -> bool:
        return super()._selon_age() or any(t.selon_age for t in self.tarifs.values())

    def montant(self, tarif: str) -> int:
        if (m := self.regles_comptables.lire_montant(self.tarifs[tarif].montant)) < 0:
            raise ValueError(f"tarifs.{tarif}: a fee is not negative")
        return m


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


class Cotisations(Encaissements):
    POINTS_EN_PLUS: ClassVar[dict] = {TARIFS: (("montants", "depuis"), ())}
    ENTREE_EN_PLUS: ClassVar[dict[str, bool]] = {"tarif": True, "montant": False}

    def __init__(self, statuts: StatutsCotisations, institution: str):
        super().__init__(statuts, institution)
        self.appels: dict[str, Appel] = {}
        self.montants: list[tuple[date, dict[str, int]]] = [(date.min, {t: statuts.montant(t) for t in statuts.tarifs})]

    # --- Members

    def _registre_voulu(self, entree: Mapping) -> str | None:
        if (tarif := entree["tarif"]) not in self.statuts.tarifs:
            raise Irregularite(f"Tarif inconnu : {tarif}. Prévus : {', '.join(self.statuts.tarifs)}")
        return "organisations" if self.statuts.tarifs[tarif].organisation else "personnes"

    def _refus_de_fiche(self, entree: Mapping) -> str:
        return f"Le tarif « {self.statuts.tarifs[entree['tarif']].nom} » ne convient pas à cette fiche"

    def _accueillir(self, jour: date, membre: str, entree: Mapping, auteur: str) -> None:
        super()._accueillir(jour, membre, entree, auteur)
        self._appeler(jour, membre, entree["tarif"], self.statuts.periode.contenant(jour), entree.get("montant"), auteur)

    def _a_regler(self, membre: str, jour: date) -> str | None:
        """A period paid by that day must still cover it, tolerance included."""
        paye = any(
            a.debut <= jour and a.paye(jour) and jour <= self.statuts.tolerance.fin(a.fin - timedelta(days=1))
            for a in self.appels.values()
            if a.membre == membre
        )
        return super()._a_regler(membre, jour) if paye else "cotisation à régler"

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

    def _a_versement(self, c: dict, jour: date) -> None:
        jour = le_jour(c, jour)
        self.appels[c["appel"]].versements.append((jour, c["montant"]))
        self.dons.append(Don(jour, c["membre"], c["montant"], c["piece"], c["appel"]))

    def _reprendre(self, don: Don, jour: date) -> None:
        super()._reprendre(don, jour)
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

    # --- What the general meeting decides, and what waits

    def _dire(self, point: dict) -> list[str]:
        if point["genre"] != TARIFS:
            return super()._dire(point)
        r, depuis = self.comptes.regles, date.fromisoformat(str(point["depuis"]))
        montants = [
            f"{self.statuts.tarifs[k].nom if k in self.statuts.tarifs else k} : {r.ecrire_montant(r.lire_montant(m))}"
            for k, m in point["montants"].items()
        ]
        return [f"Cotisations à partir du {depuis:%d/%m/%Y} :", *montants]

    def _decider_autre(self, point: dict, jour: date, auteur: str, acte: str) -> str | None:
        if point["genre"] != TARIFS:
            return super()._decider_autre(point, jour, auteur, acte)
        if inconnus := set(point["montants"]) - set(self.statuts.tarifs):
            raise Irregularite(f"Tarif inconnu : {', '.join(sorted(inconnus))}")
        montants = {k: self.comptes.regles.lire_montant(v) for k, v in point["montants"].items()}
        if min(montants.values()) < 0:
            raise Irregularite("Une cotisation n'est pas négative")
        self._noter(jour, "tarifs", auteur, montants=montants, depuis=point["depuis"], acte=acte)
        return "Cotisations fixées"

    def _a_tarifs(self, c: dict, jour: date) -> None:
        self.montants = sorted([*self.montants, (date.fromisoformat(c["depuis"]), c["montants"])], key=lambda x: x[0])

    def _taches(self, jour: date) -> list[tuple[date | None, str]]:
        taches = super()._taches(jour)
        if dus := self.relances(jour):
            taches.append((None, f"Relancer {len(dus)} cotisation(s) en retard"))
        appelees: dict[str, date] = {}
        for a in self.appels.values():
            if not a.annule:
                appelees[a.membre] = max(a.fin, appelees.get(a.membre, date.min))
        if n := sum(appelees.get(m, date.min) <= jour for m in self.membres(jour)):
            taches.append((None, f"Appeler la nouvelle cotisation de {n} membre(s)"))
        return taches
