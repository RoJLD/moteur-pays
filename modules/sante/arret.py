"""Sick pay once it is granted: the days not paid, those that are, a payment every so many days, extensions and the way back."""

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from modules.demarches.dossier import ACCORDE, Dossier
from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche
from modules.versements.flux import MENAGES, Mouvement

JOUR = timedelta(days=1)


@dataclass(frozen=True)
class ReglesArret:
    nom: str
    source: str
    carence: int  # first days, not paid
    versement: int
    premiere: int
    prolongation: int
    maximum: Delai
    maximum_longue: Delai
    payeur: str
    operation: str
    programme: str | None = None

    def __post_init__(self):
        for x in ("maximum", "maximum_longue"):
            if isinstance(v := getattr(self, x), dict):
                object.__setattr__(self, x, lire_delai(v, x))
        if self.carence < 0 or min(self.versement, self.premiere, self.prolongation) < 1:
            raise ValueError("`carence` is 0 or more, the other numbers of days 1 or more")


def lire_arret(chemin: Path) -> ReglesArret:
    return construire(ReglesArret, lire_fiche(chemin), chemin.name)


class Arret:
    """One stop, from its first day. `deja` counts the days already paid for over the last three years by other stops."""

    def __init__(self, regles: ReglesArret, dossier: Dossier, longue: bool = False, deja: int = 0):
        decision = next((e for e in dossier.evenements if e["genre"] == "décision"), None)
        if decision is None or dossier.etat(decision["jour"]).statut != ACCORDE:
            raise Irregularite("Rien ne se verse sans une décision d'accord")
        reponses = next(e for e in dossier.evenements if e["genre"] == "dépôt")["reponses"]
        self.regles, self.par_jour, self.decide_le = regles, decision["montant"], decision["jour"]
        self.debut, self.fin = reponses["debut"], reponses["fin"]
        delai = regles.maximum_longue if longue else regles.maximum
        self.limite = delai.fin(self.debut) - JOUR * (1 + deja)
        self._mesurer(self.debut, self.fin, regles.premiere)
        self.verses: list[tuple[date, date, date, float]] = []  # day of payment, first and last days paid, amount

    @staticmethod
    def _mesurer(debut: date, fin: date, plus: int) -> None:
        if fin < debut:
            raise Irregularite("Un arrêt ne finit pas avant de commencer")
        if (fin - debut).days + 1 > plus:
            raise Irregularite(f"Une prescription ne dépasse pas {plus} jours ici : le médecin peut la prolonger ensuite")

    def prolonger(self, fin: date) -> None:
        self._mesurer(self.fin + JOUR, fin, self.regles.prolongation)
        self.fin = fin

    def reprendre(self, jour: date) -> None:
        """Back to work earlier than planned. Days already paid are not taken back here."""
        if not self.debut < jour <= self.fin:
            raise Irregularite("La reprise tombe pendant l'arrêt")
        if self.verses and self.verses[-1][2] >= jour:
            raise Irregularite("Des jours après la reprise sont déjà payés : c'est un trop-perçu à traiter à part")
        self.fin = jour - JOUR

    def payer(self, jour: date) -> list[tuple[date, date, date, float]]:
        """Pay the periods that are over. The last one is shorter. Running it twice pays once."""
        if jour < self.decide_le:
            raise Irregularite("Rien ne se verse avant la décision")
        faits, dernier = [], min(self.fin, self.limite)
        de = self.verses[-1][2] + JOUR if self.verses else self.debut + JOUR * self.regles.carence
        while de <= dernier:
            a = min(de + JOUR * (self.regles.versement - 1), dernier)
            if a >= jour:
                break
            faits.append((jour, de, a, round(self.par_jour * ((a - de).days + 1), 2)))
            de = a + JOUR
        self.verses += faits
        return faits

    def mouvements(self) -> list[Mouvement]:
        r = self.regles
        return [Mouvement(j, r.payeur, MENAGES, r.operation, m, r.nom, r.programme) for j, *_, m in self.verses]
