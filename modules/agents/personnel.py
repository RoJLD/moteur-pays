"""Who works here: posts, contracts, leave, unpaid absences and payslips, in a journal that can forget a person.

A person is a code of the register. Family, tax rate and wage are in the contents of the journal, never in its chain, nor in the
books: those only receive totals.
"""

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import ClassVar

from modules.agents.journal import Autorise, Journal
from modules.agents.paie import (
    MOIS,
    OUVRABLES,
    TRENTIEME,
    ReglesPaie,
    annuelle,
    bulletin,
    en_markdown,
    plafonner,
)
from modules.comptabilite.livre import Comptes, de
from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Irregularite

DEMANDE, ACCORDE, REFUSE = "demandé", "accordé", "refusé"
SEMAINE = (0, 1, 2, 3, 4)


def premier(jour: date) -> date:
    return jour.replace(day=1)


def suivant(mois: date) -> date:
    return premier(mois + timedelta(days=31))


@dataclass(frozen=True)
class Poste:
    code: str
    nom: str
    service: str
    acte: str  # the decision that creates it
    depuis: date
    jusqu_au: date | None = None  # the first day without it


@dataclass(frozen=True)
class Contrat:
    code: str
    personne: str
    regles: str
    emploi: str
    debut: date
    donnees: tuple[tuple[date, dict], ...]  # from this month, this information
    poste: str | None = None
    jours: tuple[int, ...] = SEMAINE  # days worked in the week, Monday is 0
    terme: date | None = None  # last day foreseen
    fin: date | None = None  # last day, once it is over
    motif: str = ""

    def actif(self, jour: date) -> bool:
        return self.debut <= jour and (self.fin is None or jour <= self.fin)

    def au(self, mois: date) -> dict:
        lues: dict = {}
        for depuis, valeurs in self.donnees:
            if depuis <= mois or depuis == self.donnees[0][0]:
                lues |= valeurs
        return lues


@dataclass(frozen=True)
class Conge:
    code: str
    contrat: str
    debut: date
    fin: date
    jours: Decimal
    etat: str = DEMANDE


@dataclass
class Dossier:
    """What one contract gathered."""

    absences: list[tuple[date, date]] = field(default_factory=list)  # unpaid
    bulletins: dict[date, dict] = field(default_factory=dict)


class Personnel(Journal):
    GESTES: ClassVar[dict[str, str]] = {
        "effectifs": "créer des emplois, recruter, modifier un contrat",
        "conges": "répondre aux demandes de congé",
        "payer": "établir la paie",
        "demander": "demander un congé",
    }

    def __init__(
        self,
        regles: Mapping[str, ReglesPaie],
        employeur: Mapping[str, float] | None = None,  # information that is the same for all, such as the accident rate
        autorise: Autorise | None = None,
        calendrier: Calendrier = CALENDRIER_ORDINAIRE,
    ):
        super().__init__(autorise)
        self.regles, self.employeur, self.calendrier = dict(regles), dict(employeur or {}), calendrier
        self.postes: dict[str, Poste] = {}
        self.contrats: dict[str, Contrat] = {}
        self.conges: dict[str, Conge] = {}
        self.dossiers: dict[str, Dossier] = {}
        self.passees: set[tuple[date, str]] = set()  # months already in the books, by kind of pay

    # --- Posts

    def creer_poste(self, jour: date, nom: str, service: str, acte: str, auteur: str, depuis: date | None = None) -> str:
        if not nom.strip() or not acte.strip():
            raise Irregularite("Un emploi a un nom et porte la référence de la décision qui le crée")
        code = f"emploi-{1 + sum(e['genre'] == 'poste' for e in self.journal)}"
        debut = (depuis or jour).isoformat()
        self._noter("effectifs", "poste", code, jour, auteur, nom=nom, service=service, acte=acte, depuis=debut)
        return code

    def _a_poste(self, code: str, c: dict, jour: date) -> None:
        self.postes[code] = Poste(code, c["nom"], c["service"], c["acte"], date.fromisoformat(c["depuis"]))

    def supprimer_poste(self, jour: date, code: str, acte: str, auteur: str) -> None:
        if (p := self.postes.get(code)) is None or p.jusqu_au:
            raise Irregularite(f"Emploi introuvable ou déjà supprimé : {code}")
        if not acte.strip():
            raise Irregularite("La suppression d'un emploi porte la référence de la décision")
        if self.occupant(code, jour):
            raise Irregularite("Cet emploi est occupé")
        self._noter("effectifs", "suppression", code, jour, auteur, acte=acte)

    def _a_suppression(self, code: str, c: dict, jour: date) -> None:
        self.postes[code] = replace(self.postes[code], jusqu_au=jour)

    def occupant(self, poste: str, jour: date) -> str | None:
        """The contract that holds a post that day, or later."""
        tenus = (c for c in self.contrats.values() if c.poste == poste)
        return next((c.code for c in tenus if c.fin is None or c.fin >= jour), None)

    # --- Contracts

    def _contrat(self, code: str) -> Contrat:
        if code not in self.contrats:
            raise Irregularite(f"Contrat introuvable : {code}")
        return self.contrats[code]

    def embaucher(
        self, jour: date, personne: str, regles: str, emploi: str, debut: date, donnees: Mapping[str, float], auteur: str,
        poste: str | None = None, jours: tuple[int, ...] = SEMAINE, terme: date | None = None,
    ) -> str:  # fmt: skip
        """Open a contract. `donnees` holds the wage or the index, working time, and what the payslip needs."""
        if regles not in self.regles:
            raise Irregularite(f"Paie inconnue : {regles}. Choix : {', '.join(self.regles)}")
        r = self.regles[regles]
        if not jours or set(jours) - set(range(7)) or (terme and terme < debut):
            raise Irregularite("Les jours travaillés vont de 0 (lundi) à 6, et le terme suit le début")
        if r.postes and poste is None:
            raise Irregularite("Ici, on ne recrute que sur un emploi créé par l'assemblée")
        if poste is not None:
            p = self.postes.get(poste)
            if p is None or p.depuis > debut or p.jusqu_au:
                raise Irregularite(f"Emploi inexistant à cette date : {poste}")
            if self.occupant(poste, debut):
                raise Irregularite(f"L'emploi {poste} est déjà occupé")
        self._essayer(r, debut, donnees)
        code = f"contrat-{1 + sum(e['genre'] == 'embauche' for e in self.journal)}"
        self._noter(
            "effectifs", "embauche", code, jour, auteur, personne=personne, regles=regles, emploi=emploi, debut=debut.isoformat(),
            donnees=dict(donnees), poste=poste, jours=sorted(jours), terme=terme and terme.isoformat(),
        )  # fmt: skip
        return code

    def _essayer(self, r: ReglesPaie, jour: date, donnees: Mapping[str, float]) -> None:
        """Refuse at once what could not be paid later, with the closest figures known."""
        mois = min(max(premier(jour), premier(r.valable[0])), premier(r.valable[1]))
        bulletin(r, mois, {**self.employeur, **donnees}, taux="0")

    def _a_embauche(self, code: str, c: dict, jour: date) -> None:
        debut = date.fromisoformat(c["debut"])
        self.contrats[code] = Contrat(
            code, c["personne"], c["regles"], c["emploi"], debut, ((premier(debut), c["donnees"]),), c["poste"], tuple(c["jours"]),
            c["terme"] and date.fromisoformat(c["terme"]),
        )  # fmt: skip
        self.dossiers[code] = Dossier()

    def modifier(self, jour: date, contrat: str, mois: date, donnees: Mapping[str, float], auteur: str) -> None:
        """New information from a month on: a raise, an index, a child. Months already paid do not change."""
        c, mois = self._contrat(contrat), premier(mois)
        r = self.regles[c.regles]
        if mois in self.dossiers[contrat].bulletins or mois < c.donnees[-1][0]:
            raise Irregularite(
                "Ce mois est déjà payé, ou un changement plus récent est inscrit : régulariser sur le mois suivant"
            )
        self._essayer(r, mois, {**c.au(mois), **donnees})
        self._noter("effectifs", "changement", contrat, jour, auteur, mois=mois.isoformat(), donnees=dict(donnees))

    def _a_changement(self, code: str, c: dict, jour: date) -> None:
        x = self.contrats[code]
        self.contrats[code] = replace(x, donnees=(*x.donnees, (date.fromisoformat(c["mois"]), c["donnees"])))

    def terminer(self, jour: date, contrat: str, fin: date, motif: str, auteur: str) -> None:
        """`fin` is the last day worked."""
        c = self._contrat(contrat)
        if c.fin or fin < c.debut or not motif.strip():
            raise Irregularite("Une fin de contrat dit pourquoi, suit le début, et ne s'inscrit qu'une fois")
        if any(m > premier(fin) for m in self.dossiers[contrat].bulletins):
            raise Irregularite("Un mois suivant est déjà payé")
        self._noter("effectifs", "depart", contrat, jour, auteur, fin=fin.isoformat(), motif=motif)

    def _a_depart(self, code: str, c: dict, jour: date) -> None:
        self.contrats[code] = replace(self.contrats[code], fin=date.fromisoformat(c["fin"]), motif=c["motif"])

    def presents(self, jour: date) -> list[Contrat]:
        return [c for c in self.contrats.values() if c.actif(jour)]

    # --- Leave

    def _annee_de_conges(self, r: ReglesPaie, jour: date) -> date:
        debut = date(jour.year, *r.conges.debut)
        return debut if debut <= jour else date(jour.year - 1, *r.conges.debut)

    def jours_de_conge(self, contrat: str, debut: date, fin: date) -> Decimal:
        """Days a leave uses, both ends included."""
        c = self._contrat(contrat)
        regle = self.regles[c.regles].conges
        if regle is None:
            raise Irregularite("Les règles de cette paie ne disent rien des congés")
        tous = [debut + timedelta(days=i) for i in range((fin - debut).days + 1)]
        if regle.jours == OUVRABLES:
            repos = max(self.calendrier.repos, default=6)  # the weekly rest: one day, even when two are not worked
            return Decimal(sum(j.weekday() != repos and j not in self.calendrier.feries for j in tous))
        return Decimal(sum(j.weekday() in c.jours and j not in self.calendrier.feries for j in tous))

    def acquis(self, contrat: str, debut: date, jour: date) -> Decimal:
        """Days earned over the year of leave that starts on `debut`, as known on a day."""
        c = self._contrat(contrat)
        regle = self.regles[c.regles].conges
        fin = date(debut.year + 1, debut.month, debut.day) - timedelta(days=1)
        de, a = max(debut, c.debut), min(fin, c.fin or fin)
        if regle.par_mois:
            a = min(a, jour)  # earned as one works
        if a < de:
            return Decimal(0)
        absents = sum(max(0, (min(a, y) - max(de, x)).days + 1) for x, y in self.dossiers[contrat].absences)
        lendemain = a + timedelta(days=1)
        mois = 12 * (lendemain.year - de.year) + lendemain.month - de.month
        mois = max(Decimal(0), mois + Decimal(lendemain.day - de.day - absents) / 30)
        if regle.par_mois:
            part = lire_mois(regle.par_mois)
            return plafonner(part * mois.quantize(Decimal(1), "ROUND_FLOOR"), regle.arrondi)
        return plafonner(regle.semaines * len(c.jours) * min(mois, Decimal(12)) / 12, regle.arrondi)

    def solde_conges(self, contrat: str, jour: date) -> Decimal:
        """Days left to take: the oldest go first, and those whose time is over are lost."""
        c = self._contrat(contrat)
        r = self.regles[c.regles]
        if r.conges is None:
            raise Irregularite("Les règles de cette paie ne disent rien des congés")
        pris = sorted((x for x in self.conges.values() if x.contrat == contrat and x.etat != REFUSE), key=lambda x: x.debut)
        annee, lots = self._annee_de_conges(r, c.debut), []
        while annee <= jour:
            fin = date(annee.year + 1, annee.month, annee.day) - timedelta(days=1)
            lots.append([annee, r.conges.report.fin(fin), self.acquis(contrat, annee, jour)])
            annee = date(annee.year + 1, annee.month, annee.day)
        manque = Decimal(0)
        for x in pris:
            reste = x.jours
            for lot in lots:
                if lot[0] <= x.debut <= lot[1]:
                    part = min(reste, lot[2])
                    lot[2] -= part
                    reste -= part
            manque += reste
        return sum((lot[2] for lot in lots if jour <= lot[1]), Decimal(0)) - manque

    def demander_conge(self, jour: date, contrat: str, debut: date, fin: date, auteur: str) -> str:
        c = self._contrat(contrat)
        if fin < debut or not (c.actif(debut) and c.actif(fin)):
            raise Irregularite("Un congé finit après avoir commencé, pendant le contrat")
        if any(x.contrat == contrat and x.etat != REFUSE and x.debut <= fin and debut <= x.fin for x in self.conges.values()):
            raise Irregularite("Un autre congé couvre déjà une partie de ces jours")
        jours = self.jours_de_conge(contrat, debut, fin)
        if not jours:
            raise Irregularite("Aucun de ces jours n'est à prendre sur les congés")
        if jours > (solde := self.solde_conges(contrat, debut)):
            raise Irregularite(f"{jours} jours demandés, {solde.normalize():f} disponibles au {debut:%d/%m/%Y}")
        code = f"conge-{1 + sum(e['genre'] == 'conge' for e in self.journal)}"
        # Under the code of the contract, so that erasing it takes this away too.
        self._noter(
            "demander", "conge", contrat, jour, auteur, conge=code, debut=debut.isoformat(), fin=fin.isoformat(), jours=str(jours)
        )
        return code

    def _a_conge(self, code: str, c: dict, jour: date) -> None:
        debut, fin = date.fromisoformat(c["debut"]), date.fromisoformat(c["fin"])
        self.conges[c["conge"]] = Conge(c["conge"], code, debut, fin, Decimal(c["jours"]))

    def repondre_conge(self, jour: date, conge: str, accorde: bool, auteur: str, motif: str = "") -> None:
        x = self.conges.get(conge)
        if x is None or x.etat != DEMANDE:
            raise Irregularite("Congé introuvable, ou déjà traité")
        if not accorde and not motif.strip():
            raise Irregularite("Un refus dit pourquoi")
        if auteur in (x.contrat, self.contrats[x.contrat].personne):
            raise Irregularite("Personne n'accorde son propre congé")
        self._noter("conges", "reponse", x.contrat, jour, auteur, conge=conge, accorde=accorde, motif=motif)

    def _a_reponse(self, code: str, c: dict, jour: date) -> None:
        self.conges[c["conge"]] = replace(self.conges[c["conge"]], etat=ACCORDE if c["accorde"] else REFUSE)

    # --- Pay

    def absence(self, jour: date, contrat: str, debut: date, fin: date, auteur: str) -> None:
        """Days without pay. The reason is not asked: a payslip must not tell of a strike, nor the file of an illness."""
        c = self._contrat(contrat)
        if fin < debut or not (c.actif(debut) and c.actif(fin)):
            raise Irregularite("Une absence finit après avoir commencé, pendant le contrat")
        if any(x <= fin and debut <= y for x, y in self.dossiers[contrat].absences):
            raise Irregularite("Une absence couvre déjà une partie de ces jours")
        if any(premier(debut) <= m <= fin for m in self.dossiers[contrat].bulletins):
            raise Irregularite("Un de ces mois est déjà payé : retenir le montant sur les primes du mois suivant")
        self._noter("effectifs", "absence", contrat, jour, auteur, debut=debut.isoformat(), fin=fin.isoformat())

    def _a_absence(self, code: str, c: dict, jour: date) -> None:
        self.dossiers[code].absences.append((date.fromisoformat(c["debut"]), date.fromisoformat(c["fin"])))

    def part_du_mois(self, contrat: str, mois: date) -> float:
        """What is due of a month, for whoever comes, leaves or is absent."""
        c, dernier = self._contrat(contrat), suivant(mois) - timedelta(days=1)
        de, a = max(c.debut, mois), min(c.fin or dernier, dernier)
        if a < de:
            return 0.0
        absents = [(max(x, de), min(y, a)) for x, y in self.dossiers[contrat].absences if x <= a and y >= de]
        if self.regles[c.regles].prorata == TRENTIEME:
            jours = (30 if a == dernier else min(a.day, 30)) - min(de.day, 30) + 1
            return max(0, jours - sum((y - x).days + 1 for x, y in absents)) / 30

        def ouvres(x: date, y: date) -> int:
            return sum((x + timedelta(days=i)).weekday() in c.jours for i in range((y - x).days + 1))

        return (ouvres(de, a) - sum(ouvres(x, y) for x, y in absents)) / ouvres(mois, dernier)

    def a_payer(self, mois: date) -> list[str]:
        fin = suivant(mois) - timedelta(days=1)
        return [
            c.code for c in self.contrats.values()
            if c.debut <= fin and (c.fin is None or c.fin >= mois) and mois not in self.dossiers[c.code].bulletins
        ]  # fmt: skip

    def preparer(
        self, contrat: str, mois: date, variables: Mapping[str, float] | None = None, taux: str | None = None
    ) -> dict:  # fmt: skip
        """The payslip as it would be, to read before signing it. `variables` holds what is true of this month only."""
        c, mois = self._contrat(contrat), premier(mois)
        if mois in (faits := self.dossiers[contrat].bulletins):
            raise Irregularite(f"La paie de {MOIS[mois.month - 1]} {mois.year} est déjà établie")
        r = self.regles[c.regles]
        attendu = suivant(max(faits)) if faits else max(premier(c.debut), r.valable[0])
        if mois != attendu:
            raise Irregularite(f"La prochaine paie de {contrat} est celle de {MOIS[attendu.month - 1]} {attendu.year}")
        if not (part := self.part_du_mois(contrat, mois)) and (c.fin and c.fin < mois):
            raise Irregularite("Ce contrat est terminé")
        avant = faits.get(premier(mois - timedelta(days=1))) if mois.month > 1 else None
        donnees = {**self.employeur, **c.au(mois), **(variables or {})}
        return bulletin(r, mois, donnees, part, avant and avant["cumuls"], taux)

    def payer(
        self, jour: date, mois: date, auteur: str, variables: Mapping[str, Mapping[str, float]] | None = None,
        taux: Mapping[str, str] | None = None,
    ) -> dict[str, dict]:  # fmt: skip
        """Establish every payslip of the month, or none. `variables` and `taux` go by contract."""
        mois, variables, taux = premier(mois), variables or {}, taux or {}
        contrats = self.a_payer(mois)
        if inconnus := (set(variables) | set(taux)) - set(contrats):
            raise Irregularite(f"Aucune paie à établir pour {', '.join(sorted(inconnus))}")
        if not contrats:
            raise Irregularite("Aucune paie à établir pour ce mois")
        faits = {c: self.preparer(c, mois, variables.get(c), taux.get(c)) for c in contrats}
        for c, b in faits.items():
            self._noter("payer", "bulletin", c, jour, auteur, **b)
        return faits

    def _a_bulletin(self, code: str, c: dict, jour: date) -> None:
        self.dossiers[code].bulletins[date.fromisoformat(c["mois"])] = c

    def bulletin_lisible(self, contrat: str, mois: date, employeur: str, personne: str) -> str:
        """`employeur` holds name, address and official number; `personne` the name, found in the register."""
        c = self._contrat(contrat)
        if (b := self.dossiers[contrat].bulletins.get(premier(mois))) is None:
            raise Irregularite("Cette paie n'est pas établie")
        return en_markdown(self.regles[c.regles], b, employeur, personne, c.emploi)

    # --- In the books

    def _par_regles(self, mois: date) -> dict[str, list[dict]]:
        tries: dict[str, list[dict]] = {}
        for c in self.contrats.values():
            if b := self.dossiers[c.code].bulletins.get(mois):
                tries.setdefault(c.regles, []).append(b)
        return tries

    def comptabiliser(self, comptes: Comptes, mois: date, jour: date, auteur: str) -> list[str]:
        """One bill for the staff, one for each body: totals only. Returns their numbers, to be paid like any other bill."""
        mois = premier(mois)
        if restent := self.a_payer(mois):
            raise Irregularite(f"Paies à établir d'abord : {', '.join(restent)}")
        if any(m == mois for m, _ in self.passees):
            raise Irregularite("Ce mois est déjà dans les comptes")
        if not (tries := self._par_regles(mois)):
            raise Irregularite("Aucune paie pour ce mois")
        nom, factures = f"{MOIS[mois.month - 1]} {mois.year}", []
        for code, bulletins in tries.items():
            r = self.regles[code]
            bruts: dict[str, int] = {}
            for b in bulletins:
                for g in b["gains"]:
                    bruts[g["compte"]] = bruts.get(g["compte"], 0) + g["montant"]
            salaires = next(iter(r.gains.values())).compte
            dus: dict[str, dict[str, int]] = {}
            for b in bulletins:
                for x in b["lignes"]:
                    d = dus.setdefault(x["organisme"], {})
                    d[salaires] = d.get(salaires, 0) + x["agent"]
                    d[x["compte"]] = d.get(x["compte"], 0) + x["employeur"]
                if r.impot and b["impot"]:
                    d = dus.setdefault(r.impot.organisme, {})
                    d[salaires] = d.get(salaires, 0) + b["impot"]
            # What the person's own share pays to others is wage too: the net is the rest.
            nets = dict(bruts)
            nets[salaires] = nets.get(salaires, 0) - sum(b["retenues"] + b["impot"] for b in bulletins)
            factures.append((nets, r.comptes["net"], "personnel", f"Salaires nets, {nom}", suivant(mois) - timedelta(days=1), r))
            for organisme, d in dus.items():
                o = r.organismes[organisme]
                factures.append((d, o.compte, organisme, f"{o.nom}, {nom}", suivant(mois).replace(day=o.jour), r))

        def inscrire(livre: Comptes) -> list[str]:
            numeros = []
            for detail, compte, tiers, libelle, echeance, r in factures:
                if lignes := [(c, r.decimal(m)) for c, m in detail.items() if m]:
                    echeance = max(jour, echeance)
                    numeros.append(livre.ordonner_detail(jour, lignes, compte, tiers, libelle, f"Paie, {nom}", auteur, echeance))
            return numeros

        inscrire(copy.deepcopy(comptes))  # all the bills, or none: a missing credit is found here
        self._noter("payer", "comptes", f"mois-{mois:%Y-%m}", jour, auteur, regles=sorted(tries))
        return inscrire(comptes)

    def _a_comptes(self, code: str, c: dict, jour: date) -> None:
        mois = date.fromisoformat(f"{code.removeprefix('mois-')}-01")
        self.passees |= {(mois, r) for r in c["regles"]}

    def annuelles(self, annee: int) -> list[tuple[str, str, int]]:
        """Taxes on the payroll of the year so far: name, body, amount."""
        resultat = []
        for code, r in self.regles.items():
            salaires = []
            for c in self.contrats.values():
                faits = [m for m in self.dossiers[c.code].bulletins if m.year == annee]
                if c.regles == code and faits:
                    cumuls = self.dossiers[c.code].bulletins[max(faits)]["cumuls"]
                    salaires.append({"salaire_brut": float(r.decimal(cumuls["brut"])), "mois_payes": cumuls["mois_payes"]})
            resultat += [(a.nom, a.organisme, annuelle(r, a, annee, salaires)) for a in r.annuelles if salaires]
        return resultat

    # --- What waits

    def a_faire(self, jour: date) -> list[tuple[date | None, str]]:
        taches: list[tuple[date | None, str]] = []
        mois = premier(jour)
        for m in (premier(mois - timedelta(days=1)), mois):
            if a := self.a_payer(m):
                echeance = suivant(m) - timedelta(days=1)
                taches.append((echeance, f"Établir {len(a)} paie(s) {de(MOIS[m.month - 1])} {m.year}"))
        if n := sum(x.etat == DEMANDE for x in self.conges.values()):
            taches.append((None, f"Répondre à {n} demande(s) de congé"))
        for c in self.presents(jour):
            if c.terme and c.fin is None and c.terme <= jour + timedelta(days=60):
                taches.append((c.terme, f"Prévoir la fin ou la suite de {c.code}"))
        for r in {self.contrats[c].regles for c in self.contrats}:
            fin = self.regles[r].valable[1]
            if fin <= jour + timedelta(days=60):
                taches.append((fin, f"Inscrire les taux de l'année suivante : {self.regles[r].nom}"))
        if effacables := self.a_effacer(jour):
            taches.append((None, f"Effacer {len(effacables)} dossier(s) dont le délai de conservation est passé"))
        return sorted(taches, key=lambda t: (t[0] or date.min, t[1]))

    def a_effacer(self, jour: date) -> list[str]:
        """Contracts that ended long enough ago. Someone erases them: nothing goes by itself."""
        finis = (c for c in self.contrats.values() if c.fin)
        return [c.code for c in finis if self.regles[c.regles].conservation.fin(c.fin) < jour]

    def effacer(self, jour: date, contrat: str, auteur: str) -> None:
        if contrat not in self.a_effacer(jour):
            raise Irregularite("Ce dossier est introuvable, en cours, ou encore à conserver")
        self._oublier("effectifs", contrat, jour, auteur)

    def _a_effacement(self, code: str, c: dict, jour: date) -> None:
        self.contrats.pop(code, None)
        self.dossiers.pop(code, None)
        self.conges = {k: x for k, x in self.conges.items() if x.contrat != code}


def lire_mois(texte: str) -> Decimal:
    """Days earned a month, written "5/2" or "2"."""
    haut, _, bas = texte.partition("/")
    return Decimal(haut) / Decimal(bas or 1)
