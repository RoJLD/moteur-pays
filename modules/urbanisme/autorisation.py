"""Which permission a project needs, the request that follows, and the tax once it is granted.

Thresholds, times and rates are dated rules of the country, in `regles/urbanisme/`, applied by `modules/regles`. The request is
a file of `modules/demarches`. Nothing here decides: the plan's verdict is given to whoever does.
"""

import tomllib
from dataclasses import dataclass, replace
from datetime import date
from functools import cache
from pathlib import Path

from modules.demarches.dossier import REJET, Demarche, Dossier, lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Delai, Irregularite
from modules.regles.calcul import Calcul, lire_situation
from modules.regles.commande import expliquer
from modules.regles.legislation import Legislation, lire_legislation
from modules.urbanisme.plan import Avis, Projet
from socle.grand_livre import Ecriture

ENTITE, QUI = "projet", "projet"


@dataclass(frozen=True)
class Droit:
    """A country's rules on permits: `regles` are read together, `demarches` follows the levels of `formalite`."""

    nom: str
    source: str
    lu_le: date
    regles: tuple[str, ...]
    demarches: tuple[str, ...]  # for level 1, 2, 3...; level 0 needs no permission
    beneficiaires: dict[str, str]  # rule that gives a share of the tax, and the institution that receives it
    a_verifier: tuple[str, ...] = ()

    @property
    def loi(self) -> Legislation:
        return _loi(self.regles)

    def demarche(self, niveau: int) -> Demarche:
        return lire_demarche(RACINE / "regles" / "demarches" / f"{self.demarches[niveau - 1]}.toml")


@cache
def _loi(regles: tuple[str, ...]) -> Legislation:
    return lire_legislation(*(RACINE / r for r in regles))


def lire_droit(chemin: Path) -> Droit:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    for x in ("regles", "demarches", "a_verifier"):
        fiche[x] = tuple(fiche.get(x, ()))
    try:
        return Droit(**fiche)
    except TypeError as e:
        raise ValueError(f"{chemin.name}: {e}") from e


@dataclass(frozen=True)
class Formalite:
    niveau: int
    demarche: Demarche | None  # with the time that applies to this project
    architecte: bool
    pourquoi: tuple[str, ...]  # every step down to the article


def _calcul(droit: Droit, donnees: dict[str, float], jour: date) -> Calcul:
    return Calcul(droit.loi, lire_situation(droit.loi, {ENTITE: {QUI: donnees}}), jour)


def _donnees(projet: Projet, avis: Avis) -> dict[str, float]:
    lues = {"emprise_creee": round(projet.emprise, 2), "zone_urbaine": avis.urbaine, "protege": avis.protege}
    if "hauteur" in projet.mesures:
        lues["hauteur"] = projet.mesures["hauteur"]
    if doubles := set(lues) & set(projet.travaux):
        raise Irregularite(f"Lu sur les plans, à ne pas donner : {', '.join(sorted(doubles))}")
    return lues | projet.travaux


def formalite(droit: Droit, projet: Projet, avis: Avis) -> Formalite:
    if droit.loi.regles["formalite"].au(avis.jour) is None:
        raise Irregularite(f"Aucune règle connue au {avis.jour:%d/%m/%Y} sur les autorisations")
    calcul = _calcul(droit, _donnees(projet, avis), avis.jour)
    niveau = int(calcul.valeur("formalite", QUI))
    pourquoi = tuple(expliquer(calcul, "formalite", QUI))
    if not niveau:
        return Formalite(0, None, False, pourquoi)
    demarche = droit.demarche(niveau)
    demarche = replace(demarche, delai=replace(demarche.delai, mois=int(calcul.valeur("delai_instruction", QUI)), jours=0))
    if avis.silence_refus:
        demarche = replace(demarche, silence=REJET)
    if avis.accords:
        demarche = replace(demarche, etapes=(*demarche.etapes, *(f"Accord : {a}" for a in avis.accords)))
    return Formalite(niveau, demarche, bool(calcul.valeur("architecte", QUI)), pourquoi)


@dataclass
class Instruction:
    """The request for a permission, with the two time limits that `modules/demarches` does not know."""

    dossier: Dossier
    reclamation: Delai  # to ask for missing documents
    envoi: Delai  # to send them, or the request is dropped

    def reclamer(self, jour: date, *pieces: str) -> date:
        """Ask for documents, and return the last day to send them. Asked too late, they no longer hold the request back."""
        depot = next((e["jour"] for e in self.dossier.evenements if e["genre"] == "dépôt"), None)
        if depot is None:
            raise Irregularite("Ce dossier n'est pas encore déposé")
        if jour > (fin := self.reclamation.fin(depot, self.dossier.calendrier)):
            raise Irregularite(f"Depuis le {fin:%d/%m/%Y}, le délai pour réclamer des pièces est passé")
        limite = self.envoi.fin(jour, self.dossier.calendrier)
        self.dossier.demander(jour, limite, *pieces)
        return limite

    def abandonne(self, jour: date) -> bool:
        """True once documents asked for did not come in time: the request is then dropped without a decision."""
        recues = {
            p: e["jour"]
            for e in reversed(self.dossier.evenements)
            if e["genre"] in ("dépôt", "pièces reçues")
            for p in e["pieces"]
        }
        return any(
            jour > e["limite"] and any(p not in recues or recues[p] > e["limite"] for p in e["pieces"])
            for e in self.dossier.evenements
            if e["genre"] == "pièces demandées" and e["jour"] <= jour
        )


def ouvrir(droit: Droit, f: Formalite, institution: str, demandeur: str, jour: date) -> Instruction:
    if f.demarche is None:
        raise Irregularite("Ce projet ne demande aucune autorisation. Il respecte quand même le plan")
    delais = [Delai(mois=int(droit.loi.parametres[p].au(jour).contenu)) for p in ("delai_reclamation", "delai_envoi")]
    return Instruction(Dossier(f.demarche, institution, demandeur), *delais)


@dataclass(frozen=True)
class Taxe:
    jour: date
    parts: dict[str, float]  # institution to euros
    versements: int
    pourquoi: tuple[str, ...]

    @property
    def total(self) -> float:
        return sum(self.parts.values())

    def flux(self, nom: str = "Taxe d'aménagement", payeur: str = "S1M") -> list[Ecriture]:
        """In millions, dated from the year of the permission; the money comes in later."""
        return [Ecriture(self.jour.year, payeur, qui, "D2", x / 1e6, detail=nom) for qui, x in self.parts.items() if x]


def taxe(droit: Droit, donnees: dict[str, float], jour: date) -> Taxe:
    """`jour` is the day of the permission: its year sets the values."""
    absentes = [r for r in droit.beneficiaires if droit.loi.regles[r].au(jour) is None]
    if absentes or any(p.au(jour) is None for p in droit.loi.parametres.values()):
        raise Irregularite(f"Aucun barème connu au {jour:%d/%m/%Y} pour cette taxe")
    calcul = _calcul(droit, donnees, jour)
    parts = {qui: float(calcul.valeur(regle, QUI)) for regle, qui in droit.beneficiaires.items()}
    pourquoi = tuple(ligne for regle in droit.beneficiaires for ligne in expliquer(calcul, regle, QUI))
    return Taxe(jour, parts, int(calcul.valeur("versements_taxe", QUI)), pourquoi)
