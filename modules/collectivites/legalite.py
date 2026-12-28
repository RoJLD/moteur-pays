"""The State's representative reads the acts of many authorities, and may ask a court to cancel one. It cancels nothing itself.

Each act comes from its authority's own register, already published and sent. What runs is the time left to act.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from pathlib import Path
from typing import ClassVar

from modules.agents.journal import Journal
from modules.comptabilite.livre import Comptes
from modules.comptabilite.regles import RECETTE
from modules.deliberation.actes import Registre
from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Delai, Irregularite, construire, lire_delai, lire_fiche, lire_part

REGLES = Path(__file__).parent.parent.parent / "regles" / "legalite"
TRANSMISSION = "transmission"
RECU, INCOMPLET, OBSERVE, DEFERE = "reçu", "incomplet", "observé", "déféré"
SANS_SUITE, RETIRE, ANNULE, CONFIRME = "sans suite", "retiré", "annulé", "confirmé"
CLOS = {SANS_SUITE, RETIRE, ANNULE, CONFIRME}


@dataclass(frozen=True)
class ReglesBudget:
    transmission: Delai
    deficit: tuple[tuple[int, Fraction], ...]  # up to so many inhabitants, this share of current receipts
    deficit_au_dela: Fraction

    def __post_init__(self):
        if isinstance(self.transmission, dict):
            object.__setattr__(self, "transmission", lire_delai(self.transmission, "transmission"))
        object.__setattr__(self, "deficit", tuple((int(n), lire_part(p)) for n, p in self.deficit))
        object.__setattr__(self, "deficit_au_dela", lire_part(self.deficit_au_dela))

    def seuil(self, habitants: int) -> Fraction:
        return next((p for n, p in self.deficit if habitants <= n), self.deficit_au_dela)


@dataclass(frozen=True)
class ReglesLegalite:
    nom: str
    source: str
    types: tuple[str, ...]  # the types of act that must be sent
    recours: Delai
    reponse: Delai
    budget: ReglesBudget

    def __post_init__(self):
        object.__setattr__(self, "types", tuple(self.types))
        for champ in ("recours", "reponse"):
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, lire_delai(valeur, champ))
        if isinstance(self.budget, dict):
            object.__setattr__(self, "budget", construire(ReglesBudget, self.budget, "budget"))


def lire_regles_legalite(nom: str) -> ReglesLegalite:
    chemin = REGLES / f"{nom}.toml"
    return construire(ReglesLegalite, lire_fiche(chemin), chemin.name)


@dataclass
class Dossier:
    institution: str
    numero: str
    objet: str
    recu_le: date
    empreinte: str  # of the text, so that a change after it was sent shows
    etat: str = RECU
    depart: date | None = None  # the day from which the time to go to court runs; None while it does not
    reponse_avant: date | None = None  # last day of the authority to answer observations
    motifs: list[str] = field(default_factory=list)


class Prefecture(Journal):
    GESTES: ClassVar[dict[str, str]] = {"controler": "contrôler les actes"}

    def __init__(self, regles: ReglesLegalite, autorise=None, calendrier: Calendrier = CALENDRIER_ORDINAIRE):
        super().__init__(autorise)
        self.regles, self.calendrier = regles, calendrier
        self.dossiers: dict[str, Dossier] = {}

    # --- Receiving

    def recevoir(self, jour: date, registre: Registre, numero: str, auteur: str, complet: bool = True) -> str:
        """Take in an act that its authority noted as sent. Returns the code of the file."""
        if registre.verifier():
            raise Irregularite(f"Le registre de {registre.institution} a été modifié")
        a = registre.actes().get(numero)
        if a is None or a["type"] not in self.regles.types:
            raise Irregularite(f"{numero} : acte introuvable, ou qui n'a pas à être transmis")
        envoye = registre.formalites(numero).get(TRANSMISSION)
        if envoye is None or envoye > jour:
            raise Irregularite(f"{numero} n'a pas été transmis")
        code = f"{registre.institution} {numero}"
        if code in self.dossiers:
            raise Irregularite(f"{code} : déjà reçu")
        contenu = {"institution": registre.institution, "numero": numero, "objet": a["objet"], "texte": a["empreinte_texte"]}
        self._noter("controler", "reception", code, jour, auteur, complet=complet, **contenu)
        return code

    def _a_reception(self, code: str, c: dict, jour: date) -> None:
        d = Dossier(c["institution"], c["numero"], c["objet"], jour, c["texte"], RECU if c["complet"] else INCOMPLET)
        d.depart = jour if c["complet"] else None
        self.dossiers[code] = d

    def relever(self, jour: date, registre: Registre, auteur: str) -> list[str]:
        """Take in every act of a register that was sent and is not here yet."""
        connus = {d.numero for d in self.dossiers.values() if d.institution == registre.institution}
        nouveaux = [
            n
            for n, a in registre.actes().items()
            if n not in connus and a["type"] in self.regles.types and registre.formalites(n).get(TRANSMISSION, date.max) <= jour
        ]
        return [self.recevoir(jour, registre, n, auteur) for n in nouveaux]

    # --- The time that runs

    def _dossier(self, code: str) -> Dossier:
        if code not in self.dossiers:
            raise Irregularite(f"Dossier introuvable : {code}")
        return self.dossiers[code]

    def etat(self, code: str, jour: date) -> str:
        """Where the file stands that day. Observations left unanswered are refused by silence, and the act is again open."""
        d = self._dossier(code)
        return RECU if d.etat == OBSERVE and jour > d.reponse_avant else d.etat

    def limite(self, code: str, jour: date) -> date | None:
        """The last day to go to court; None while nothing runs, or once the file is closed."""
        d = self._dossier(code)
        if self.etat(code, jour) != RECU:
            return None
        depart = d.reponse_avant if d.etat == OBSERVE else d.depart
        return self.regles.recours.fin(depart, self.calendrier)

    def _ouvert(self, code: str, jour: date) -> Dossier:
        if (limite := self.limite(code, jour)) is None:
            raise Irregularite(f"{code} : dossier {self.etat(code, jour)}, rien à faire de plus aujourd'hui")
        if jour > limite:
            raise Irregularite(f"{code} : le délai a pris fin le {limite:%d/%m/%Y}")
        return self.dossiers[code]

    # --- What the office does

    def demander_pieces(self, jour: date, code: str, pieces: str, auteur: str) -> None:
        """Ask for a document without which the act cannot be judged. Time starts again when it comes."""
        self._ouvert(code, jour)
        if not pieces.strip():
            raise Irregularite("Dire quelle pièce manque : une simple demande d'explications ne suspend rien")
        self._noter("controler", "pieces", code, jour, auteur, pieces=pieces)

    def _a_pieces(self, code: str, c: dict, jour: date) -> None:
        self.dossiers[code].etat, self.dossiers[code].depart = INCOMPLET, None

    def completer(self, jour: date, code: str, auteur: str) -> None:
        if self._dossier(code).etat != INCOMPLET:
            raise Irregularite(f"{code} : aucune pièce n'est attendue")
        self._noter("controler", "complement", code, jour, auteur)

    def _a_complement(self, code: str, c: dict, jour: date) -> None:
        self.dossiers[code].etat, self.dossiers[code].depart = RECU, jour

    def observer(self, jour: date, code: str, motifs: str, auteur: str) -> date:
        """Ask the authority to change or withdraw its act. Returns the last day it has to answer."""
        d = self._ouvert(code, jour)
        if d.motifs:
            raise Irregularite(f"{code} : des observations ont déjà été faites, elles ne prolongent le délai qu'une fois")
        if not motifs.strip():
            raise Irregularite("Des observations disent ce qui est illégal")
        self._noter("controler", "observation", code, jour, auteur, motifs=motifs)
        return self.dossiers[code].reponse_avant

    def _a_observation(self, code: str, c: dict, jour: date) -> None:
        d = self.dossiers[code]
        d.etat, d.depart, d.reponse_avant = OBSERVE, None, self.regles.reponse.fin(jour)
        d.motifs.append(c["motifs"])

    def noter_reponse(self, jour: date, code: str, registre: Registre, auteur: str) -> str:
        """Read the answer in the authority's register: the act was cancelled there, or it stands and time runs again."""
        d = self._dossier(code)
        if self.etat(code, jour) != OBSERVE:
            raise Irregularite(f"{code} : aucune réponse n'est attendue")
        self._noter("controler", "reponse", code, jour, auteur, retire=self._est_annule(d, registre))
        return self.dossiers[code].etat

    def _est_annule(self, d: Dossier, registre: Registre) -> bool:
        if registre.institution != d.institution or registre.verifier():
            raise Irregularite(f"Ce registre n'est pas celui de {d.institution}, ou il a été modifié")
        return d.numero in registre._annulations()

    def _a_reponse(self, code: str, c: dict, jour: date) -> None:
        d = self.dossiers[code]
        d.etat, d.depart, d.reponse_avant = (RETIRE if c["retire"] else RECU), jour, None

    def classer(self, jour: date, code: str, auteur: str) -> None:
        """Nothing to say about this act."""
        self._ouvert(code, jour)
        self._noter("controler", "classement", code, jour, auteur)

    def _a_classement(self, code: str, c: dict, jour: date) -> None:
        self.dossiers[code].etat = SANS_SUITE

    def deferer(self, jour: date, code: str, motifs: str, auteur: str) -> None:
        """Note that the act was referred to the court."""
        self._ouvert(code, jour)
        if not motifs.strip():
            raise Irregularite("Un déféré dit ce qui est illégal")
        self._noter("controler", "defere", code, jour, auteur, motifs=motifs)

    def _a_defere(self, code: str, c: dict, jour: date) -> None:
        d = self.dossiers[code]
        d.etat = DEFERE
        d.motifs.append(c["motifs"])

    def noter_jugement(self, jour: date, code: str, annule: bool, reference: str, auteur: str) -> None:
        if self._dossier(code).etat != DEFERE:
            raise Irregularite(f"{code} n'est pas devant le juge")
        if not reference.strip():
            raise Irregularite("Donner la référence du jugement")
        self._noter("controler", "jugement", code, jour, auteur, annule=annule, reference=reference)

    def _a_jugement(self, code: str, c: dict, jour: date) -> None:
        self.dossiers[code].etat = ANNULE if c["annule"] else CONFIRME

    # --- Reading

    def a_faire(self, jour: date) -> list[tuple[date, str]]:
        """Acts still to read, the most urgent first. Those whose time ran out are no longer the office's to act on."""
        limites = {k: self.limite(k, jour) for k in self.dossiers}
        return sorted((x, f"{k}, {self.dossiers[k].objet}") for k, x in limites.items() if x and x >= jour)

    def bilan(self, jour: date) -> dict[str, int]:
        """How many files stand where. `hors délai`: nobody read them in time."""
        compte = Counter()
        for k in self.dossiers:
            limite = self.limite(k, jour)
            compte["hors délai" if limite and jour > limite else self.etat(k, jour)] += 1
        return dict(compte)


def _est_budget(entree: dict, annee: int) -> bool:
    c = entree["contenu"]
    return entree["genre"] == "budget" and c["annee"] == annee and c["initial"]


def alertes_budget(
    regles: ReglesLegalite, comptes: Comptes, registre: Registre, annee: int, habitants: int, jour: date
) -> list[str]:
    """What would call the regional audit chamber: a budget not voted or not sent in time, accounts closed with a large deficit.

    A budget out of balance does not appear: the books refuse one before the vote.
    """
    x, alertes = comptes.exercice(annee), []
    if x.limite_vote and x.vote is None and jour > x.limite_vote:
        alertes.append(f"Budget {annee} non voté au {x.limite_vote:%d/%m/%Y}")
    elif x.limite_vote and x.vote:
        fin = regles.budget.transmission.fin(x.limite_vote)
        acte = next(e["contenu"]["acte"] for e in comptes.entrees if _est_budget(e, annee))  # the act the books name
        envoi = registre.formalites(acte).get(TRANSMISSION)
        if jour > fin and not (envoi and envoi <= fin):
            alertes.append(f"Budget {annee} non transmis au {fin:%d/%m/%Y}")
    if x.clos:
        resultat = sum(comptes.resultats_budget(annee).values())
        courantes = next(iter(comptes.regles.sections))
        chapitres = {c for c, v in comptes.regles.chapitres.items() if v.section == courantes}
        recettes = sum(m for poste, m in x.execute.items() if poste[0] == RECETTE and poste[1] in chapitres)
        if resultat < 0 and -resultat >= regles.budget.seuil(habitants) * recettes:
            alertes.append(
                f"Comptes {annee} : déficit de {100 * -resultat / max(recettes, 1):.0f} % des recettes de fonctionnement"
            )
    return alertes
