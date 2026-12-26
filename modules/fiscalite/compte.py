"""The tax account of one person or firm: what was declared, corrected, asked for, paid, contested and waived.

Like a request or a payment follow-up, an account is the list of what happened to it. What is owed on any day is worked out again
from that list, so a late payment costs what it should without anyone writing it down.

Two things are never automatic: a correction and a waiver carry a name and a reason, and nobody loses the time the law gives to
answer. Interest and surcharges follow `regles/impots/`.
"""

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from modules.fiscalite.impots import AVIS, Impot, rang
from modules.registres.champs import erreurs
from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Irregularite
from modules.regles.formules import arrondi
from socle.grand_livre import Ecriture

CENTIME = 0.005
DECLAREE, CORRIGEE, OFFICE = "déclaration", "rectification", "taxation d'office"
Cle = tuple[str, str]  # (code of the tax, period)


@dataclass(frozen=True)
class Creance:
    """One amount asked for, with what decides its interest and surcharges."""

    code: str
    cle: Cle
    origine: str
    jour: date  # when it was declared or asked for
    droits: float
    limite: date  # last day to pay without a surcharge
    majoration: float  # share of the tax added for a late, missing or understated return
    taux_retard: float  # share added to what is unpaid after `limite`
    depart: date | None  # first day of the first month that bears interest; None for no interest
    arret: date | None  # its last month; None while the tax is unpaid
    part_interet: float = 1.0  # less for a mistake corrected unasked, if it is paid in time


@dataclass
class Situation:
    """What is left of a claim on a day."""

    creance: Creance
    droits: float  # after any part cancelled as never owed
    principal: float  # tax still unpaid
    majorations: float = 0.0  # surcharges and interest charged so far, waivers excluded
    interets: float = 0.0
    accessoires: float = 0.0  # what is unpaid of both
    paye: float = 0.0
    remis: float = 0.0
    majoree: bool = False  # the surcharge for late payment has been added
    vu: int = 0  # months of interest already charged
    part: float = 1.0

    @property
    def reste(self) -> float:
        return round(self.principal + self.accessoires, 2)


@dataclass
class Compte:
    redevable: str
    impots: Mapping[str, Impot]
    calendrier: Calendrier = CALENDRIER_ORDINAIRE
    evenements: list[dict] = field(default_factory=list)

    # --- The list of what happened

    def _noter(self, jour: date, genre: str, **contenu) -> dict:
        if self.evenements and jour < self.evenements[-1]["jour"]:
            raise Irregularite("Un événement ne peut pas être daté avant le précédent")
        self.evenements.append({"jour": jour, "genre": genre} | copy.deepcopy(contenu))
        return self.evenements[-1]

    def _tous(self, *genres: str, **filtres) -> list[dict]:
        return [e for e in self.evenements if e["genre"] in genres and all(e.get(k) == v for k, v in filtres.items())]

    def _un(self, genre: str, code: str) -> dict:
        if not (trouves := self._tous(genre, code=code)):
            raise Irregularite(f"Aucune {genre} sous le code {code}")
        return trouves[0]

    def _impot(self, cle: Cle) -> Impot:
        if cle[0] not in self.impots:
            raise Irregularite(f"Impôt inconnu dans ce compte : {cle[0]}")
        self.impots[cle[0]].fin(cle[1])  # a period of the wrong kind must not wait to be seen
        return self.impots[cle[0]]

    @staticmethod
    def _signe(motif: str, auteur: str) -> None:
        if not motif.strip() or not auteur.strip():
            raise Irregularite("Cette décision dit pourquoi, et porte le nom de son auteur")

    # --- Declaring

    def _declaration(self, cle: Cle) -> dict | None:
        """The last figures of a period: those declared, then as corrected."""
        return next(iter(reversed(self._tous("déclaration", "recouvrement", cle=cle))), None)

    def _calculer(self, cle: Cle, reponses: Mapping[str, object]) -> tuple[float, float]:
        impot = self._impot(cle)
        if fautes := erreurs(impot.champs, dict(reponses)):
            raise Irregularite(". ".join(fautes))
        credit = impot.calculer(reponses, cle[1], impot.credit).montant if impot.credit else 0.0
        return impot.calculer(reponses, cle[1]).montant, credit

    def _taux_retard(self, cle: Cle, jour: date) -> float:
        """What a return made on that day costs for being late, or what a missing one costs."""
        impot = self._impot(cle)
        if jour <= impot.a_declarer(cle[1], self.calendrier):
            return 0.0
        p, demande = impot.procedure, next(iter(self._tous("mise en demeure", cle=cle)), None)
        hors_delai = demande and jour > p.mise_en_demeure.fin(demande["jour"])
        return p.majoration_mise_en_demeure if hors_delai else p.majoration_retard

    def declarer(self, jour: date, code: str, periode: str, reponses: Mapping[str, object]) -> float:
        """File a return, or correct one upwards. Returns the tax it gives. Asking for less is a claim: see `reclamer`."""
        cle = (code, periode)
        impot, ancienne = self._impot(cle), self._declaration((code, periode))
        if jour <= impot.fin(periode):
            raise Irregularite("Cette période n'est pas finie")
        if self._en_cours(cle):
            raise Irregularite("Une rectification est en cours sur cette période : y répondre")
        droits, credit = self._calculer(cle, reponses)
        ecart = droits - credit - (ancienne["droits"] - ancienne["credit"] if ancienne else 0.0)
        if ancienne and ecart <= -CENTIME:
            raise Irregularite("Cette correction diminue l'impôt : c'est une réclamation")
        taux = self._taux_retard(cle, jour)
        self._noter(jour, "déclaration", cle=cle, reponses=dict(reponses), droits=droits, credit=credit, retard=taux)
        if impot.etabli == AVIS:
            return droits  # nothing is owed before the notice
        # A credit already carried or refunded, and now lost, is owed like the tax itself.
        du = ecart if ancienne else droits
        if du < CENTIME:
            return droits
        limite = impot.a_payer(periode, calendrier=self.calendrier)
        spontanee = ancienne is not None and ancienne["retard"] == 0
        self._creer(
            jour, cle, DECLAREE, du, limite,
            majoration=0.0 if spontanee else taux,
            taux_retard=impot.majoration_paiement,
            depart=_mois_suivant(limite),
            part_interet=impot.procedure.regularisation if spontanee else 1.0,
        )  # fmt: skip
        return droits

    def emettre(self, jour: date, code: str, periode: str) -> str | None:
        """The administration's notice, for a tax it works out itself. Returns the code of the claim, if anything is due."""
        cle = (code, periode)
        impot, declaration = self._impot(cle), self._declaration((code, periode))
        if impot.etabli != AVIS:
            raise Irregularite("Cet impôt se paie sans avis")
        if declaration is None:
            raise Irregularite("Rien n'est déclaré pour cette période : taxer d'office suppose de l'avoir demandé d'abord")
        deja = sum(c.droits for c in self.creances() if c.cle == cle)
        if (du := declaration["droits"] - deja) < CENTIME:
            return None
        premiere = self._tous("déclaration", cle=cle)[0]
        corrige = deja > 0 and premiere["retard"] == 0
        return self._creer(
            jour, cle, DECLAREE, du, impot.a_payer(periode, jour, self.calendrier),
            majoration=0.0 if corrige else premiere["retard"],
            taux_retard=impot.majoration_paiement,
            depart=impot.interets.apres(impot.fin(periode)) if corrige or premiere["retard"] else None,
            arret=declaration["jour"],
            part_interet=impot.procedure.regularisation if corrige else 1.0,
        )  # fmt: skip

    def _creer(self, jour: date, cle: Cle, origine: str, droits: float, limite: date, **suite) -> str:
        code = f"C-{len(self._tous('créance')) + 1}"
        creance = Creance(code, cle, origine, jour, round(droits, 2), limite, arret=suite.pop("arret", None), **suite)
        self._noter(jour, "créance", creance=creance)
        return code

    def creances(self) -> list[Creance]:
        return [e["creance"] for e in self._tous("créance")]

    def creance(self, code: str) -> Creance:
        trouvee = next((c for c in self.creances() if c.code == code), None)
        if trouvee is None:
            raise Irregularite(f"Créance introuvable : {code}")
        return trouvee

    def manquantes(self, jour: date, attendues: Sequence[Cle]) -> list[Cle]:
        """Which of these returns should have been made by now."""
        return [c for c in attendues if not self._declaration(c) and jour > self._impot(c).a_declarer(c[1], self.calendrier)]

    def mettre_en_demeure(self, jour: date, code: str, periode: str) -> date:
        """Formally ask for a missing return. Returns the last day to send it."""
        cle = (code, periode)
        if not self.manquantes(jour, [cle]):
            raise Irregularite("Cette déclaration n'est pas en retard")
        self._noter(jour, "mise en demeure", cle=cle)
        return self._impot(cle).procedure.mise_en_demeure.fin(jour)

    # --- Correcting

    def _en_cours(self, cle: Cle) -> dict | None:
        """A correction that is neither asked for nor dropped."""
        finies = {e["code"] for e in self._tous("recouvrement", "abandon")}
        return next((e for e in self._tous("proposition") if e["cle"] == cle and e["code"] not in finies), None)

    def reprise(self, code: str, periode: str) -> date:
        """The last day the administration can correct a period."""
        impot = self._impot((code, periode))
        return date(impot.fin(periode).year + impot.procedure.reprise, 12, 31)

    def proposer(
        self, jour: date, code: str, periode: str, reponses: Mapping[str, object], motif: str, auteur: str,
        manquement: str | None = None, reponse_garantie: bool = False,
    ) -> str:  # fmt: skip
        """Propose other figures than those declared, or set them when nothing was. Nothing is owed yet.

        `reponse_garantie` is for those the law protects: silence on their answer drops the correction.
        """
        cle = (code, periode)
        impot, ancienne = self._impot(cle), self._declaration((code, periode))
        p = impot.procedure
        manquement = manquement or p.bonne_foi
        if manquement not in p.majorations:
            raise ValueError(f"unknown kind {manquement}, choose among {', '.join(p.majorations)}")
        self._signe(motif, auteur)
        if self._en_cours(cle):
            raise Irregularite("Une rectification est déjà en cours sur cette période")
        if jour > self.reprise(code, periode):
            raise Irregularite(f"Cette période ne peut plus être corrigée depuis le {self.reprise(code, periode):%d/%m/%Y}")
        if ancienne is None:
            demande = next(iter(self._tous("mise en demeure", cle=cle)), None)
            if not self.manquantes(jour, [cle]):
                raise Irregularite("Cette déclaration n'est pas en retard")
            if impot.mise_en_demeure and (demande is None or jour <= p.mise_en_demeure.fin(demande["jour"])):
                raise Irregularite("Taxer d'office suppose une mise en demeure restée sans réponse")
        droits, credit = self._calculer(cle, reponses)
        avant = ancienne["droits"] - ancienne["credit"] if ancienne else 0.0
        if droits - credit - avant < CENTIME:
            raise Irregularite("Ces chiffres n'augmentent pas l'impôt : un dégrèvement suffit")
        numero = f"R-{len(self._tous('proposition')) + 1}"
        self._noter(
            jour, "proposition", code=numero, cle=cle, reponses=dict(reponses), droits=droits, credit=credit, motif=motif,
            auteur=auteur, manquement=manquement, garantie=reponse_garantie, office=ancienne is None,
        )  # fmt: skip
        return numero

    def _proposition(self, code: str) -> dict:
        e = next(iter(self._tous("proposition", code=code)), None)
        if e is None or self._en_cours(e["cle"]) is not e:
            raise Irregularite(f"Aucune rectification en cours sous le code {code}")
        return e

    def limite_observations(self, code: str) -> date:
        """The last day to answer a proposed correction."""
        e = self._un("proposition", code)
        p = self._impot(e["cle"]).procedure
        if e["office"]:
            return p.avant_office.fin(e["jour"])
        fin = p.observations.fin(e["jour"])
        return p.prorogation.fin(fin) if self._tous("prorogation", code=code) else fin

    def proroger(self, jour: date, code: str) -> date:
        """Ask for more time to answer. It is a right, as long as the first time is not over."""
        e = self._proposition(code)
        if e["office"] or jour > self.limite_observations(code) or self._tous("prorogation", code=code):
            raise Irregularite("Le délai pour demander plus de temps est passé, ou déjà utilisé")
        self._noter(jour, "prorogation", code=code)
        return self.limite_observations(code)

    def observer(self, jour: date, code: str, texte: str) -> None:
        self._proposition(code)
        if jour > self.limite_observations(code):
            raise Irregularite("Le délai pour répondre est passé : il reste la réclamation, une fois l'impôt demandé")
        if not texte.strip():
            raise Irregularite("Des observations disent ce qui est contesté")
        self._noter(jour, "observations", code=code, texte=texte)

    def repondre_observations(
        self, jour: date, code: str, motif: str, auteur: str, reponses: Mapping[str, object] | None = None
    ) -> None:
        """Answer observations: keep the correction, or replace its figures by `reponses`, never higher ones."""
        e = self._proposition(code)
        self._signe(motif, auteur)
        if not self._tous("observations", code=code):
            raise Irregularite("Il n'y a pas d'observations auxquelles répondre")
        droits, credit = self._calculer(e["cle"], reponses) if reponses is not None else (e["droits"], e["credit"])
        if droits - credit > e["droits"] - e["credit"] + CENTIME:
            raise Irregularite("Demander davantage suppose une nouvelle proposition")
        retenues = dict(reponses if reponses is not None else e["reponses"])
        self._noter(jour, "réponse", code=code, reponses=retenues, droits=droits, credit=credit, motif=motif, auteur=auteur)

    def recouvrer(self, jour: date, code: str, auteur: str) -> str | None:
        """Ask for the money of a correction. Refused before the time to answer is over, or while observations wait.

        Returns the claim, or None when nothing is left of the correction.
        """
        e = self._proposition(code)
        cle, impot = e["cle"], self._impot(e["cle"])
        p, ancienne = impot.procedure, self._declaration(e["cle"])
        observations, reponses = self._tous("observations", code=code), self._tous("réponse", code=code)
        self._signe("recouvrement", auteur)
        if observations and (not reponses or reponses[-1]["jour"] < observations[-1]["jour"]):
            if e["garantie"] and jour > p.reponse_observations.fin(observations[-1]["jour"]):
                self._noter(jour, "abandon", code=code, motif="Observations restées sans réponse")
                return None
            raise Irregularite("Des observations attendent une réponse")
        if not observations and jour <= self.limite_observations(code):
            raise Irregularite(f"Le délai pour répondre court jusqu'au {self.limite_observations(code):%d/%m/%Y}")
        retenue = reponses[-1] if reponses else e
        avant = ancienne["droits"] - ancienne["credit"] if ancienne else 0.0
        if (du := retenue["droits"] - retenue["credit"] - avant) < CENTIME:
            self._noter(jour, "abandon", code=code, motif="Rien ne reste de la rectification")
            return None
        premiere = next(iter(self._tous("déclaration", cle=cle)), None)
        retard = premiere["retard"] if premiere else self._taux_retard(cle, e["jour"])
        bonne_foi = p.majorations[e["manquement"]] == 0
        depart = self._depart_rectification(cle)
        if premiere and bonne_foi and self._toleree(cle, ancienne, retenue):
            depart = None
        limite = impot.a_payer(cle[1], jour, self.calendrier) if impot.etabli == AVIS else jour
        self._noter(
            jour, "recouvrement", code=code, cle=cle, reponses=retenue["reponses"], droits=retenue["droits"],
            credit=retenue["credit"], retard=retard, auteur=auteur,
        )  # fmt: skip
        return self._creer(
            jour, cle, CORRIGEE if premiere else OFFICE, du, limite,
            majoration=max(retard, p.majorations[e["manquement"]]),
            taux_retard=impot.majoration_paiement if impot.etabli == AVIS else 0.0,
            depart=depart,
            arret=e["jour"],
        )  # fmt: skip

    def _depart_rectification(self, cle: Cle) -> date:
        impot = self._impot(cle)
        fin = impot.fin(cle[1])
        if impot.par_exercice:
            return date(fin.year + 1, 1, 1)
        return impot.interets.apres(fin) if impot.interets else _mois_suivant(impot.a_payer(cle[1], calendrier=self.calendrier))

    def _toleree(self, cle: Cle, ancienne: dict, retenue: dict) -> bool:
        impot = self._impot(cle)
        if impot.tolerance is None:
            return False
        declaree, corrigee = (impot.calculer(e["reponses"], cle[1], impot.assiette).montant for e in (ancienne, retenue))
        return corrigee - declaree <= impot.tolerance * corrigee

    # --- Paying

    def payer(
        self, jour: date, code: str, periode: str, montant: float, creance: str | None = None, principal: bool = False
    ) -> None:
        """Pay a tax, even before it is asked for. A payment settles surcharges and interest first, unless whoever pays says
        `principal`, which the law lets them ask."""
        self._impot((code, periode))
        if montant <= 0:
            raise Irregularite("Un paiement porte un montant")
        if creance and self.creance(creance).cle != (code, periode):
            raise Irregularite("Cette créance porte sur un autre impôt")
        self._noter(jour, "paiement", cle=(code, periode), montant=montant, creance=creance, principal=principal)

    def situations(self, jour: date) -> list[Situation]:
        cles = dict.fromkeys(c.cle for c in self.creances())
        return [s for cle in cles for s in self._rejouer(cle, jour)[0]]

    def situation(self, code: str, jour: date) -> Situation:
        return next(s for s in self._rejouer(self.creance(code).cle, jour)[0] if s.creance.code == code)

    def reste(self, jour: date) -> float:
        """Everything owed on a day, due or not."""
        return round(sum(s.reste for s in self.situations(jour)), 2)

    def trop_verse(self, code: str, periode: str, jour: date) -> float:
        """What was paid beyond what is owed, and not given back."""
        return self._rejouer((code, periode), jour)[1]

    def _rejouer(self, cle: Cle, jour: date) -> tuple[list[Situation], float]:
        """Play the money of one tax and one period again until the end of a day.

        What is cancelled as never owed is taken off from the start, so that it bears no interest; a waiver counts from its day.
        """
        situations: list[Situation] = []
        avances: list[dict] = []
        annule: dict[str, float] = {}
        for e in self._tous("dégrèvement"):
            if e["jour"] <= jour:
                annule[e["creance"]] = annule.get(e["creance"], 0.0) + e["montant"]
        impot = self._impot(cle)
        for e in self.evenements:
            if e["jour"] > jour:
                break
            if e["genre"] == "créance" and e["creance"].cle == cle:
                c = e["creance"]
                droits = round(c.droits - annule.get(c.code, 0.0), 2)
                s = Situation(c, droits, droits, part=c.part_interet)
                s.majorations = arrondi(c.majoration * droits, impot.procedure.arrondi)
                s.accessoires = s.majorations
                situations.append(s)
                if avances:
                    anciennes, avances = avances, []
                    for a in anciennes:
                        _repartir(a, situations, avances, impot)
            elif e["genre"] == "paiement" and e["cle"] == cle:
                _repartir(dict(e, reste=e["montant"]), situations, avances, impot)
            elif e["genre"] == "remboursement" and e["cle"] == cle and not e["credit"]:
                rendu = e["montant"]
                for a in avances:
                    pris = min(rendu, a["reste"])
                    a["reste"], rendu = a["reste"] - pris, rendu - pris
            elif e["genre"] == "remise" and (s := next((s for s in situations if s.creance.code == e["creance"]), None)):
                _avancer(s, e["jour"], impot)
                s.accessoires = max(0.0, round(s.accessoires - e["penalites"], 2))
                s.principal = max(0.0, round(s.principal - e["droits"], 2))
                s.remis += e["penalites"] + e["droits"]
        for s in situations:
            _avancer(s, jour, impot)
        return situations, round(sum(a["reste"] for a in avances), 2)

    def demander_remboursement(self, code: str, periode: str) -> float:
        """What the credit of a period allows to ask back; 0 when it is too small and must be carried forward."""
        impot, d = self._impot((code, periode)), self._declaration((code, periode))
        if d is None or not impot.credit:
            return 0.0
        rendu = sum(e["montant"] for e in self._tous("remboursement", cle=(code, periode), credit=True))
        reste = round(d["credit"] - rendu, 2)
        derniere = impot.fin(periode).month == 12
        return reste if reste >= impot.credit_min.get("annuel" if derniere else "courant", 0.0) else 0.0

    def rembourser(self, jour: date, code: str, periode: str, montant: float, auteur: str, credit: bool = False) -> None:
        """Give back what was overpaid, or a credit."""
        self._signe("remboursement", auteur)
        possible = self.demander_remboursement(code, periode) if credit else self.trop_verse(code, periode, jour)
        if not 0 < montant <= possible + CENTIME:
            raise Irregularite(f"Il y a {possible:.2f} à rendre sur cette période")
        self._noter(jour, "remboursement", cle=(code, periode), montant=montant, auteur=auteur, credit=credit)

    # --- Recovering

    def relancer(self, jour: date, creance: str) -> date:
        """A reminder. Returns the last day to pay before a formal notice."""
        self._exigible(jour, creance)
        self._noter(jour, "relance", creance=creance)
        return self._impot(self.creance(creance).cle).procedure.relance.fin(jour)

    def commander(self, jour: date, creance: str) -> date:
        """The formal notice to pay. Returns the last day before recovery can be forced; what follows is not done here."""
        self._exigible(jour, creance)
        p = self._impot(self.creance(creance).cle).procedure
        relances = self._tous("relance", creance=creance)
        if relances and jour <= p.relance.fin(relances[-1]["jour"]):
            raise Irregularite("La relance laisse encore du temps pour payer")
        self._noter(jour, "commandement", creance=creance)
        return (p.commandement if relances else p.commandement_direct).fin(jour)

    def _exigible(self, jour: date, creance: str) -> None:
        c = self.creance(creance)
        if jour <= c.limite or self.situation(creance, jour).reste < CENTIME:
            raise Irregularite("Rien n'est en retard sur cette créance")
        if self.suspendue(creance):
            raise Irregularite("Le recouvrement est suspendu pendant la réclamation")
        if self.plan(creance, jour):
            raise Irregularite("Un échéancier est respecté : rien ne se réclame d'autre")
        if jour > self.prescription(creance):
            raise Irregularite("Cette créance est prescrite")

    def etaler(self, jour: date, creance: str, dates: Sequence[tuple[date, float]], auteur: str) -> None:
        """Agree on dates to pay what is owed. Interest and surcharges already due stay due, unless waived."""
        self._signe("échéancier", auteur)
        reste = self.situation(creance, jour).reste
        if not dates or any(d < jour or m <= 0 for d, m in dates) or abs(sum(m for _, m in dates) - reste) >= 0.01:
            raise Irregularite(f"Un échéancier couvre ce qui reste, {reste:.2f}, à des dates à venir")
        self._noter(jour, "échéancier", creance=creance, dates=sorted(dates), reste=reste, auteur=auteur)

    def plan(self, creance: str, jour: date) -> bool:
        """Whether a payment plan is agreed, and kept so far."""
        e = next(iter(reversed(self._tous("échéancier", creance=creance))), None)
        if e is None:
            return False
        attendu = sum(m for d, m in e["dates"] if d < jour)
        s, avant = self.situation(creance, jour), self.situation(creance, e["jour"])
        return s.reste >= CENTIME and s.paye - avant.paye >= attendu - 0.01

    def prescription(self, creance: str) -> date:
        """The last day to recover a claim: each formal notice or plan starts the time again, a suspension adds to it."""
        c = self.creance(creance)
        actes = [e["jour"] for e in self._tous("commandement", "échéancier", creance=creance)]
        depart, pause = max([c.jour, *actes]), 0
        for r in self._tous("réclamation", creance=creance, sursis=True):
            fin = next((e["jour"] for e in self._tous("décision", code=r["code"])), None)
            if fin and fin > depart:
                pause += (fin - max(depart, r["jour"])).days
        return self._impot(c.cle).procedure.prescription.fin(depart, pause=pause)

    # --- Contesting and waiving

    def limite_reclamation(self, creance: str) -> date:
        c = self.creance(creance)
        return date(c.jour.year + self._impot(c.cle).procedure.reclamation, 12, 31)

    def reclamer(self, jour: date, creance: str, montant: float, motif: str, sursis: bool = False) -> str:
        """Contest a tax. `sursis` asks not to pay the contested part until the answer; interest goes on if the claim fails."""
        c = self.creance(creance)
        if jour > self.limite_reclamation(creance):
            raise Irregularite(f"Une réclamation était possible jusqu'au {self.limite_reclamation(creance):%d/%m/%Y}")
        if self._attente(creance):
            raise Irregularite("Une réclamation attend déjà sa réponse")
        if not motif.strip() or not 0 < montant <= self.situation(creance, jour).droits + CENTIME:
            raise Irregularite("Une réclamation dit pourquoi, et porte au plus sur l'impôt demandé")
        code = f"L-{len(self._tous('réclamation')) + 1}"
        self._noter(jour, "réclamation", code=code, creance=c.code, montant=montant, motif=motif, sursis=sursis)
        return code

    def _attente(self, creance: str) -> dict | None:
        repondues = {e["code"] for e in self._tous("décision")}
        return next((e for e in self._tous("réclamation", creance=creance) if e["code"] not in repondues), None)

    def suspendue(self, creance: str) -> bool:
        r = self._attente(creance)
        return bool(r and r["sursis"])

    def decider(self, jour: date, code: str, annule: float, motif: str, auteur: str) -> date | None:
        """Answer a claim: `annule` is the part of the tax that was never owed. Returns the last day to go to court, if refused."""
        r = next(iter(self._tous("réclamation", code=code)), None)
        if r is None or self._tous("décision", code=code):
            raise Irregularite(f"Aucune réclamation en attente sous le code {code}")
        self._signe(motif, auteur)
        if not 0 <= annule <= r["montant"] + CENTIME:
            raise Irregularite("La réponse porte au plus sur ce qui est contesté")
        self._noter(jour, "décision", code=code, annule=annule, motif=motif, auteur=auteur)
        if annule:
            self._degrever(jour, r["creance"], annule, motif, auteur)
        reste = r["montant"] - annule >= CENTIME
        return self._impot(self.creance(r["creance"]).cle).procedure.recours.fin(jour) if reste else None

    def silence(self, code: str) -> date:
        """After that day, no answer to a claim opens the way to court."""
        r = self._un("réclamation", code)
        return self._impot(self.creance(r["creance"]).cle).procedure.reponse_reclamation.fin(r["jour"])

    def degrever(self, jour: date, creance: str, montant: float, motif: str, auteur: str) -> None:
        """Cancel what was never owed, without being asked."""
        self._signe(motif, auteur)
        if not 0 < montant <= self.situation(creance, jour).droits + CENTIME:
            raise Irregularite("Un dégrèvement porte au plus sur l'impôt demandé")
        self._degrever(jour, creance, montant, motif, auteur)

    def _degrever(self, jour: date, creance: str, montant: float, motif: str, auteur: str) -> None:
        self._noter(jour, "dégrèvement", creance=creance, montant=montant, motif=motif, auteur=auteur)

    def remettre(self, jour: date, creance: str, montant: float, motif: str, auteur: str, droits: bool = False) -> None:
        """Waive what is owed and unpaid: surcharges and interest, or the tax itself (`droits`) where the law allows it."""
        self._signe(motif, auteur)
        impot, s = self._impot(self.creance(creance).cle), self.situation(creance, jour)
        plafond = impot.procedure.plafond_remise
        if droits and not impot.remise:
            raise Irregularite("Cet impôt ne se remet pas : seules ses pénalités le peuvent")
        if self._attente(creance):
            raise Irregularite("Une remise porte sur une dette qui n'est plus contestée")
        possible = s.principal if droits else s.accessoires
        if not 0 < montant <= possible + CENTIME:
            raise Irregularite(f"Il reste {possible:.2f} à remettre au plus")
        if plafond is not None and montant > plafond:
            raise Irregularite(f"Au-delà de {plafond:.0f}, cette remise se décide plus haut")
        self._noter(
            jour, "remise", creance=creance, penalites=0.0 if droits else montant, droits=montant if droits else 0.0,
            motif=motif, auteur=auteur,
        )  # fmt: skip

    # --- What moved

    def mouvements(self) -> list[tuple[date, str, float]]:
        """The money that really moved, with the code of its tax: what was given back has a minus sign."""
        return [
            (e["jour"], e["cle"][0], e["montant"] if e["genre"] == "paiement" else -e["montant"])
            for e in self._tous("paiement", "remboursement")
        ]


def _mois_suivant(jour: date) -> date:
    r = rang(jour) + 1
    return date(r // 12, r % 12 + 1, 1)


def _avancer(s: Situation, jour: date, impot: Impot) -> None:
    """Charge interest until the month of a day, and the surcharge for late payment once its last day has passed."""
    c = s.creance
    if s.part < 1 and s.principal >= CENTIME and jour > max(c.jour, c.limite):
        perdu = round(s.interets * (1 / s.part - 1), 2)
        s.interets, s.accessoires, s.part = s.interets + perdu, s.accessoires + perdu, 1.0
    if c.depart:
        mois = max(0, rang(min(jour, c.arret) if c.arret else jour) - rang(c.depart) + 1)
        if mois > s.vu:
            interet = round(s.principal * impot.procedure.interet * s.part * (mois - s.vu), 2)
            s.interets, s.accessoires, s.vu = s.interets + interet, s.accessoires + interet, mois
    if jour > c.limite and not s.majoree and c.taux_retard and s.principal >= CENTIME and jour > c.jour:
        # A return filed late but paid at once bears no surcharge for late payment; paid in part, it bears it on everything.
        base = s.droits if c.jour > c.limite else s.principal
        ajout = arrondi(c.taux_retard * base, impot.procedure.arrondi)
        s.majorations, s.accessoires, s.majoree = s.majorations + ajout, s.accessoires + ajout, True


def _repartir(paiement: dict, situations: list[Situation], avances: list[dict], impot: Impot) -> None:
    """Share a payment between the claims of its tax and period, the oldest first. What is left waits for the next claim.

    What is paid by the day a claim appears is meant for the tax: its surcharges are not known yet.
    """
    reste = paiement.setdefault("reste", paiement["montant"])
    for s in situations:
        if paiement["creance"] not in (None, s.creance.code):
            continue
        _avancer(s, paiement["jour"], impot)
        principal = paiement["principal"] or paiement["jour"] <= s.creance.jour
        ordre = ("principal", "accessoires") if principal else ("accessoires", "principal")
        for poste in ordre:
            pris = round(min(reste, getattr(s, poste)), 2)
            setattr(s, poste, round(getattr(s, poste) - pris, 2))
            s.paye, reste = round(s.paye + pris, 2), round(reste - pris, 2)
    if reste >= CENTIME:
        avances.append(dict(paiement, reste=reste))


def flux(comptes: Sequence[Compte]) -> list[Ecriture]:
    """The money of all these accounts as entries of the shared ledger, in millions. Nobody can be found in them, only totals;
    with very few people a total may still tell."""
    totaux: dict[tuple, float] = {}
    for c in comptes:
        for jour, code, montant in c.mouvements():
            i = c.impots[code]
            cle = (jour.year, i.payeur, i.receveur, i.operation, i.nom)
            totaux[cle] = totaux.get(cle, 0.0) + montant
    return [
        Ecriture(annee, de, vers, operation, round(total, 2) / 1e6, detail=nom)
        for (annee, de, vers, operation, nom), total in sorted(totaux.items())
    ]
