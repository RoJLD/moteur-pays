"""Aid paid once a year for a campaign: when to ask, what a late request loses, an advance, a check, the balance.

The amount comes from the request and its dated rules. The European Union, the State or a region may be the one that pays.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

from modules.demarches.dossier import ACCORDE, Dossier
from modules.demarches.droit import examiner
from modules.reglement import Calendrier, Delai, Irregularite, construire, lire_delai, lire_fiche, lire_part
from modules.versements.creance import CENTIME, Creance, ReglesCreance
from modules.versements.flux import Mouvement


@dataclass(frozen=True)
class Tranche:
    nom: str
    jour: date
    part: Fraction  # of what is due, all the earlier ones included

    def __post_init__(self):
        object.__setattr__(self, "part", lire_part(self.part))


@dataclass(frozen=True)
class Campagne:
    nom: str
    source: str
    ouverture: date
    limite: date  # last day to ask without losing anything
    cloture: date  # last day to ask at all
    retard_par_jour: Fraction  # share lost for each working day after `limite`
    versements: tuple[Tranche, ...]
    payeur: str
    beneficiaire: str
    operation: str
    restitution: Delai  # to give back what was paid in excess
    feries: tuple[date, ...] = ()
    programme: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "retard_par_jour", lire_part(self.retard_par_jour))
        object.__setattr__(self, "feries", tuple(self.feries))
        if isinstance(self.restitution, dict):
            object.__setattr__(self, "restitution", lire_delai(self.restitution, "restitution"))
        tranches = tuple(construire(Tranche, t, "versements") if isinstance(t, dict) else t for t in self.versements)
        object.__setattr__(self, "versements", tranches)
        if not self.ouverture <= self.limite <= self.cloture:
            raise ValueError("`ouverture`, `limite` and `cloture` follow each other")
        if [t.jour for t in tranches] != sorted(t.jour for t in tranches) or not tranches or tranches[-1].part != 1:
            raise ValueError("`versements` follow each other, and the last one pays all that is left")

    def reduction(self, depot: date) -> Fraction:
        """The share a request loses for coming late."""
        if depot < self.ouverture:
            raise Irregularite(f"Les demandes ouvrent le {self.ouverture:%d/%m/%Y}")
        if depot > self.cloture:
            raise Irregularite(f"Les demandes sont closes depuis le {self.cloture:%d/%m/%Y}")
        calendrier = Calendrier(frozenset(self.feries))
        retard = sum(calendrier.ouvre(self.limite + timedelta(days=n)) for n in range(1, (depot - self.limite).days + 1))
        return min(Fraction(1), retard * self.retard_par_jour)


def lire_campagne(chemin: Path) -> Campagne:
    return construire(Campagne, lire_fiche(chemin), chemin.name)


class Aide:
    """What one farm is paid for a campaign, once its request is granted."""

    def __init__(self, campagne: Campagne, dossier: Dossier):
        decision = next((e for e in dossier.evenements if e["genre"] == "décision"), None)
        if decision is None or dossier.etat(decision["jour"]).statut != ACCORDE:
            raise Irregularite("Rien ne se verse sans une décision d'accord")
        self.campagne, self.dossier = campagne, dossier
        self.depot = next(e for e in dossier.evenements if e["genre"] == "dépôt")["jour"]
        self.reduction = campagne.reduction(self.depot)
        self.du = self._reduit(decision["montant"])
        self.jour = decision["jour"]
        self.verses: list[tuple[date, str, float]] = []
        self.controles: list[dict] = []

    def _reduit(self, montant: float) -> float:
        return round(montant * float(1 - self.reduction), 2)

    @property
    def verse(self) -> float:
        return round(sum(m for *_, m in self.verses), 2)

    def _avancer(self, jour: date) -> None:
        if jour < self.jour:
            raise Irregularite("Un événement ne peut pas être daté avant le précédent")
        self.jour = jour

    def controler(self, jour: date, constat: dict, motif: str, auteur: str) -> None:
        """What was found on the spot replaces the answers, and the aid is worked out again by the same rules.

        Penalties on top of the correction, for a false statement, are not covered.
        """
        if not motif.strip() or not auteur.strip():
            raise Irregularite("Un contrôle dit ce qui a été constaté, et par qui")
        reponses = next(e for e in self.dossier.evenements if e["genre"] == "dépôt")["reponses"] | constat
        if inconnus := set(constat) - {c.code for c in self.dossier.demarche.champs}:
            raise Irregularite(f"Champ inconnu : {', '.join(sorted(inconnus))}")
        self._avancer(jour)
        revu = self._reduit(examiner(self.dossier.demarche.droit, reponses, self.depot).montant)
        self.controles.append({"jour": jour, "avant": self.du, "apres": revu, "motif": motif, "auteur": auteur})
        self.du = revu

    def payer(self, jour: date) -> list[tuple[date, str, float]]:
        """Pay each instalment whose day has come. Running it twice pays once."""
        self._avancer(jour)
        faits, deja = [], {nom for _, nom, _ in self.verses}
        for t in self.campagne.versements:
            montant = round(self.du * float(t.part) - self.verse, 2)
            if t.jour <= jour and t.nom not in deja and montant >= CENTIME:
                faits.append((jour, t.nom, montant))
                self.verses.append(faits[-1])
        return faits

    def reclamer(self, jour: date) -> Creance:
        """What the farm gives back when a check finds that it was paid too much."""
        self._avancer(jour)
        if (trop := round(self.verse - self.du, 2)) < CENTIME:
            raise Irregularite("Rien n'a été versé en trop")
        c = self.campagne
        regles = ReglesCreance(c.payeur, c.beneficiaire, c.operation, c.restitution, programme=c.programme)
        return Creance(regles, f"{c.nom} : trop-perçu", trop, jour)

    def mouvements(self) -> list[Mouvement]:
        c = self.campagne
        return [Mouvement(j, c.payeur, c.beneficiaire, c.operation, m, c.nom, c.programme) for j, _, m in self.verses]
