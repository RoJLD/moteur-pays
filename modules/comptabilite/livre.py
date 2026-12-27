"""The books of a small institution: its budget, its commitments, its bills and its payments, in one register.

The register only grows, year after year. Each entry holds the fingerprint of the one before, so changing an old one shows. A
mistake is corrected by an opposite entry, never erased. Everything else (balances, credits left, unpaid bills) is computed from
the entries, so reading the register again gives the same state.

`jour` is the day an operation belongs to, and `inscrit_le` the day it is written, which can come later: a bill of December
reaches the books in January. A person or a supplier is an opaque identifier: names are kept elsewhere.
"""

import json
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from pathlib import Path

from modules.comptabilite.budget import Poste, ajouter, chapitres_de, desequilibres, reels, situer, total
from modules.comptabilite.regles import CHARGE, DEPENSE, PIED, PRODUIT, RECETTE, TIERS, ReglesComptables
from modules.deliberation.textes import empreinte
from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Irregularite, lire_part

ORIGINE = "0" * 64
GESTES = {
    "budgeter": "inscrire un budget voté",
    "engager": "engager une dépense",
    "ordonner": "ordonner une dépense ou une recette",
    "payer": "payer ou encaisser",
    "ecrire": "passer une écriture",
    "cloturer": "ouvrir ou clore un exercice",
}
# (person, one of GESTES, day) to whether they may: `Mandats.peut` once it knows these rights
Autorise = Callable[[str, str, date], bool]


def de(verbe: str) -> str:
    """« d'ouvrir », « de payer »."""
    return f"d'{verbe}" if verbe[0] in "aeéiou" else f"de {verbe}"


@dataclass(frozen=True)
class Ligne:
    """One line of an entry, amounts as people write them: 12, "12.50" or a Decimal."""

    compte: str
    debit: object = 0
    credit: object = 0
    projet: str | None = None
    chapitre: str | None = None  # only for chapters that move amounts inside the books


@dataclass
class Engagement:
    """Money promised, or promised to us, before any bill."""

    numero: str
    annee: int
    poste: Poste
    tiers: str
    objet: str
    montant: int
    reste: int
    projet: str | None = None
    reporte: bool = False  # carried over from a closed year


@dataclass
class Facture:
    """What is owed: by us for an expense, to us for income."""

    numero: str
    sens: str
    compte: str  # account of the other party
    tiers: str
    libelle: str
    jour: date
    echeance: date | None
    montant: int
    reste: int
    auteur: str
    projet: str | None = None


@dataclass
class Exercice:
    debut: date
    fin: date
    limite_vote: date | None = None
    vote: date | None = None
    clos: date | None = None
    credits: dict[Poste, int] = field(default_factory=dict)
    restes: dict[Poste, int] = field(default_factory=dict)  # commitments carried over, with their credits
    execute: dict[Poste, int] = field(default_factory=dict)
    paye_sur_restes: dict[str, int] = field(default_factory=lambda: defaultdict(int))  # by section
    autorisations: dict[str, Fraction] = field(default_factory=dict)
    delegation: Fraction = Fraction(0)  # share of each section the executive may move
    vires: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    @property
    def nom(self) -> str:
        return str(self.debut.year) if self.debut.year == self.fin.year else f"{self.debut.year}-{self.fin.year}"


class Comptes:
    def __init__(
        self,
        regles: ReglesComptables,
        institution: str,  # "<country>/<code>"
        autorise: Autorise | None = None,
        calendrier: Calendrier = CALENDRIER_ORDINAIRE,
    ):
        self.regles, self.institution, self.autorise, self.calendrier = regles, institution, autorise, calendrier
        self.entrees: list[dict] = []
        self.exercices: dict[int, Exercice] = {}  # by the year they start in
        self.mouvements: dict[tuple[int, str, str | None], list[int]] = {}  # (year, account, project) to [debit, credit]
        self.clotures: dict[tuple[int, str, str | None], list[int]] = {}  # what closing a year wrote, kept apart
        self.engagements: dict[str, Engagement] = {}
        self.factures: dict[str, Facture] = {}
        self.caisse: list[tuple[date, int, str, str]] = []  # day, amount, wording, number
        self.pieces: dict[str, dict] = {}
        self.annulees: set[str] = set()

    # --- The register

    @property
    def tete(self) -> str:
        """The fingerprint to publish elsewhere: it vouches for the whole register."""
        return self.entrees[-1]["empreinte"] if self.entrees else ORIGINE

    def _inscrire(self, geste: str, genre: str, jour: date, inscrit_le: date | None, auteur: str, **contenu) -> None:
        inscrit_le = inscrit_le or jour
        if not auteur.strip():
            raise Irregularite("Une écriture dit qui l'a passée")
        if self.autorise and not self.autorise(auteur, geste, inscrit_le):
            raise Irregularite(f"Votre rôle ne permet pas {de(GESTES[geste])}")
        if inscrit_le < jour:
            raise Irregularite("Une opération ne s'inscrit pas avant d'avoir eu lieu")
        if self.entrees and inscrit_le < date.fromisoformat(self.entrees[-1]["inscrit_le"]):
            raise Irregularite("Une entrée ne peut pas être inscrite avant la précédente : indiquer le jour de l'inscription")
        corps = {
            "rang": len(self.entrees) + 1,
            "inscrit_le": inscrit_le.isoformat(),
            "jour": jour.isoformat(),
            "genre": genre,
            "auteur": auteur,
            "contenu": contenu,
            "precedente": self.tete,
        }
        entree = json.loads(json.dumps(corps, ensure_ascii=False))  # exactly what reading the file will give
        self._appliquer(entree)
        self.entrees.append(entree | {"empreinte": empreinte(entree)})

    def _appliquer(self, e: dict) -> None:
        getattr(self, f"_a_{e['genre']}")(e["contenu"], date.fromisoformat(e["jour"]), e)

    def verifier(self, tete: str | None = None) -> list[str]:
        """What shows that the register was altered. `tete` is a fingerprint published elsewhere."""
        erreurs, precedente = [], ORIGINE
        for rang, e in enumerate(self.entrees, 1):
            corps = {k: v for k, v in e.items() if k != "empreinte"}
            if e.get("rang") != rang or e.get("precedente") != precedente:
                erreurs.append(f"Entrée {rang} : elle ne suit pas la précédente")
            if e.get("empreinte") != empreinte(corps):
                erreurs.append(f"Entrée {rang} : son contenu a été modifié")
            precedente = e.get("empreinte")
        if tete is not None and tete not in {ORIGINE, *(e.get("empreinte") for e in self.entrees)}:
            erreurs.append("L'empreinte publiée ne figure plus dans le registre : la fin a été coupée ou réécrite")
        return erreurs

    def ecrire_fichier(self, chemin: Path) -> None:
        lignes = "".join(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n" for e in self.entrees)
        chemin.write_text(lignes, encoding="utf-8", newline="\n")

    # --- Years

    def annee(self, jour: date) -> int:
        a = next((a for a, x in self.exercices.items() if x.debut <= jour <= x.fin), None)
        if a is None:
            raise Irregularite(f"Aucun exercice ouvert au {jour:%d/%m/%Y}")
        return a

    def exercice(self, annee: int) -> Exercice:
        if annee not in self.exercices:
            raise Irregularite(f"Exercice {annee} introuvable")
        return self.exercices[annee]

    def _en_cours(self, annee: int) -> Exercice:
        if (x := self.exercice(annee)).clos:
            raise Irregularite(f"L'exercice {x.nom} est clos depuis le {x.clos:%d/%m/%Y}")
        return x

    def precedent(self, annee: int) -> int | None:
        return max((a for a in self.exercices if a < annee), default=None)

    def suivant(self, annee: int) -> int | None:
        return min((a for a in self.exercices if a > annee), default=None)

    def ouvrir(self, debut: date, fin: date, auteur: str, limite_vote: date | None = None, inscrit_le: date | None = None) -> int:
        """Open a year. It can be done early, so `inscrit_le` may come before it starts."""
        if fin <= debut:
            raise Irregularite("Un exercice finit après avoir commencé")
        if self.exercices and debut <= max(x.fin for x in self.exercices.values()):
            raise Irregularite("Cet exercice en recouvre un autre")
        if debut.year in self.exercices:
            raise Irregularite("Deux exercices ne peuvent pas commencer la même année")
        if limite_vote is None and self.regles.limite_vote:
            limite_vote = date(fin.year, *self.regles.limite_vote)
        jour = inscrit_le or debut
        limite = limite_vote and limite_vote.isoformat()
        dates = {"debut": debut.isoformat(), "fin": fin.isoformat(), "limite_vote": limite}
        self._inscrire("cloturer", "ouverture", jour, jour, auteur, **dates)
        return debut.year

    def _a_ouverture(self, c: dict, jour: date, e: dict) -> None:
        debut, limite = date.fromisoformat(c["debut"]), c["limite_vote"]
        self.exercices[debut.year] = Exercice(
            debut, date.fromisoformat(c["fin"]), limite and date.fromisoformat(limite) or None
        )  # fmt: skip

    # --- Budget

    def _lire_budget(self, lignes: Iterable, signe: bool = False) -> dict[Poste, int]:
        """Lines as (side, account, amount) or (side, account, amount, chapter)."""
        lus: dict[Poste, int] = {}
        for sens, compte, valeur, *chapitre in lignes:
            montant = self.regles.lire_montant(valeur)
            if montant < 0 and not signe:
                raise Irregularite(f"Compte {compte} : un crédit ne peut pas être négatif")
            poste = situer(self.regles, sens, compte, *chapitre)
            lus[poste] = lus.get(poste, 0) + montant
        return lus

    def _controler_budget(self, x: Exercice, credits: dict[Poste, int]) -> None:
        erreurs = desequilibres(self.regles, credits, x.restes)
        erreurs += [f"Compte {p[2]} : crédit négatif" for p, m in credits.items() if m < 0]
        if self.regles.limitatif:
            for ch in {p[1] for p in credits | x.execute if p[0] == DEPENSE}:
                ouvert = total(ajouter(credits, x.restes), DEPENSE, {ch})
                if (pris := self._consomme(x, ch)) > ouvert:
                    erreurs.append(f"Chapitre {ch} : {self._dit(pris)} déjà dépensés ou engagés, {self._dit(ouvert)} prévus")
        if erreurs:
            raise Irregularite(". ".join(erreurs))

    def voter(
        self, annee: int, jour: date, lignes: Iterable, acte: str, auteur: str, delegation: str | None = None,
        inscrit_le: date | None = None,
    ) -> None:  # fmt: skip
        """Enter the budget the assembly adopted. `acte` is the number of its decision."""
        x = self._en_cours(annee)
        if x.vote:
            raise Irregularite(f"Le budget {x.nom} est déjà voté : passer par une modification")
        if not acte.strip():
            raise Irregularite("Un budget porte la référence de la décision qui l'adopte")
        part = lire_part(delegation or 0)
        if part and (not self.regles.virements or part > self.regles.virements.part):
            raise Irregularite("La part que l'exécutif peut virer seul dépasse ce que les règles permettent")
        credits = self._lire_budget(lignes)
        self._controler_budget(x, credits)
        self._inscrire(
            "budgeter", "budget", jour, inscrit_le, auteur,
            annee=annee, lignes=_en_liste(credits), acte=acte, delegation=str(part), initial=True,
        )  # fmt: skip

    def modifier(self, annee: int, jour: date, lignes: Iterable, acte: str, auteur: str, inscrit_le: date | None = None) -> None:
        """Change a voted budget by a new vote. Amounts are differences; the whole must still balance."""
        x = self._en_cours(annee)
        if not x.vote:
            raise Irregularite(f"Le budget {x.nom} n'est pas encore voté")
        if not acte.strip():
            raise Irregularite("Une modification porte la référence de la décision qui l'adopte")
        ecarts = self._lire_budget(lignes, signe=True)
        self._controler_budget(x, ajouter(x.credits, ecarts))
        self._inscrire(
            "budgeter", "budget", jour, inscrit_le, auteur, annee=annee, lignes=_en_liste(ecarts), acte=acte, initial=False
        )

    def _a_budget(self, c: dict, jour: date, e: dict) -> None:
        x = self.exercices[c["annee"]]
        x.credits = ajouter(x.credits, _de_liste(c["lignes"]))
        if c["initial"]:
            x.vote, x.delegation = jour, Fraction(c["delegation"])

    def autoriser(self, annee: int, jour: date, section: str, part: str, acte: str, auteur: str, inscrit_le=None) -> None:
        """The assembly allows spending in a section before the budget is voted."""
        x, regle = self._en_cours(annee), self.regles.avant_vote.get(section)
        if x.vote:
            raise Irregularite(f"Le budget {x.nom} est déjà voté")
        if regle is None or not regle.autorisation:
            raise Irregularite("Les règles ne prévoient pas cette autorisation")
        if lire_part(part) > regle.part:
            raise Irregularite(f"L'autorisation ne peut pas dépasser {regle.part} des crédits de l'année précédente")
        if not acte.strip():
            raise Irregularite("Une autorisation porte la référence de la décision qui la donne")
        self._inscrire("budgeter", "autorisation", jour, inscrit_le, auteur, annee=annee, section=section, part=part, acte=acte)

    def _a_autorisation(self, c: dict, jour: date, e: dict) -> None:
        self.exercices[c["annee"]].autorisations[c["section"]] = Fraction(c["part"])

    def virer(self, annee: int, jour: date, de: str, vers: str, montant, auteur: str, inscrit_le: date | None = None) -> None:
        """Move credits from one expense account to another without a vote, within what the assembly delegated."""
        x, regle, m = self._en_cours(annee), self.regles.virements, self._positif(montant)
        if not x.vote:
            raise Irregularite(f"Le budget {x.nom} n'est pas encore voté")
        a, b = (situer(self.regles, DEPENSE, c) for c in (de, vers))
        if not {a[1], b[1]} <= reels(self.regles, section := self.regles.chapitres[a[1]].section) and a[1] != b[1]:
            raise Irregularite("Un virement déplace des dépenses réelles de la même section")
        if x.credits.get(a, 0) < m:
            raise Irregularite(f"Compte {de} : {self._dit(x.credits.get(a, 0))} de crédits seulement")
        if a[1] != b[1]:
            if touches := {a[1], b[1]} & set(regle.exclus if regle else ()):
                raise Irregularite(f"Chapitre {', '.join(sorted(touches))} : seul un vote peut en déplacer les crédits")
            plafond = int(x.delegation * total(ajouter(x.credits, x.restes), DEPENSE, reels(self.regles, section)))
            if x.vires[section] + m > plafond:
                raise Irregularite(f"Virements sans vote limités à {self._dit(plafond)} pour cette section")
            if self.regles.limitatif and self.disponible(annee, a[1]) < m:
                raise Irregularite(f"Chapitre {a[1]} : {self._dit(self.disponible(annee, a[1]))} disponibles seulement")
        self._inscrire("budgeter", "virement", jour, inscrit_le, auteur, annee=annee, de=list(a), vers=list(b), montant=m)

    def _a_virement(self, c: dict, jour: date, e: dict) -> None:
        x, a, b = self.exercices[c["annee"]], tuple(c["de"]), tuple(c["vers"])
        x.credits = ajouter(x.credits, {a: -c["montant"]}, {b: c["montant"]})
        if a[1] != b[1]:
            x.vires[self.regles.chapitres[a[1]].section] += c["montant"]

    # --- Credits left

    def _dit(self, montant: int) -> str:
        return self.regles.ecrire_montant(montant)

    def _positif(self, valeur) -> int:
        if (m := self.regles.lire_montant(valeur)) <= 0:
            raise Irregularite("Un montant est positif")
        return m

    def _engages(self, x: Exercice, sens: str = DEPENSE) -> dict[Poste, int]:
        ouverts = (e for e in self.engagements.values() if self.exercices[e.annee] is x and e.poste[0] == sens)
        return ajouter(*({e.poste: e.reste} for e in ouverts))

    def _consomme(self, x: Exercice, chapitre: str) -> int:
        return total(x.execute, DEPENSE, {chapitre}) + total(self._engages(x), DEPENSE, {chapitre})

    def disponible(self, annee: int, chapitre: str) -> int:
        """What a chapter can still spend: its credits, less what is spent or promised."""
        x = self.exercice(annee)
        return total(ajouter(x.credits, x.restes), DEPENSE, {chapitre}) - self._consomme(x, chapitre)

    def _exiger_credits(self, annee: int, jour: date, poste: Poste, montant: int, engagement: Engagement | None = None) -> None:
        """Refuse an expense nobody voted. `engagement` already holds back part of it."""
        if poste[0] != DEPENSE or not self.regles.limitatif or montant <= 0:
            return
        x, chapitre = self.exercices[annee], poste[1]
        retenu = min(montant, engagement.reste) if engagement and engagement.annee == annee else 0
        if x.vote:
            if montant - retenu > (libre := self.disponible(annee, chapitre)):
                raise Irregularite(
                    f"Chapitre {chapitre}, {self.regles.chapitres[chapitre].nom} : {self._dit(libre + retenu)} disponibles, "
                    f"{self._dit(montant)} demandés"
                )
            return
        nouveau = montant - (retenu if engagement and engagement.reporte else 0)
        if nouveau <= 0 or chapitre in self.regles.hors_avant_vote:
            return
        section = self.regles.chapitres[chapitre].section
        libre = self._avant_vote(annee, jour, section) + (retenu if not engagement or not engagement.reporte else 0)
        if nouveau > libre:
            raise Irregularite(
                f"Le budget {x.nom} n'est pas voté : {self._dit(libre)} disponibles d'ici là, {self._dit(nouveau)} demandés"
            )

    def _avant_vote(self, annee: int, jour: date, section: str) -> int:
        x, regle, avant = self.exercices[annee], self.regles.avant_vote.get(section), self.precedent(annee)
        if regle is None or avant is None or not self.exercices[avant].vote:
            raise Irregularite(f"Le budget {x.nom} n'est pas voté")
        part = regle.part
        if regle.autorisation:
            if section not in x.autorisations:
                raise Irregularite(f"Le budget {x.nom} n'est pas voté, et l'assemblée n'a pas autorisé cette dépense d'ici là")
            if x.limite_vote and jour > x.limite_vote:
                raise Irregularite(f"L'autorisation de dépenser avant le vote a pris fin le {x.limite_vote:%d/%m/%Y}")
            part = x.autorisations[section]
        chapitres = reels(self.regles, section) - set(self.regles.hors_avant_vote)
        neufs = {e.poste: 0 for e in self.engagements.values()}
        for e in self.engagements.values():
            if e.annee == annee and not e.reporte:
                neufs[e.poste] += e.reste
        pris = total(x.execute, DEPENSE, chapitres) + total(neufs, DEPENSE, chapitres) - x.paye_sur_restes[section]
        return int(part * total(self.exercices[avant].credits, DEPENSE, chapitres)) - pris

    # --- Commitments

    def engager(
        self, jour: date, sens: str, compte: str, montant, tiers: str, objet: str, auteur: str, projet: str | None = None,
        inscrit_le: date | None = None,
    ) -> str:  # fmt: skip
        """Set credits aside for an order or a contract, or note income promised to us. Returns its number."""
        annee, m = self.annee(jour), self._positif(montant)
        x, poste = self._en_cours(annee), situer(self.regles, sens, compte)
        self._exiger_credits(annee, jour, poste, m)
        rang = 1 + sum(n.startswith(f"E-{x.nom}-") for n in self.engagements)
        numero = f"E-{x.nom}-{rang:04}"
        self._inscrire(
            "engager", "engagement", jour, inscrit_le, auteur,
            numero=numero, annee=annee, poste=list(poste), tiers=tiers, objet=objet, montant=m, projet=projet,
        )  # fmt: skip
        return numero

    def _a_engagement(self, c: dict, jour: date, e: dict) -> None:
        self.engagements[c["numero"]] = Engagement(
            c["numero"], c["annee"], tuple(c["poste"]), c["tiers"], c["objet"], c["montant"], c["montant"], c["projet"]
        )

    def _engagement(self, numero: str) -> Engagement:
        if numero not in self.engagements:
            raise Irregularite(f"Engagement introuvable : {numero}")
        return self.engagements[numero]

    def degager(self, jour: date, numero: str, motif: str, auteur: str, inscrit_le: date | None = None) -> None:
        """Give back what will not be spent."""
        if not self._engagement(numero).reste:
            raise Irregularite(f"{numero} est déjà soldé")
        if not motif.strip():
            raise Irregularite("Un dégagement dit pourquoi")
        self._inscrire("engager", "degagement", jour, inscrit_le, auteur, numero=numero, motif=motif)

    def _a_degagement(self, c: dict, jour: date, e: dict) -> None:
        self.engagements[c["numero"]].reste = 0

    # --- Entries

    def _numero(self, annee: int) -> str:
        nom = self.exercices[annee].nom
        return f"P-{nom}-{1 + sum(n.startswith(f'P-{nom}-') for n in self.pieces):04}"

    def _effets(self, lignes: list[dict]) -> dict[Poste, int]:
        """What an entry uses of the budget, found from its accounts."""
        r, effets = self.regles, {}
        for x in lignes:
            chapitre = x["chapitre"] or r.chapitre(x["compte"])
            if chapitre is None:
                if r.nature(x["compte"]) in (CHARGE, PRODUIT):
                    raise Irregularite(f"Aucun chapitre du budget pour le compte {x['compte']}")
                continue
            if chapitre not in r.chapitres:
                raise Irregularite(f"Chapitre inconnu : {chapitre}")
            sens = r.chapitres[chapitre].sens
            if sens == "deux":
                nature = r.nature(x["compte"])
                sens = DEPENSE if nature == CHARGE or (nature != PRODUIT and x["debit"]) else RECETTE
            montant = x["debit"] - x["credit"] if sens == DEPENSE else x["credit"] - x["debit"]
            effets = ajouter(effets, {(sens, chapitre, x["compte"]): montant})
        for d, rec in r.paires:
            if r.chapitres[d].execute and total(effets, DEPENSE, {d}) != total(effets, RECETTE, {rec}):
                raise Irregularite(f"Les chapitres {d} en dépenses et {rec} en recettes doivent porter le même montant")
        return effets

    def _lignes(self, lignes: Iterable[Ligne]) -> list[dict]:
        r, lues = self.regles, []
        for x in lignes:
            debit, credit = r.lire_montant(x.debit), r.lire_montant(x.credit)
            if debit < 0 or credit < 0 or bool(debit) == bool(credit):
                raise Irregularite(f"Compte {x.compte} : une ligne porte un débit ou un crédit, positif")
            if not r.connait(x.compte):
                raise Irregularite(f"Compte {x.compte} : il n'est pas au plan de comptes")
            lues.append({"compte": x.compte, "debit": debit, "credit": credit, "projet": x.projet, "chapitre": x.chapitre})
        for pied in (True, False):
            du_pied = [x for x in lues if (r.nature(x["compte"]) == PIED) == pied]
            if ecart := sum(x["debit"] - x["credit"] for x in du_pied):
                raise Irregularite(f"L'écriture n'est pas équilibrée : {self._dit(abs(ecart))} d'écart")
        if not lues:
            raise Irregularite("L'écriture est vide")
        return lues

    def _passer(
        self, geste: str, jour: date, lignes: list[dict], libelle: str, piece: str, auteur: str,
        inscrit_le: date | None, effets: dict[Poste, int] | None = None, engagement: Engagement | None = None, **suite,
    ) -> str:  # fmt: skip
        annee = self.annee(jour)
        self._en_cours(annee)
        if not libelle.strip() or not piece.strip():
            raise Irregularite("Une écriture porte un libellé et la référence de son justificatif")
        effets = self._effets(lignes) if effets is None else effets
        for chapitre in {p[1] for p in effets if p[0] == DEPENSE}:
            depense = total(effets, DEPENSE, {chapitre})
            self._exiger_credits(annee, jour, (DEPENSE, chapitre, ""), depense, engagement)
        sortie = -sum(x["debit"] - x["credit"] for x in lignes if self.regles.de_tresorerie(x["compte"]))
        if sortie > 0 and not self.regles.decouvert and sortie > (caisse := sum(x[1] for x in self.caisse)):
            raise Irregularite(f"Trésorerie insuffisante : {self._dit(caisse)}, {self._dit(sortie)} à payer")
        numero = self._numero(annee)
        self._inscrire(
            geste, "piece", jour, inscrit_le, auteur,
            numero=numero, annee=annee, lignes=lignes, libelle=libelle, piece=piece, budget=_en_liste(effets), **suite,
        )  # fmt: skip
        return numero

    def _a_piece(self, c: dict, jour: date, e: dict) -> None:
        numero, annee = c["numero"], c["annee"]
        self.pieces[numero] = e
        self._mouvoir(self.mouvements, annee, c["lignes"])
        x, budget = self.exercices[annee], _de_liste(c["budget"])
        x.execute = ajouter(x.execute, budget)
        if caisse := sum(y["debit"] - y["credit"] for y in c["lignes"] if self.regles.de_tresorerie(y["compte"])):
            self.caisse.append((jour, caisse, c["libelle"], numero))
        if f := c.get("facture"):
            echeance = f["echeance"] and date.fromisoformat(f["echeance"])
            self.factures[numero] = Facture(
                numero, f["sens"], f["compte"], f["tiers"], c["libelle"], jour, echeance, f["montant"], f["montant"],
                e["auteur"], f["projet"],
            )  # fmt: skip
        if g := c.get("suivi"):
            engagement = self.engagements[g["numero"]]
            engagement.reste -= g["montant"]
            if engagement.reporte and engagement.poste[0] == DEPENSE:
                x.paye_sur_restes[self.regles.chapitres[engagement.poste[1]].section] += g["paye"]
        if r := c.get("reglement"):
            self.factures[r["facture"]].reste -= r["montant"]
        if annulee := c.get("annule"):
            self.annulees |= {annulee, numero}
            avant = self.pieces[annulee]["contenu"]
            if avant.get("facture"):
                self.factures[annulee].reste = 0
            if r := avant.get("reglement"):
                self.factures[r["facture"]].reste += r["montant"]
            if g := avant.get("suivi"):
                engagement = self.engagements[g["numero"]]
                engagement.reste += g["montant"]
                if engagement.reporte and engagement.poste[0] == DEPENSE:
                    x.paye_sur_restes[self.regles.chapitres[engagement.poste[1]].section] -= g["paye"]

    def _mouvoir(self, table: dict, annee: int, lignes: list[dict]) -> None:
        for x in lignes:
            m = table.setdefault((annee, x["compte"], x["projet"]), [0, 0])
            m[0] += x["debit"]
            m[1] += x["credit"]

    def reprendre(self, jour: date, soldes: Mapping[str, object], piece: str, auteur: str, inscrit_le=None) -> str:
        """Enter what the body owned and owed when these books started: positive for a debit, negative for a credit."""
        if self.pieces:
            raise Irregularite("Les soldes de départ s'inscrivent avant toute autre écriture")
        lignes = []
        for compte, valeur in soldes.items():
            if self.regles.nature(compte) in (CHARGE, PRODUIT, PIED):
                raise Irregularite(f"Compte {compte} : seuls les comptes de bilan se reprennent")
            m = self.regles.lire_montant(valeur)
            lignes += [self._ligne(compte, m)] if m else []
        if ecart := sum(x["debit"] - x["credit"] for x in lignes):
            raise Irregularite(f"Les soldes de départ ne sont pas équilibrés : {self._dit(abs(ecart))} d'écart")
        if not lignes:
            raise Irregularite("Aucun solde à reprendre")
        return self._passer("ecrire", jour, lignes, "Soldes de départ", piece, auteur, inscrit_le, effets={})

    @staticmethod
    def _ligne(compte: str, montant: int, projet: str | None = None) -> dict:
        """A line from a signed amount in the smallest unit: a debit when it is positive."""
        cotes = {"debit": max(montant, 0), "credit": max(-montant, 0)}
        return {"compte": compte, **cotes, "projet": projet, "chapitre": None}

    def ecrire(self, jour: date, libelle: str, lignes: Iterable[Ligne], piece: str, auteur: str, inscrit_le=None) -> str:
        """Any balanced entry: depreciation, wages in detail, volunteer work. Its effect on the budget comes from its accounts."""
        lignes = list(lignes)
        if self.regles.separation and any(self.regles.de_tresorerie(x.compte) for x in lignes):
            raise Irregularite("Ici, un paiement passe par l'ordre d'une personne et le règlement d'une autre")
        return self._passer("ecrire", jour, self._lignes(lignes), libelle, piece, auteur, inscrit_le)

    def ordonner(
        self, jour: date, sens: str, compte: str, montant, tiers: str, libelle: str, piece: str, auteur: str,
        engagement: str | None = None, solde: bool = False, echeance: date | None = None, projet: str | None = None,
        inscrit_le: date | None = None,
    ) -> str:  # fmt: skip
        """Recognise a bill once the service is done, or income once it is due. Nothing is paid yet.

        `solde` says that nothing more will come under this commitment.
        """
        m, poste, g = self._positif(montant), situer(self.regles, sens, compte), None
        if not tiers.strip():
            raise Irregularite("Une facture dit à qui elle est due, ou par qui")
        if engagement:
            g = self._engagement(engagement)
            if g.poste[:2] != poste[:2]:
                raise Irregularite(f"{engagement} porte sur le chapitre {g.poste[1]} en {g.poste[0]}s")
            if g.tiers != tiers:
                raise Irregularite(f"{engagement} est pris envers un autre tiers")
            if not g.reste:
                raise Irregularite(f"{engagement} est déjà soldé")
            projet = projet or g.projet
        autre = self.regles.contrepartie(sens, compte)
        if echeance is None and self.regles.delai_paiement:
            echeance = self.regles.delai_paiement.fin(jour, self.calendrier)
        signe = 1 if sens == DEPENSE else -1
        lignes = [self._ligne(compte, signe * m, projet), self._ligne(autre, -signe * m)]
        facture = {"sens": sens, "compte": autre, "tiers": tiers, "montant": m, "projet": projet}
        facture["echeance"] = echeance and echeance.isoformat()
        paye = min(m, g.reste) if g else 0
        suivi = {"suivi": {"numero": engagement, "montant": g.reste if solde else paye, "paye": paye}} if g else {}
        return self._passer(
            "ordonner", jour, lignes, libelle, piece, auteur, inscrit_le, {poste: m}, g, facture=facture, **suivi
        )  # fmt: skip

    def ordonner_detail(
        self, jour: date, detail: Iterable[tuple[str, object]], compte: str, tiers: str, libelle: str, piece: str, auteur: str,
        echeance: date | None = None, inscrit_le: date | None = None,
    ) -> str:  # fmt: skip
        """One bill that several expense accounts share, owed on the account `compte`: what a payroll owes to each body."""
        if not tiers.strip():
            raise Irregularite("Une facture dit à qui elle est due")
        lues = [(c, self.regles.lire_montant(m)) for c, m in detail]
        if (total_du := sum(m for _, m in lues)) <= 0:
            raise Irregularite("Une facture porte un montant positif")
        if self.regles.nature(compte) != TIERS or any(self.regles.nature(c) != CHARGE for c, _ in lues):
            raise Irregularite("Une facture répartie va de comptes de charges à un compte de tiers")
        for c in (compte, *(c for c, _ in lues)):
            if not self.regles.connait(c):
                raise Irregularite(f"Compte {c} : il n'est pas au plan de comptes")
        lignes = [self._ligne(c, m) for c, m in lues if m] + [self._ligne(compte, -total_du)]
        facture = {"sens": DEPENSE, "compte": compte, "tiers": tiers, "montant": total_du, "projet": None}
        facture["echeance"] = echeance and echeance.isoformat()
        return self._passer("ordonner", jour, lignes, libelle, piece, auteur, inscrit_le, facture=facture)

    def regler(
        self, jour: date, numero: str, compte: str, auteur: str, montant=None, piece: str = "relevé bancaire",
        inscrit_le: date | None = None,
    ) -> str:  # fmt: skip
        """Pay a bill, or receive what is owed to us, in full or in part, through an account of cash or bank."""
        if (f := self.factures.get(numero)) is None:
            raise Irregularite(f"Facture introuvable : {numero}")
        m = f.reste if montant is None else self._positif(montant)
        if not f.reste or m > f.reste:
            raise Irregularite(f"{numero} : il reste {self._dit(f.reste)} à régler")
        if jour < f.jour:
            raise Irregularite(f"{numero} n'était pas encore enregistrée ce jour-là")
        if not self.regles.de_tresorerie(compte):
            raise Irregularite(f"Le compte {compte} n'est pas un compte de trésorerie")
        if self.regles.separation and auteur == f.auteur:
            raise Irregularite("Qui ordonne une opération ne la règle pas")
        signe = 1 if f.sens == DEPENSE else -1
        lignes = [self._ligne(f.compte, signe * m), self._ligne(compte, -signe * m)]
        reglement = {"facture": numero, "montant": m}
        return self._passer("payer", jour, lignes, f.libelle, piece, auteur, inscrit_le, {}, reglement=reglement)

    def comptant(
        self, jour: date, sens: str, compte: str, montant, libelle: str, piece: str, par: str, auteur: str,
        projet: str | None = None, inscrit_le: date | None = None,
    ) -> str:  # fmt: skip
        """An expense or income paid on the spot, through the account `par`: enough for a body that only follows its cash."""
        if self.regles.separation:
            raise Irregularite("Ici, un paiement passe par l'ordre d'une personne et le règlement d'une autre")
        if not self.regles.de_tresorerie(par):
            raise Irregularite(f"Le compte {par} n'est pas un compte de trésorerie")
        m, poste = self._positif(montant), situer(self.regles, sens, compte)
        signe = 1 if sens == DEPENSE else -1
        lignes = [self._ligne(compte, signe * m, projet), self._ligne(par, -signe * m)]
        return self._passer("payer", jour, lignes, libelle, piece, auteur, inscrit_le, {poste: m})

    def contrepasser(self, jour: date, numero: str, motif: str, auteur: str, inscrit_le: date | None = None) -> str:
        """Undo an entry by its opposite, in the same year. Both stay in the books."""
        if numero not in self.pieces:
            raise Irregularite(f"Écriture introuvable : {numero}")
        c = self.pieces[numero]["contenu"]
        if numero in self.annulees:
            raise Irregularite(f"{numero} est déjà annulée")
        if self.annee(jour) != c["annee"]:
            raise Irregularite("Une écriture s'annule dans son propre exercice ; ensuite, passer une écriture de correction")
        if jour < date.fromisoformat(self.pieces[numero]["jour"]):
            raise Irregularite("Une écriture ne s'annule pas avant d'avoir été passée")
        if (f := self.factures.get(numero)) and f.reste != f.montant:
            raise Irregularite(f"{numero} est déjà réglée, au moins en partie : annuler d'abord son règlement")
        if not motif.strip():
            raise Irregularite("Une annulation dit pourquoi")
        lignes = [x | {"debit": x["credit"], "credit": x["debit"]} for x in c["lignes"]]
        effets = {p: -m for p, m in _de_liste(c["budget"]).items()}
        libelle = f"Annulation de {numero} : {motif}"
        return self._passer("ecrire", jour, lignes, libelle, c["piece"], auteur, inscrit_le, effets, annule=numero)

    # --- The end of a year

    def solde(self, compte: str, annee: int | None = None, projet: str | None = None) -> int:
        """Debit less credit of an account and those below it: for one year, or since the books started."""
        tables = [self.mouvements] if annee is not None else [self.mouvements, self.clotures]
        return sum(
            d - c
            for t in tables
            for (a, code, p), (d, c) in t.items()
            if code.startswith(compte) and annee in (None, a) and projet in (None, p)
        )

    def mettre_de_cote(self, annee: int, auteur: str, inscrit_le: date | None = None) -> list[str]:
        """Set aside what was given for a project and not spent yet, or take it back as the project is carried out.

        Run it once every expense of the year is in. When a project has several kinds of income, its expenses use them in the
        order of the rules.
        """
        x, passees = self._en_cours(annee), []
        projets = sorted({p for _, _, p in self.mouvements if p})
        speciaux = tuple(c for d in self.regles.dedies for c in (d.mise_de_cote, d.reprise))
        for projet in projets:
            depenses = sum(
                d - c
                for (a, compte, p), (d, c) in self.mouvements.items()
                if a == annee and p == projet and self.regles.nature(compte) == CHARGE and not compte.startswith(speciaux)
            )
            for r in self.regles.dedies:
                attente = -self.solde(r.bilan, projet=projet)
                ressources = -sum(self.solde(c, annee, projet) for c in r.ressources)
                # What this year already moved is in `attente`, so take it out to compute the whole year again.
                deja = self.solde(r.mise_de_cote, annee, projet) + self.solde(r.reprise, annee, projet)
                recu = attente - deja + ressources
                utilise = max(0, min(depenses, recu))
                depenses -= utilise
                if not (ecart := max(0, recu - utilise) - attente):
                    continue
                compte = r.mise_de_cote if ecart > 0 else r.reprise
                lignes = [self._ligne(compte, ecart, projet), self._ligne(r.bilan, -ecart, projet)]
                libelle = f"{'Reste à employer' if ecart > 0 else 'Emploi'} des fonds du projet {projet}"
                passees.append(self._passer("ecrire", x.fin, lignes, libelle, "calcul de fin d'année", auteur, inscrit_le))
        return passees

    def resultat(self, annee: int) -> int:
        """Income less expenses of the year."""
        return -sum(d - c for (a, x, _), (d, c) in self.mouvements.items() if a == annee and self._de_gestion(x))

    def _de_gestion(self, compte: str) -> bool:
        return self.regles.nature(compte) in (CHARGE, PRODUIT)

    def resultats_budget(self, annee: int) -> dict[str, int]:
        """The result of each section, with the one carried over from past years."""
        x, r, resultats = self.exercice(annee), self.regles, {}
        for code, s in r.sections.items():
            chapitres = chapitres_de(r, code)
            reporte = total(x.credits, RECETTE, {s.report}) - total(x.credits, DEPENSE, {s.report})
            resultats[code] = total(x.execute, RECETTE, chapitres) - total(x.execute, DEPENSE, chapitres) + reporte
        return resultats

    def restes(self, annee: int) -> dict[Poste, int]:
        """Commitments still open: on a closed year, those it handed over."""
        x, suivant = self.exercice(annee), self.suivant(annee)
        if x.clos:
            return dict(self.exercices[suivant].restes)
        return {p: m for p, m in ajouter(self._engages(x), self._engages(x, RECETTE)).items() if m}

    def proposer_affectation(self, annee: int) -> dict[str, int]:
        """What the surplus must cover first, and what is left for the assembly to decide. Amounts in the smallest unit."""
        if (a := self.regles.affectation) is None:
            return {"besoin": 0, "reserve": 0, "libre": self.resultat(annee)}
        resultats, restes = self.resultats_budget(annee), self.restes(annee)
        chapitres = chapitres_de(self.regles, a.couvre)
        besoin = -(resultats[a.couvre] + total(restes, RECETTE, chapitres) - total(restes, DEPENSE, chapitres))
        besoin = max(0, besoin)
        reserve = min(besoin, max(0, resultats[a.origine]))
        return {"besoin": besoin, "reserve": reserve, "libre": resultats[a.origine] - reserve}

    def cloturer(self, annee: int, jour: date, acte: str, auteur: str) -> str | None:
        """Close a year for good, once its accounts are approved. Its result goes to the balance sheet, open commitments to the
        next year. Returns the number of the closing entry, or None when nothing happened that year."""
        x = self._en_cours(annee)
        if (avant := self.precedent(annee)) is not None and not self.exercices[avant].clos:
            raise Irregularite(f"Clore d'abord l'exercice {self.exercices[avant].nom}")
        if jour <= x.fin:
            raise Irregularite("Un exercice se clôt une fois terminé")
        if (suivant := self.suivant(annee)) is None:
            raise Irregularite("Ouvrir d'abord l'exercice suivant : il reçoit ce qui reste à payer")
        if not acte.strip():
            raise Irregularite("Une clôture porte la référence de la décision qui approuve les comptes")
        lignes = []
        for (a, compte, projet), (d, c) in sorted(self.mouvements.items(), key=lambda kv: (kv[0][1], kv[0][2] or "")):
            if a == annee and d != c and self.regles.nature(compte) in (CHARGE, PRODUIT, PIED):
                lignes.append(self._ligne(compte, c - d, projet))
        if resultat := self.resultat(annee):
            compte = self.regles.resultat["excedent" if resultat > 0 else "deficit"]
            lignes.append(self._ligne(compte, -resultat))
        numero = self._numero(annee) if lignes else None
        self._inscrire(
            "cloturer", "cloture", jour, jour, auteur,
            annee=annee, suivant=suivant, acte=acte, numero=numero, lignes=lignes, restes=_en_liste(self.restes(annee)),
        )  # fmt: skip
        return numero

    def _a_cloture(self, c: dict, jour: date, e: dict) -> None:
        self.exercices[c["annee"]].clos = jour
        self._mouvoir(self.clotures, c["annee"], c["lignes"])
        suivant = self.exercices[c["suivant"]]
        suivant.restes = _de_liste(c["restes"])
        for g in self.engagements.values():
            if g.annee == c["annee"] and g.reste:
                g.annee, g.reporte = c["suivant"], True

    def affecter(self, annee: int, jour: date, parts: Mapping[str, object], acte: str, auteur: str, inscrit_le=None) -> str:
        """Share out the result of a closed year, as the assembly decided. A negative part is taken from that account."""
        x, r = self.exercice(annee), self.regles
        if not x.clos:
            raise Irregularite(f"L'exercice {x.nom} n'est pas encore clos")
        if any(p["contenu"].get("affectation") == annee and n not in self.annulees for n, p in self.pieces.items()):
            raise Irregularite(f"Le résultat {x.nom} est déjà affecté")
        if not (resultat := self.resultat(annee)):
            raise Irregularite(f"L'exercice {x.nom} n'a ni excédent ni déficit")
        if not acte.strip():
            raise Irregularite("Une affectation porte la référence de la décision qui l'adopte")
        lues = {compte: r.lire_montant(v) for compte, v in parts.items()}
        if sum(lues.values()) != resultat:
            raise Irregularite(f"Le résultat à affecter est de {self._dit(resultat)}, pas de {self._dit(sum(lues.values()))}")
        if faux := [c for c in lues if not r.connait(c) or self._de_gestion(c)]:
            raise Irregularite(f"Le résultat ne s'affecte pas au compte {', '.join(faux)}")
        if r.affectation:
            reserve = self.proposer_affectation(annee)["reserve"]
            if (mis := sum(m for c, m in lues.items() if c.startswith(r.affectation.compte))) < reserve:
                couvre = r.sections[r.affectation.couvre].nom.lower()
                raise Irregularite(
                    f"Il faut d'abord {self._dit(reserve)} pour couvrir la section {couvre}, et non {self._dit(mis)}"
                )
        source = r.resultat["excedent" if resultat > 0 else "deficit"]
        lignes = [self._ligne(source, resultat), *(self._ligne(c, -m) for c, m in lues.items() if m)]
        libelle = f"Affectation du résultat {x.nom}"
        return self._passer("ecrire", jour, lignes, libelle, acte, auteur, inscrit_le, affectation=annee)


def _en_liste(credits: Mapping[Poste, int]) -> list:
    return [[*p, m] for p, m in sorted(credits.items()) if m]


def _de_liste(lignes: list) -> dict[Poste, int]:
    return {(sens, chapitre, compte): m for sens, chapitre, compte, m in lignes}


def lire_comptes(
    chemin: Path, regles: ReglesComptables, institution: str, autorise: Autorise | None = None,
    calendrier: Calendrier = CALENDRIER_ORDINAIRE,
) -> Comptes:  # fmt: skip
    """The books as last saved. An altered register is refused."""
    comptes = Comptes(regles, institution, autorise, calendrier)
    comptes.entrees = [json.loads(ligne) for ligne in chemin.read_text(encoding="utf-8").splitlines()]
    if erreurs := comptes.verifier():
        raise Irregularite(f"Registre altéré. {erreurs[0]}")
    for e in comptes.entrees:
        comptes._appliquer(e)
    return comptes
