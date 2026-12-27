"""A tax seen from whoever declares and pays it: the form, the days that count, and what lateness costs.

Nothing here names a country. `regles/impots/` holds one file per tax, and `regles/impots/procedures/` what all the taxes of a
country share: interest, surcharges, time to answer, to claim and to recover. Rates and scales stay in the country's dated rules.
"""

import calendar
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace
from datetime import date
from fractions import Fraction
from pathlib import Path

from modules.demarches.droit import Droit, Examen, examiner
from modules.dette_publique.scenarios import RACINE
from modules.registres.champs import Champ, lire_champs
from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Delai, construire, lire_delai, lire_fiche, lire_part

IMPOTS = RACINE / "regles" / "impots"
ANNEE, MOIS, TRIMESTRE = "annee", "mois", "trimestre"
FORMES = {ANNEE: r"(\d{4})", MOIS: r"(\d{4})-(\d\d)", TRIMESTRE: r"(\d{4})-T([1-4])"}
AVIS, SPONTANE = "avis", "spontane"
FIN, DECLARATION = "fin", "declaration"


def rang(jour: date) -> int:
    """Months are counted whole, whatever the day."""
    return 12 * jour.year + jour.month - 1


@dataclass(frozen=True)
class Echeance:
    """A day of the n-th month after the end of a period."""

    mois: int
    jour: int = 1

    def __post_init__(self):
        if type(self.mois) is not int or type(self.jour) is not int or self.mois < 0 or not 1 <= self.jour <= 28:
            raise ValueError("a due day is a number of months after the period, and a day from 1 to 28")

    def apres(self, fin: date, calendrier: Calendrier | None = None) -> date:
        r = rang(fin) + self.mois
        jour = date(r // 12, r % 12 + 1, self.jour)
        return Delai(report=True).fin(jour, calendrier) if calendrier else jour


@dataclass(frozen=True)
class Procedure:
    """What every tax of a country shares."""

    nom: str
    source: str
    interet: float  # share of the tax, per month begun
    majoration_retard: float  # a late return
    majoration_mise_en_demeure: float  # still missing after a formal notice
    majorations: dict[str, float]  # what was understated, by how it was: the first one is good faith
    mise_en_demeure: Delai  # to file once formally asked
    observations: Delai  # to answer a proposed correction
    prorogation: Delai  # more time to answer, if asked before the end
    reponse_observations: Delai  # after which silence drops the correction, for those the law protects
    avant_office: Delai  # between telling the bases set without a return, and asking for the money
    relance: Delai  # to pay after a reminder
    commandement: Delai  # to pay after the formal notice that follows a reminder
    commandement_direct: Delai  # the same, without a reminder first
    prescription: Delai  # to recover what was assessed
    reprise: int  # years after that of the tax during which it can be corrected
    reclamation: int  # years after that of the assessment during which it can be claimed against
    reponse_reclamation: Delai  # after which silence opens the way to court
    recours: Delai  # to go to court once the claim is answered
    regularisation: float = 1.0  # share of the interest left to whoever corrects a mistake unasked
    plafond_remise: float | None = None  # above it, a waiver is decided higher up
    arrondi: float = 1  # step surcharges are rounded to

    def __post_init__(self):
        for f in fields(self):
            if f.type is Delai and isinstance(v := getattr(self, f.name), dict):
                object.__setattr__(self, f.name, lire_delai(v, f.name))
        if not self.majorations or min(self.majorations.values()) < 0:
            raise ValueError("`majorations` gives a rate for each kind of understatement")

    @property
    def bonne_foi(self) -> str:
        return next(iter(self.majorations))


@dataclass(frozen=True)
class Impot:
    nom: str
    source: str
    procedure: Procedure
    payeur: str  # sector that pays it
    receveur: str  # institution whose money it is
    operation: str  # where it lands in the ledger
    periode: str  # annee, mois or trimestre
    champs: tuple[Champ, ...]
    calcul: Droit  # the dated rule that gives the tax
    declaration: Echeance
    etabli: str  # who works it out: the administration, by a notice (avis), or whoever pays it (spontane)
    majoration_paiement: float  # share of what was not paid on its day
    paiement: Echeance | None = None  # for a tax paid without a notice
    delai_avis: Delai | None = None  # to pay a notice
    pas_avant: Echeance | None = None  # no notice of the year is late before that day
    interets: Echeance | None = (
        None  # month whose first day starts the interest on a corrected tax; else the one after `paiement`
    )
    par_exercice: bool = False  # corrections of several periods of a year bear interest from the next January
    loi: str = FIN  # the law of the last day of the period, or of the day to declare
    assiette: str | None = None  # the rule that gives the base, for the tolerance
    tolerance: Fraction | None = None  # a good-faith understatement up to this share of the base bears no interest
    credit: str | None = None  # the rule that gives what is owed back
    credit_min: dict[str, float] = field(default_factory=dict)  # smallest refund: `courant`, and `annuel` for the last period
    mise_en_demeure: bool = True  # needed before the administration sets the tax by itself
    remise: bool = True  # whether the tax itself can be waived, and not only surcharges

    def __post_init__(self):
        object.__setattr__(self, "champs", lire_champs(self.champs, "champs"))
        for nom, classe in (("declaration", Echeance), ("paiement", Echeance), ("pas_avant", Echeance), ("interets", Echeance)):
            if isinstance(v := getattr(self, nom), dict):
                object.__setattr__(self, nom, construire(classe, v, nom))
        object.__setattr__(self, "delai_avis", self.delai_avis and lire_delai(self.delai_avis, "delai_avis"))
        if isinstance(self.calcul, dict):
            object.__setattr__(self, "calcul", construire(Droit, self.calcul, "calcul"))
        self.calcul.verifier(self.champs)
        if self.tolerance is not None:
            object.__setattr__(self, "tolerance", lire_part(self.tolerance))
        if manquantes := {self.credit, self.assiette} - {None} - set(self.calcul.loi.regles):
            raise ValueError(f"unknown rule {', '.join(sorted(manquantes))}")
        if self.periode not in FORMES or self.loi not in (FIN, DECLARATION):
            raise ValueError("unknown `periode` or `loi`")
        if (self.etabli, bool(self.paiement), bool(self.delai_avis)) not in ((AVIS, False, True), (SPONTANE, True, False)):
            raise ValueError("a tax has `delai_avis` when a notice asks for it, and `paiement` when it is paid without one")
        if self.etabli == AVIS and not self.interets:
            raise ValueError("a tax asked for by a notice says from when its corrections bear interest")
        if (self.tolerance is None) != (self.assiette is None):
            raise ValueError("`tolerance` and `assiette` go together")

    def fin(self, periode: str) -> date:
        """The last day of a period, written 2025, 2026-03 or 2026-T1."""
        lu = re.fullmatch(FORMES[self.periode], periode)
        annee, n = (int(lu[1]), int(lu[2]) if self.periode != ANNEE else 12) if lu else (0, 0)
        mois = 3 * n if self.periode == TRIMESTRE else n
        if not lu or not 1 <= mois <= 12:
            raise ValueError(f"{self.nom}: `{periode}` is not a period of type {self.periode}")
        return date(annee, mois, calendar.monthrange(annee, mois)[1])

    def a_declarer(self, periode: str, calendrier: Calendrier = CALENDRIER_ORDINAIRE) -> date:
        return self.declaration.apres(self.fin(periode), calendrier)

    def a_payer(self, periode: str, avis: date | None = None, calendrier: Calendrier = CALENDRIER_ORDINAIRE) -> date:
        """The last day to pay without a surcharge."""
        if self.paiement:
            return self.paiement.apres(self.fin(periode), calendrier)
        limite = replace(self.delai_avis, report=True).fin(avis, calendrier)
        return max(limite, self.pas_avant.apres(self.fin(periode), calendrier)) if self.pas_avant else limite

    def calculer(self, reponses: Mapping[str, object], periode: str, regle: str | None = None) -> Examen:
        """The tax of a period under the law that applies to it, or another result of the same rules."""
        jour = self.fin(periode) if self.loi == FIN else self.a_declarer(periode)
        return examiner(replace(self.calcul, resultat=regle) if regle else self.calcul, reponses, jour)


def lire_procedure(chemin: Path) -> Procedure:
    return construire(Procedure, lire_fiche(chemin), chemin.name)


def lire_impot(chemin: Path) -> Impot:
    fiche = lire_fiche(chemin)
    fiche["procedure"] = lire_procedure(chemin.parent / "procedures" / f"{fiche.get('procedure')}.toml")
    return construire(Impot, fiche, chemin.name)
