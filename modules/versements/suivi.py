"""From the decision to the money: what is due each month, what was paid, and what must be given back.

Nothing here names a country or a benefit. A file of `regles/versements/` says who pays, on which day, how long an answer holds
and how an overpayment is recovered. What is due is worked out again whenever new answers come in, for past months too: the
difference is paid on top, or becomes an overpayment that can be contested, waived, given back, or held back month by month.

Months are whole ones: nobody is paid for half a month, except on the last days of a benefit counted in days.
"""

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

from modules.demarches.dossier import ACCORDE, Dossier
from modules.demarches.droit import Droit, examiner
from modules.registres.champs import erreurs
from modules.reglement import Delai, Irregularite, construire, lire_delai, lire_fiche
from socle.grand_livre import Ecriture

DEMANDE, SUIVANT, DATE = "mois de la demande", "mois suivant", "date demandée"
JOURS_PAR_MOIS = 30
CENTIME = 0.005
MENAGES = "S1M"


def ajouter(mois: date, n: int) -> date:
    rang = 12 * mois.year + mois.month - 1 + n
    return date(rang // 12, rang % 12 + 1, 1)


def ecart_en_mois(a: date, b: date) -> int:
    return 12 * (b.year - a.year) + b.month - a.month


@dataclass(frozen=True)
class ReglesVersement:
    nom: str
    source: str
    demarche: str  # the file of regles/demarches that grants it
    payeur: str  # code of the institution whose money it is
    debut: str  # first month paid: the one of the request, the next, or the one of the day asked for
    jour: int  # day of the month when it is paid
    decalage: int = 1  # months between the month due and its payment
    declaration: int | None = None  # months an answer holds; then nothing is paid until a new one. None: until it changes
    duree: str | None = None  # the rule that gives the number of days it lasts
    operation: str = "D62"
    programme: str | None = None  # code of the payer's own list of programmes
    retenue: Droit | None = None  # what may be held back each month; without it, only what was agreed
    avant_retenue: Delai = field(default_factory=Delai)  # from the notice of an overpayment to the first deduction
    prescription: Delai | None = None  # how far back a month can be corrected
    suspensif: bool = True  # contesting an overpayment stops the deductions

    def __post_init__(self):
        for x in ("avant_retenue", "prescription"):
            if isinstance(valeur := getattr(self, x), dict):
                object.__setattr__(self, x, lire_delai(valeur, x))
        if isinstance(self.retenue, dict):
            object.__setattr__(self, "retenue", construire(Droit, self.retenue, "retenue"))
        if self.debut not in (DEMANDE, SUIVANT, DATE):
            raise ValueError(f"unknown start: {self.debut}, choose among {DEMANDE}, {SUIVANT}, {DATE}")
        if not 1 <= self.jour <= 28:
            raise ValueError("`jour` is a day that every month has, from 1 to 28")
        if self.decalage < 0 or (self.declaration is not None and self.declaration < 1):
            raise ValueError("`decalage` is 0 or more, and `declaration` 1 or more")


def lire_versement(chemin: Path) -> ReglesVersement:
    return construire(ReglesVersement, lire_fiche(chemin), chemin.name)


class Suivi:
    """The payments of one granted request. Like the request itself, it is the list of what happened."""

    def __init__(self, regles: ReglesVersement, dossier: Dossier):
        self.regles, self.dossier, self.droit = regles, dossier, dossier.demarche.droit
        self.evenements: list[dict] = []
        if self.droit is None:
            raise ValueError("a benefit is paid from a procedure that has a `droit`")
        if regles.retenue:
            regles.retenue.verifier(dossier.demarche.champs)
        decision = next((e for e in dossier.evenements if e["genre"] == "décision"), None)
        if decision is None or dossier.etat(decision["jour"]).statut != ACCORDE:
            raise Irregularite("Rien ne se verse sans une décision d'accord")
        self.decision = decision
        depot = next(e for e in dossier.evenements if e["genre"] == "dépôt")
        self._demande = depot["reponses"]
        if regles.debut == DATE:
            if not self.droit.au:
                raise ValueError(f"`debut` = {DATE} needs a procedure whose `droit` has `au`")
            self.debut = self._demande[self.droit.au].replace(day=1)
        else:
            self.debut = ajouter(depot["jour"], regles.debut == SUIVANT)

    def _noter(self, jour: date, genre: str, **contenu) -> dict:
        dernier = self.evenements[-1]["jour"] if self.evenements else self.decision["jour"]
        if jour < dernier:
            raise Irregularite("Un événement ne peut pas être daté avant le précédent")
        self.evenements.append({"jour": jour, "genre": genre} | contenu)
        return self.evenements[-1]

    def _tous(self, *genres: str) -> list[dict]:
        return [e for e in self.evenements if e["genre"] in genres]

    # --- What is due

    def _reponses(self, mois: date) -> tuple[dict, date]:
        """The answers that hold for a month, as known today, and the month they were given for."""
        valables = [(self._demande, self.debut)]
        valables += [(e["reponses"], e["depuis"]) for e in self._tous("déclaration") if e["depuis"] <= mois]
        return max(reversed(valables), key=lambda x: x[1])  # for the same month, the last one given

    def _fin(self) -> date | None:
        return min((e["mois"] for e in self._tous("fin")), default=None)

    def _jours(self, mois: date) -> int:
        """The days still paid that month, for a benefit counted in days."""
        if not self.regles.duree:
            return JOURS_PAR_MOIS
        duree = examiner(replace(self.droit, resultat=self.regles.duree, conditions=()), self._demande, self.debut).montant
        return max(0, min(JOURS_PAR_MOIS, int(duree) - JOURS_PAR_MOIS * ecart_en_mois(self.debut, mois)))

    def du(self, mois: date) -> float | None:
        """What is due for a month, by its own rules and the answers known today. None while a new answer is awaited."""
        if mois != mois.replace(day=1):
            raise ValueError("a month is given by its first day")
        fin = self._fin()
        if mois < self.debut or (fin and mois >= fin) or self._jours(mois) == 0:
            return 0.0
        reponses, depuis = self._reponses(mois)
        if self.regles.declaration and ecart_en_mois(depuis, mois) >= self.regles.declaration:
            return None
        if reponses is self._demande and self.decision["ecart"]:
            montant = self.decision["montant"]  # a person departed from the calculation: it holds until new answers
        else:
            montant = examiner(self.droit, reponses, mois, ecart_en_mois(self.debut, mois) + 1).montant
        return round(montant * self._jours(mois) / JOURS_PAR_MOIS, 2)

    # --- Paying

    def paiement_du(self, mois: date) -> date:
        """The day a month is paid, or the day of the decision if it came later."""
        return max(ajouter(mois, self.regles.decalage).replace(day=self.regles.jour), self.decision["jour"])

    def _verses(self) -> dict[date, float]:
        """For each month already paid, what was recognised as due: the payment, corrections included."""
        total: dict[date, float] = {}
        for e in self._tous("versement", "rappel", "trop-perçu"):
            for m, montant in e["mois"].items():
                total[m] = total.get(m, 0.0) + (-montant if e["genre"] == "trop-perçu" else montant)
        return total

    def attendue(self, jour: date) -> date | None:
        """The first month whose payment waits for a new declaration."""
        mois = self._prochain()
        return mois if self.paiement_du(mois) <= jour and self.du(mois) is None else None

    def _prochain(self) -> date:
        payes = [m for e in self._tous("versement") for m in e["mois"]]
        return ajouter(max(payes), 1) if payes else self.debut

    def payer(self, jour: date) -> list[dict]:
        """Pay every month whose day has come, less what is held back. Running it twice pays once."""
        faits = []
        while self.paiement_du(mois := self._prochain()) <= jour:
            fin = self._fin()
            du = self.du(mois)
            if du is None or (fin and mois >= fin) or self._jours(mois) == 0:
                break
            retenues = self._retenir(mois, du, jour)
            net = round(du - sum(retenues.values()), 2)
            faits.append(self._noter(jour, "versement", mois={mois: du}, retenues=retenues, net=net))
        return faits

    def _retenir(self, mois: date, du: float, jour: date) -> dict[str, float]:
        convenu = next((e["montant"] for e in reversed(self._tous("échéancier"))), None)
        if convenu is None:
            convenu = examiner(self.regles.retenue, self._reponses(mois)[0], mois).montant if self.regles.retenue else 0.0
        possible, retenues = min(du, convenu), {}
        for e in self._tous("trop-perçu"):
            code = e["code"]
            attend = jour <= self.regles.avant_retenue.fin(e["jour"]) or (self.regles.suspensif and self._conteste(code))
            if not attend and (pris := round(min(possible, self.reste(code)), 2)) >= CENTIME:
                retenues[code], possible = pris, possible - pris
        return retenues

    # --- What changes

    def declarer(self, jour: date, reponses: Mapping[str, object], depuis: date) -> dict | None:
        """New answers, true from the month of `depuis`, even a past one. Returns the correction they lead to, if any."""
        if fautes := erreurs(self.dossier.demarche.champs, dict(reponses)):
            raise Irregularite(". ".join(fautes))
        depuis = depuis.replace(day=1)
        if depuis < self.debut:
            raise Irregularite(f"Le droit commence en {self.debut:%m/%Y}")
        examiner(self.droit, reponses, depuis)  # answers that contradict each other are refused
        self._noter(jour, "déclaration", reponses=copy.deepcopy(dict(reponses)), depuis=depuis)
        return self._regulariser(jour)

    def arreter(self, jour: date, mois: date, motif: str) -> dict | None:
        """Nothing is due from that month on: a death, a move abroad, a new job."""
        if not motif.strip():
            raise Irregularite("Un arrêt dit pourquoi")
        self._noter(jour, "fin", mois=mois.replace(day=1), motif=motif)
        return self._regulariser(jour)

    def _regulariser(self, jour: date) -> dict | None:
        """Compare each month paid with what is due today. Months owed and months overpaid offset each other."""
        ecarts = {}
        for mois, verse in self._verses().items():
            paye_le = next(e["jour"] for e in self._tous("versement") if mois in e["mois"])
            if self.regles.prescription and jour > self.regles.prescription.fin(paye_le):
                continue
            du = self.du(mois)
            if du is not None and abs(du - verse) >= CENTIME:
                ecarts[mois] = round(du - verse, 2)
        total = round(sum(ecarts.values()), 2)
        if not ecarts:
            return None
        if total >= 0:
            return self._noter(jour, "rappel", mois=ecarts, net=total)
        code = f"TP-{len(self._tous('trop-perçu')) + 1}"
        return self._noter(jour, "trop-perçu", code=code, mois={m: -x for m, x in ecarts.items()}, montant=-total)

    # --- Overpayments

    def _trop_percu(self, code: str) -> dict:
        trouve = next((e for e in self._tous("trop-perçu") if e["code"] == code), None)
        if trouve is None:
            raise Irregularite(f"Trop-perçu introuvable : {code}")
        return trouve

    def _conteste(self, code: str) -> bool:
        etats = [e["genre"] for e in self._tous("contestation", "réponse") if e["code"] == code]
        return bool(etats) and etats[-1] == "contestation"

    def reste(self, code: str) -> float:
        """What is still to be given back."""
        reste = self._trop_percu(code)["montant"]
        reste -= sum(e["retenues"].get(code, 0.0) for e in self._tous("versement"))
        reste -= sum(e["montant"] for e in self._tous("remise", "remboursement", "réponse") if e["code"] == code)
        return round(reste, 2)

    def contester(self, jour: date, code: str, motif: str) -> None:
        self._trop_percu(code)
        if self._conteste(code):
            raise Irregularite("Ce trop-perçu est déjà contesté")
        self._noter(jour, "contestation", code=code, motif=motif)

    def repondre(self, jour: date, code: str, annule: float, motif: str, auteur: str) -> None:
        """Answer a contestation: `annule` is the part that was never owed, 0 if the claim fails."""
        if not self._conteste(code):
            raise Irregularite("Ce trop-perçu n'est pas contesté")
        self._reduire(jour, "réponse", code, annule, motif, auteur)

    def remettre(self, jour: date, code: str, montant: float, motif: str, auteur: str) -> None:
        """Waive a debt that is owed, because the person cannot pay it."""
        if montant <= 0:
            raise Irregularite("Une remise porte un montant")
        self._reduire(jour, "remise", code, montant, motif, auteur)

    def _reduire(self, jour: date, genre: str, code: str, montant: float, motif: str, auteur: str) -> None:
        if not motif.strip() or not auteur.strip():
            raise Irregularite("Une réponse ou une remise dit pourquoi, et porte le nom de son auteur")
        if not 0 <= montant <= self.reste(code) + CENTIME:
            raise Irregularite(f"Il reste {self.reste(code):.2f} sur ce trop-perçu")
        self._noter(jour, genre, code=code, montant=montant, motif=motif, auteur=auteur)

    def rembourser(self, jour: date, code: str, montant: float) -> None:
        if not 0 < montant <= self.reste(code) + CENTIME:
            raise Irregularite(f"Il reste {self.reste(code):.2f} sur ce trop-perçu")
        self._noter(jour, "remboursement", code=code, montant=montant)

    def convenir(self, jour: date, montant: float, auteur: str) -> None:
        """Agree on what is held back each month, instead of what the rules give."""
        if montant < 0 or not auteur.strip():
            raise Irregularite("Un échéancier porte un montant et le nom de son auteur")
        self._noter(jour, "échéancier", montant=montant, auteur=auteur)

    # --- The budget

    def mouvements(self) -> list[tuple[date, float]]:
        """The money that really moved: paid to the person, or given back with a minus sign."""
        sortie = []
        for e in self._tous("versement", "rappel", "remboursement"):
            sortie.append((e["jour"], -e["montant"] if e["genre"] == "remboursement" else e["net"]))
        return [(j, m) for j, m in sortie if abs(m) >= CENTIME]


def flux(suivis: list[Suivi]) -> list[Ecriture]:
    """All these payments as entries of the ledger, in millions, so that they can be set beside the payer's budget.

    Nobody can be found in them, only totals by year, payer and benefit; with very few people a total may still tell.
    """
    totaux: dict[tuple, float] = {}
    for s in suivis:
        r = s.regles
        for jour, montant in s.mouvements():
            cle = (jour.year, r.payeur, r.operation, r.nom, r.programme)
            totaux[cle] = totaux.get(cle, 0.0) + montant
    return [
        Ecriture(annee, payeur, MENAGES, operation, round(total, 2) / 1e6, detail=nom, programme=programme)
        for (annee, payeur, operation, nom, programme), total in sorted(totaux.items(), key=lambda x: str(x[0]))
    ]
