"""Everyday services: the school canteen, after-school care, a hall to book, and one bill a month for each family."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import ClassVar

from modules.agents.journal import Autorise, Journal
from modules.comptabilite.livre import Comptes
from modules.comptabilite.regles import RECETTE, ReglesComptables
from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche

REGLES = Path(__file__).parent.parent.parent / "regles" / "quotidien"
Tarif = tuple[tuple[int, object], ...]  # (income index from which it applies, price)

UN_AN = Delai(mois=12)


def lire_tarif(tranches: Iterable) -> Tarif:
    lues = tuple((s, p) for s, p in tranches)
    if not lues or lues[0][0] != 0 or [s for s, _ in lues] != sorted({s for s, _ in lues}):
        raise ValueError("prices start at an index of 0 and thresholds rise")
    return lues


@dataclass(frozen=True)
class Service:
    nom: str
    unite: str  # what one pays for: a meal, an evening, a day
    compte: str
    tarif: Tarif
    places: int | None = None
    reservable: bool = False  # booked by one person at a time, rather than attended
    jours: tuple[int, ...] = (0, 1, 2, 3, 4)  # open, Monday is 0

    def __post_init__(self):
        object.__setattr__(self, "tarif", lire_tarif(self.tarif))
        object.__setattr__(self, "jours", tuple(self.jours))


@dataclass(frozen=True)
class ReglesServices:
    nom: str
    source: str
    services: dict[str, Service]
    facture_minimum: int | str = 0  # less than this waits for the next bill
    revision: tuple[int, int] = (9, 1)  # month and day when incomes are asked again
    conservation: Delai = UN_AN  # after the last thing written about a family

    def __post_init__(self):
        lus = {k: construire(Service, v, f"services.{k}") for k, v in self.services.items()}
        object.__setattr__(self, "services", lus)
        date(2001, *self.revision)
        if isinstance(self.conservation, dict):
            object.__setattr__(self, "conservation", lire_delai(self.conservation, "conservation"))


def lire_regles_services(chemin: Path | str) -> ReglesServices:
    chemin = Path(chemin) if str(chemin).endswith(".toml") else REGLES / f"{chemin}.toml"
    return construire(ReglesServices, lire_fiche(chemin), chemin.name)


@dataclass
class Compte:
    """What a family uses. Without its income index, it pays the full price."""

    quotients: list[tuple[date, int]] = field(default_factory=list)
    inscrits: dict[str, set[str]] = field(default_factory=dict)  # service to the persons it signed up
    lignes: list[tuple[date, str, int]] = field(default_factory=list)  # not billed yet: day, service, amount


class Services(Journal):
    GESTES: ClassVar[dict[str, str]] = {
        "services": "inscrire et pointer les usagers",
        "tarifs": "fixer les tarifs",
        "facturer": "facturer les services",
    }

    def __init__(self, regles: ReglesServices, comptables: ReglesComptables, autorise: Autorise | None = None):
        super().__init__(autorise)
        self.regles, self.comptables = regles, comptables
        self.familles: dict[str, Compte] = {}
        self.tarifs: dict[str, list[tuple[date, Tarif]]] = {k: [(date.min, s.tarif)] for k, s in regles.services.items()}
        self.presences: dict[tuple[str, date], list[str]] = {}
        self.reservations: dict[tuple[str, date], str] = {}
        for s in regles.services.values():
            comptables.nom_compte(s.compte)
            for _, prix in s.tarif:
                comptables.lire_montant(prix)

    def _service(self, code: str, reservable: bool) -> Service:
        s = self.regles.services.get(code)
        if s is None or s.reservable != reservable:
            raise Irregularite(f"Service inconnu, ou qui ne s'utilise pas ainsi : {code}")
        return s

    def fixer(self, jour: date, service: str, tranches: Iterable, depuis: date, acte: str, auteur: str) -> None:
        """New prices from a day on, as the assembly decided. Days already recorded keep theirs."""
        if service not in self.regles.services:
            raise Irregularite(f"Service inconnu : {service}")
        lues = lire_tarif(tranches)
        if any(self.comptables.lire_montant(p) < 0 for _, p in lues):
            raise Irregularite("Un tarif n'est pas négatif")
        self._noter(
            "tarifs",
            "tarif",
            service,
            jour,
            auteur,
            tranches=[[s, str(p)] for s, p in lues],
            depuis=depuis.isoformat(),
            acte=acte,
        )

    def _a_tarif(self, code: str, c: dict, jour: date) -> None:
        nouveau = (date.fromisoformat(c["depuis"]), lire_tarif(c["tranches"]))
        self.tarifs[code] = sorted([*self.tarifs[code], nouveau], key=lambda x: x[0])

    def declarer_quotient(self, jour: date, famille: str, quotient: int, auteur: str) -> None:
        """The family's income index, good until the yearly review."""
        if type(quotient) is not int or quotient < 0:
            raise Irregularite("Un quotient familial est un nombre entier")
        self._noter("services", "quotient", famille, jour, auteur, quotient=quotient)

    def _a_quotient(self, code: str, c: dict, jour: date) -> None:
        self.familles.setdefault(code, Compte()).quotients.append((jour, c["quotient"]))

    def quotient(self, famille: str, jour: date) -> int | None:
        revision = date(jour.year, *self.regles.revision)
        debut = revision if revision <= jour else date(jour.year - 1, *self.regles.revision)
        siens = self.familles[famille].quotients if famille in self.familles else []
        # One given in the two months before the review is for the year that starts.
        return next((q for j, q in reversed(siens) if debut - timedelta(days=60) <= j <= jour), None)

    def prix(self, service: str, famille: str, jour: date) -> int:
        tranches = next(t for depuis, t in reversed(self.tarifs[service]) if depuis <= jour)
        q = self.quotient(famille, jour)
        prix = tranches[-1][1] if q is None else next(p for s, p in reversed(tranches) if s <= q)
        return self.comptables.lire_montant(prix)

    def inscrire(self, jour: date, service: str, personne: str, famille: str, auteur: str) -> None:
        self._service(service, False)
        if self.famille_de(service, personne):
            raise Irregularite("Cette personne est déjà inscrite à ce service")
        self._noter("services", "inscription", famille, jour, auteur, service=service, personne=personne)

    def _a_inscription(self, code: str, c: dict, jour: date) -> None:
        self.familles.setdefault(code, Compte()).inscrits.setdefault(c["service"], set()).add(c["personne"])

    def desinscrire(self, jour: date, service: str, personne: str, auteur: str) -> None:
        if (famille := self.famille_de(service, personne)) is None:
            raise Irregularite("Cette personne n'est pas inscrite à ce service")
        self._noter("services", "fin", famille, jour, auteur, service=service, personne=personne)

    def _a_fin(self, code: str, c: dict, jour: date) -> None:
        self.familles[code].inscrits[c["service"]].discard(c["personne"])

    def famille_de(self, service: str, personne: str) -> str | None:
        return next((f for f, x in self.familles.items() if personne in x.inscrits.get(service, ())), None)

    def pointer(self, jour: date, service: str, presents: Iterable[str], auteur: str) -> int:
        """Who came that day. Returns how many. It is written once: a mistake is corrected with `corriger`."""
        s, presents = self._service(service, False), sorted(set(presents))
        if jour.weekday() not in s.jours:
            raise Irregularite(f"{s.nom} : fermé ce jour-là")
        if (service, jour) in self.presences:
            raise Irregularite("La liste de ce jour est déjà faite")
        if s.places is not None and len(presents) > s.places:
            raise Irregularite(f"{s.nom} : {s.places} places")
        familles = {p: self.famille_de(service, p) for p in presents}
        if absentes := [p for p, f in familles.items() if f is None]:
            raise Irregularite(f"Non inscrits : {', '.join(absentes)}")
        prix = {f: self.prix(service, f, jour) for f in set(familles.values())}
        self._noter("services", "liste", service, jour, auteur, nombre=len(presents))
        for p, f in familles.items():
            self._noter("services", "presence", f, jour, auteur, service=service, personne=p, prix=prix[f])
        return len(presents)

    def _a_liste(self, code: str, c: dict, jour: date) -> None:
        self.presences[code, jour] = []

    def _a_presence(self, code: str, c: dict, jour: date) -> None:
        self.presences[c["service"], jour].append(c["personne"])
        self.familles[code].lignes.append((jour, c["service"], c["prix"]))

    def corriger(self, jour: date, famille: str, service: str, montant, motif: str, auteur: str) -> None:
        """Add or take away an amount on the next bill, and say why."""
        if service not in self.regles.services or not motif.strip():
            raise Irregularite("Une correction porte sur un service connu et dit pourquoi")
        m = self.comptables.lire_montant(montant)
        self._noter("facturer", "correction", famille, jour, auteur, service=service, montant=m, motif=motif)

    def _a_correction(self, code: str, c: dict, jour: date) -> None:
        self.familles.setdefault(code, Compte()).lignes.append((jour, c["service"], c["montant"]))

    def reserver(self, jour: date, service: str, le: date, famille: str, auteur: str) -> int:
        """Book a hall for a day. Returns its price, which goes on the next bill."""
        s = self._service(service, True)
        if le < jour or le.weekday() not in s.jours:
            raise Irregularite("Ce jour est passé, ou le lieu est fermé")
        if (service, le) in self.reservations:
            raise Irregularite(f"{s.nom} : déjà réservé le {le:%d/%m/%Y}")
        prix = self.prix(service, famille, le)
        self._noter("services", "reservation", famille, jour, auteur, service=service, le=le.isoformat(), prix=prix)
        return prix

    def _a_reservation(self, code: str, c: dict, jour: date) -> None:
        le = date.fromisoformat(c["le"])
        self.reservations[c["service"], le] = code
        self.familles.setdefault(code, Compte()).lignes.append((le, c["service"], c["prix"]))

    def liberer(self, jour: date, service: str, le: date, auteur: str) -> None:
        """Cancel a booking before its day: nothing is owed."""
        famille = self.reservations.get((service, le))
        if famille is None or le <= jour:
            raise Irregularite("Aucune réservation à annuler, ou il est trop tard")
        if not any(j == le and s == service for j, s, _ in self.familles[famille].lignes):
            raise Irregularite("Cette réservation est déjà facturée")
        self._noter("services", "annulation", famille, jour, auteur, service=service, le=le.isoformat())

    def _a_annulation(self, code: str, c: dict, jour: date) -> None:
        le = date.fromisoformat(c["le"])
        del self.reservations[c["service"], le]
        lignes = self.familles[code].lignes
        lignes.remove(next(x for x in lignes if x[0] == le and x[1] == c["service"]))

    # --- Forgetting

    def a_effacer(self, jour: date) -> list[str]:
        """Families that use nothing, owe nothing, and about whom nothing was written for long enough."""
        dernier = {e["code"]: date.fromisoformat(e["jour"]) for e in self.journal}
        return [
            f for f, x in self.familles.items()
            if not any(x.inscrits.values()) and not x.lignes and self.regles.conservation.fin(dernier[f]) < jour
            and not any(qui == f and le >= jour for (_, le), qui in self.reservations.items())
        ]  # fmt: skip

    def effacer(self, jour: date, famille: str, auteur: str) -> None:
        if famille not in self.a_effacer(jour):
            raise Irregularite("Ce dossier est introuvable, en cours, ou encore à conserver")
        self._oublier("services", famille, jour, auteur)

    def _a_effacement(self, code: str, c: dict, jour: date) -> None:
        self.familles.pop(code, None)
        self.reservations = {k: f for k, f in self.reservations.items() if f != code}

    # --- Bills

    def a_facturer(self, jusqu_au: date) -> dict[str, dict[str, int]]:
        """What each family owes, by account, up to a day. Small amounts wait, and so does money owed to the family."""
        plancher, dus = self.comptables.lire_montant(self.regles.facture_minimum), {}
        for famille, x in self.familles.items():
            par_compte: dict[str, int] = {}
            for jour, service, m in x.lignes:
                if jour <= jusqu_au:
                    compte = self.regles.services[service].compte
                    par_compte[compte] = par_compte.get(compte, 0) + m
            if sum(par_compte.values()) >= max(plancher, 1) and min(par_compte.values()) >= 0:
                dus[famille] = {k: m for k, m in par_compte.items() if m}
        return dus

    def facturer(self, comptes: Comptes, jour: date, jusqu_au: date, auteur: str) -> dict[str, list[str]]:
        """Send what is owed to the books: a bill for each family and account. Returns their numbers."""
        if jusqu_au > jour:
            raise Irregularite("On facture ce qui a eu lieu")
        numeros: dict[str, list[str]] = {}
        for famille, par_compte in self.a_facturer(jusqu_au).items():
            for compte, m in par_compte.items():
                exact = Decimal(m).scaleb(-comptes.regles.decimales)
                libelle = f"Services jusqu'au {jusqu_au:%d/%m/%Y}"
                numero = comptes.ordonner(jour, RECETTE, compte, exact, famille, libelle, f"Facture {famille}", auteur)
                numeros.setdefault(famille, []).append(numero)
            self._noter(
                "facturer",
                "facture",
                famille,
                jour,
                auteur,
                jusqu_au=jusqu_au.isoformat(),
                factures=numeros[famille],
                detail=par_compte,
            )
        return numeros

    def _a_facture(self, code: str, c: dict, jour: date) -> None:
        fin = date.fromisoformat(c["jusqu_au"])
        self.familles[code].lignes = [x for x in self.familles[code].lignes if x[0] > fin]


def en_mots(comptables: ReglesComptables, service: Service, tranches: Tarif) -> Mapping[str, str]:
    """Prices as one reads them in a decision."""
    lus = {}
    for i, (seuil, prix) in enumerate(tranches):
        suite = f" et moins de {tranches[i + 1][0]}" if i + 1 < len(tranches) else ""
        quand = f"quotient de {seuil}{suite}" if len(tranches) > 1 else "pour tous"
        lus[quand] = f"{comptables.ecrire_montant(comptables.lire_montant(prix))} par {service.unite}"
    return lus
