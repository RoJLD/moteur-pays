"""A school grant once it is granted: equal instalments over the school year, less what long unjustified absences cost."""

from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from pathlib import Path

from modules.demarches.dossier import ACCORDE, Dossier
from modules.reglement import Irregularite, construire, lire_fiche, lire_part
from modules.versements.flux import MENAGES, Mouvement


@dataclass(frozen=True)
class ReglesBourse:
    nom: str
    source: str
    versements: tuple[tuple[int, int], ...]  # month and day of each instalment, in the order of the school year
    absences: int
    retenue_par_jour: Fraction
    payeur: str
    operation: str
    programmes: dict[str, str]  # kind of school to the programme that pays

    def __post_init__(self):
        object.__setattr__(self, "versements", tuple(tuple(x) for x in self.versements))
        object.__setattr__(self, "retenue_par_jour", lire_part(self.retenue_par_jour))
        if not self.versements:
            raise ValueError("`versements` lists at least one day")
        for x in self.versements:
            date(2024, *x)


def lire_bourse(chemin: Path) -> ReglesBourse:
    return construire(ReglesBourse, lire_fiche(chemin), chemin.name)


class Bourse:
    def __init__(self, regles: ReglesBourse, dossier: Dossier, rentree: date, secteur: str):
        decision = next((e for e in dossier.evenements if e["genre"] == "décision"), None)
        if decision is None or dossier.etat(decision["jour"]).statut != ACCORDE:
            raise Irregularite("Rien ne se verse sans une décision d'accord")
        if secteur not in regles.programmes:
            raise Irregularite(f"Établissement inconnu : {secteur}. Prévus : {', '.join(regles.programmes)}")
        self.regles, self.accorde, self.decidee_le = regles, decision["montant"], decision["jour"]
        self.programme = regles.programmes[secteur]
        self.jours = [date(rentree.year + ((m, j) < (rentree.month, rentree.day)), m, j) for m, j in regles.versements]
        self.retenue, self.motifs = 0.0, []
        self.verses: list[tuple[date, int, float]] = []  # day, rank of the instalment, amount

    def retenir(self, jour: date, absences: int, motif: str, auteur: str) -> float:
        """Hold back for all the days missed since September. A person decides, says why, and may hold back nothing.

        Returns what the year loses. A later decision replaces it.
        """
        if absences <= self.regles.absences:
            raise Irregularite(f"Rien ne se retient jusqu'à {self.regles.absences} jours d'absence injustifiée")
        if not motif.strip() or not auteur.strip():
            raise Irregularite("Une retenue dit pourquoi, et qui l'a décidée")
        reste = round(self.accorde - sum(m for *_, m in self.verses), 2)
        perte = round(self.accorde * float(min(1, absences * self.regles.retenue_par_jour)), 2)
        self.retenue = min(perte, reste)  # what is already paid is not asked back
        self.motifs.append((jour, absences, motif, auteur))
        return self.retenue

    def payer(self, jour: date) -> list[tuple[date, int, float]]:
        """Pay each instalment whose day has come. Running it twice pays once. The last one settles the cents."""
        if jour < self.decidee_le:
            raise Irregularite("Rien ne se verse avant la décision")
        faits, deja, n = [], {rang for _, rang, _ in self.verses}, len(self.jours)
        for rang, prevu in enumerate(self.jours, 1):
            if prevu > jour or rang in deja:
                continue
            verse = sum(m for *_, m in self.verses)
            reste = round(self.accorde - self.retenue - verse, 2)
            part = round(self.accorde / n, 2) if rang < n else reste
            faits.append((jour, rang, max(0.0, min(part, reste))))
            self.verses.append(faits[-1])
        return faits

    def mouvements(self) -> list[Mouvement]:
        r = self.regles
        return [Mouvement(j, r.payeur, MENAGES, r.operation, m, r.nom, self.programme) for j, _, m in self.verses if m]
