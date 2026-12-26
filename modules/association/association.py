"""An association from day to day: members, fees, gifts, general meetings, offices and accounts, tied together.

It holds no rule of its own. Members are in `registres`, money in `comptabilite`, votes in `deliberation`; what ties them is a
journal, chained like the others. Everyone is a random code there, so a member can be erased and the journal stays whole.

Each action goes through whole or not at all: a wrong payment leaves neither half a member nor half an entry.
"""

import copy
import functools
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path

from modules.association.statuts import GESTES, Statuts
from modules.comptabilite.etats import bilan, compte_de_resultat, echeances, execution
from modules.comptabilite.livre import Comptes, de, lire_comptes
from modules.comptabilite.regles import RECETTE
from modules.deliberation.assemblees import Convocation, Point, Seance, verifier_proces_verbal
from modules.deliberation.textes import empreinte
from modules.deliberation.votes import ADOPTE
from modules.droits.mandats import Mandat
from modules.registres.registres import ACTIVE, lire_registres
from modules.reglement import Delai, Irregularite

ORIGINE = "0" * 64
DISCUSSION, RESOLUTION, COMPTES, BUDGET, TARIFS, ELECTION = "discussion", "resolution", "comptes", "budget", "tarifs", "election"
# What each kind of item needs, beside `code`, `genre` and `objet`, then what it may have.
POINTS = {
    DISCUSSION: ((), ()),
    RESOLUTION: (("texte",), ("vote",)),
    COMPTES: (("annee",), ("parts",)),
    BUDGET: (("annee", "lignes"), ()),
    TARIFS: (("montants", "depuis"), ()),
    ELECTION: (("fonction", "candidats"), ()),
}


@dataclass
class Appel:
    """A fee asked for one period."""

    code: str
    membre: str
    tarif: str
    debut: date
    fin: date  # the first day after the period
    montant: int
    echeance: date
    piece: str | None  # the entry of the books, when a fee counts as soon as it is called
    versements: list[tuple[date, int]] = field(default_factory=list)
    dispense: date | None = None  # excused from that day: it counts as paid
    annule: bool = False  # called by mistake: it covers nothing

    def reste(self, jour: date = date.max) -> int:
        if self.annule or (self.dispense and self.dispense <= jour):
            return 0
        return self.montant - sum(m for j, m in self.versements if j <= jour)

    def paye(self, jour: date) -> bool:
        return not self.annule and self.reste(jour) <= 0


@dataclass(frozen=True)
class Don:
    jour: date
    donateur: str | None  # None for an anonymous gift
    montant: int
    piece: str
    appel: str | None = None  # the fee it pays, when it is one


@dataclass
class Reunion:
    code: str
    seance: date
    envoyee: date
    points: list[dict]
    textes: dict[str, str]  # fingerprint of what each item puts to the vote
    apres: date | None = None
    pv: dict | None = None


def _le(c: dict, jour: date) -> date:
    """The day it happened, when it was written down later."""
    return date.fromisoformat(c["le"]) if "le" in c else jour


def d_un_bloc(methode):
    """Try on a copy, then keep the copy: an error half way leaves the association as it was."""

    @functools.wraps(methode)
    def jouer(self, *a, **k):
        essai = copy.deepcopy(self)
        resultat = methode(essai, *a, **k)
        self.__dict__.update(essai.__dict__)
        self.comptes.autorise = self.peut
        return resultat

    return jouer


class Association:
    def __init__(self, statuts: Statuts, institution: str):
        self.statuts, self.institution = statuts, institution
        self.registres = statuts.nouveaux_registres()
        self.comptes = Comptes(statuts.regles_comptables, institution, self.peut)
        self.vie: list[dict] = []
        self.organisation: str | None = None  # its own record
        self.appels: dict[str, Appel] = {}
        self.dons: list[Don] = []
        self.recus: list[dict] = []
        self.mandats: list[Mandat] = []
        self.termes: dict[str, date | None] = {}  # mandate to the end of its term
        self.reunions: dict[str, Reunion] = {}
        self.montants: list[tuple[date, dict[str, int]]] = [(date.min, {t: statuts.montant(t) for t in statuts.tarifs})]
        self.a_declarer: date | None = None  # day the officers changed, until it is declared

    def __deepcopy__(self, memo):
        # The rules never change, nor do entries once written: sharing them keeps a copy cheap.
        for r in (self.statuts, self.registres.regles, self.comptes.regles):
            memo[id(r)] = r
        for e in (*self.vie, *self.comptes.entrees, *self.registres.journal, *self.registres.contenus.values()):
            memo[id(e)] = e
        copie = object.__new__(type(self))
        memo[id(self)] = copie
        for k, v in self.__dict__.items():
            copie.__dict__[k] = copy.deepcopy(v, memo)
        return copie

    # --- The journal

    @property
    def tete(self) -> str:
        return self.vie[-1]["empreinte"] if self.vie else ORIGINE

    def _noter(self, jour: date, genre: str, auteur: str, **contenu) -> None:
        if self.vie and jour < date.fromisoformat(self.vie[-1]["jour"]):
            raise Irregularite("Une écriture ne peut pas être datée avant la précédente")
        corps = {
            "rang": len(self.vie) + 1, "jour": jour.isoformat(), "genre": genre, "auteur": auteur, "contenu": contenu,
            "registres": self.registres.tete, "comptes": self.comptes.tete, "precedente": self.tete,
        }  # fmt: skip
        corps = json.loads(json.dumps(corps, ensure_ascii=False, default=str))
        self._appliquer(corps)
        self.vie.append(corps | {"empreinte": empreinte(corps)})

    def _appliquer(self, e: dict) -> None:
        getattr(self, f"_a_{e['genre']}")(e["contenu"], date.fromisoformat(e["jour"]))

    def verifier(self, tete: str | None = None) -> list[str]:
        """What shows that a file was altered, or that one of the three is older than the others."""
        fautes, precedente = [], ORIGINE
        for rang, e in enumerate(self.vie, 1):
            corps = {k: v for k, v in e.items() if k != "empreinte"}
            if e.get("rang") != rang or e.get("precedente") != precedente or e.get("empreinte") != empreinte(corps):
                fautes.append(f"Journal, écriture {rang} : elle a été modifiée, ou ne suit pas la précédente")
            precedente = e.get("empreinte")
        if tete not in (None, ORIGINE) and tete not in {e.get("empreinte") for e in self.vie}:
            fautes.append("L'empreinte publiée ne figure plus dans le journal : la fin a été coupée ou réécrite")
        dernier = self.vie[-1] if self.vie else {"registres": None, "comptes": None}
        return fautes + self.registres.verifier(dernier["registres"]) + self.comptes.verifier(dernier["comptes"])

    def ecrire(self, dossier: Path) -> None:
        """Three files. The journal comes last, so that after a power cut it never knows more than the others."""
        dossier.mkdir(parents=True, exist_ok=True)
        self.registres.ecrire(dossier / "registres.json")
        for nom, entrees in (("comptes.jsonl", self.comptes.entrees), ("vie.jsonl", self.vie)):
            provisoire = dossier / f"{nom}.nouveau"
            lignes = "".join(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n" for e in entrees)
            provisoire.write_text(lignes, encoding="utf-8", newline="\n")
            provisoire.replace(dossier / nom)

    # --- Who may do what

    def peut(self, personne: str, geste: str, jour: date) -> bool:
        """Whether an office gives the right. `Comptes` asks it before every entry."""
        if geste not in GESTES:
            raise ValueError(f"unknown act: {geste}")
        return any(geste in self.statuts.fonctions[m.role].gestes for m in self.bureau(jour) if m.personne == personne)

    @staticmethod
    def _inscription(jour: date, inscrit_le: date | None) -> tuple[date, dict]:
        """The day it is written down, and the day it happened when that is another one."""
        inscrit_le = inscrit_le or jour
        if inscrit_le < jour:
            raise Irregularite("Une opération ne s'inscrit pas avant d'avoir eu lieu")
        return inscrit_le, {} if inscrit_le == jour else {"le": jour}

    def _exiger(self, personne: str, geste: str, jour: date) -> None:
        """Only inside `d_un_bloc`. The right to the act covers the entries that the act itself makes in the books."""
        if not self.peut(personne, geste, jour):
            raise Irregularite(f"Votre fonction ne permet pas {de(GESTES[geste])}")
        self.comptes.autorise = None  # until the end of the block

    def bureau(self, jour: date) -> list[Mandat]:
        return [m for m in self.mandats if m.actif(jour)]

    def _nommer(self, fonction: str, personne: str, jour: date, remplacer: bool) -> dict:
        """The change an election makes: who comes in, who goes out."""
        f, sortants = self.statuts.fonctions[fonction], []
        en_place = [m for m in self.bureau(jour) if m.role == fonction]
        if deja := [m for m in en_place if m.personne == personne]:
            sortants += deja  # elected again: a new term
        elif len(en_place) >= f.nombre:
            if not remplacer:
                raise Irregularite(f"{f.nom} : {f.nombre} personne(s) au plus")
            sortants.append(min(en_place, key=lambda m: (self.termes[m.code] or date.max, m.debut)))
        if not self.statuts.cumul:
            sortants += [m for m in self.bureau(jour) if m.personne == personne and m.role != fonction]
        terme = self.statuts.mandat and self.statuts.mandat.fin(jour)
        return {"debut": jour, "fonction": fonction, "personne": personne, "terme": terme, "sortants": [m.code for m in sortants]}

    def _a_nomination(self, c: dict, jour: date) -> None:
        jour = date.fromisoformat(c["debut"])  # the day of the election, not the day it is written down
        self._clore_mandats(c["sortants"], jour)
        code = f"mandat-{len(self.mandats) + 1}"
        self.mandats.append(Mandat(code, c["personne"], c["fonction"], jour))
        self.termes[code] = c["terme"] and date.fromisoformat(c["terme"])
        if not c.get("initiale"):  # the first officers are declared with the association itself
            self.a_declarer = self.a_declarer or jour

    def _clore_mandats(self, codes: Sequence[str], jour: date) -> None:
        self.mandats = [replace(m, fin=max(jour, m.debut)) if m.code in codes else m for m in self.mandats]

    @d_un_bloc
    def declarer(self, jour: date, reference: str, auteur: str) -> None:
        """Note that the change of officers was declared to the authorities."""
        self._exiger(auteur, "declarer", jour)
        if self.a_declarer is None:
            raise Irregularite("Aucun changement de dirigeants à déclarer")
        if not reference.strip():
            raise Irregularite("Une déclaration porte la référence du récépissé")
        self._noter(jour, "declaration", auteur, reference=reference)

    def _a_declaration(self, c: dict, jour: date) -> None:
        self.a_declarer = None

    # --- Members

    @d_un_bloc
    def fonder(
        self, jour: date, valeurs: dict | str, bureau: Mapping[str, Sequence[tuple[dict | str, str]]], debut: date | None = None,
        fin: date | None = None,
    ) -> dict[str, list[str]]:  # fmt: skip
        """Start: its own record, the first officers as (record, fee), the first year of accounts. Returns the members' codes.

        A record already in the registers is given by its code. Without `debut` and `fin`, the years already open are kept.
        """
        if self.vie:
            raise Irregularite("Cette association existe déjà")
        if (debut is None) != (fin is None):
            raise Irregularite("Un exercice a un début et une fin")
        if debut is None and not any(x.clos is None for x in self.comptes.exercices.values()):
            raise Irregularite("Aucun exercice ouvert : indiquer les dates du premier")
        if inconnues := set(bureau) - set(self.statuts.fonctions):
            raise Irregularite(f"Fonctions que les statuts ne prévoient pas : {', '.join(sorted(inconnues))}")
        for code, f in self.statuts.fonctions.items():
            if len(bureau.get(code, ())) < f.minimum:
                raise Irregularite(f"{f.nom} : il faut {f.minimum} personne(s)")
        registre = self.statuts.fiches["organisations"]
        if isinstance(valeurs, str):
            organisation = valeurs
            if self._genre(valeurs) != registre or self.registres.etat(valeurs, jour) != ACTIVE:
                raise Irregularite("La fiche de l'association n'est pas celle d'une organisation active")
        else:
            organisation = self.registres.inscrire(jour, registre, valeurs, "fondation")
        self._noter(jour, "fondation", "fondation", organisation=organisation)
        codes, tarifs = {}, {}
        for fonction, personnes in bureau.items():
            codes[fonction] = []
            for fiche, tarif in personnes:
                membre = self._inscrire(jour, fiche, "fondation", tarif, False)
                self._noter(jour, "nomination", "fondation", **self._nommer(fonction, membre, jour, False), initiale=True)
                codes[fonction].append(membre)
                tarifs[membre] = tarif
        qui = next((m for f in codes.values() for m in f if self.peut(m, "cloturer", jour)), None)
        if qui is None:
            raise Irregularite("Une fonction pourvue au moins doit pouvoir ouvrir les comptes (geste `cloturer`)")
        if debut is not None:
            self.comptes.ouvrir(debut, fin, qui, inscrit_le=jour)
        for membre, tarif in tarifs.items():
            self._appeler(jour, membre, tarif, self.statuts.periode.contenant(jour), None, qui)
        return codes

    def _a_fondation(self, c: dict, jour: date) -> None:
        self.organisation = c["organisation"]

    def _genre(self, membre: str) -> str:
        return membre.rpartition("-")[0]

    def _inscrire(self, jour: date, fiche: dict | str, auteur: str, tarif: str, distincte: bool) -> str:
        if tarif not in self.statuts.tarifs:
            raise Irregularite(f"Tarif inconnu : {tarif}. Prévus : {', '.join(self.statuts.tarifs)}")
        registre = self.statuts.fiches["organisations" if self.statuts.tarifs[tarif].organisation else "personnes"]
        membre = fiche if isinstance(fiche, str) else self.registres.inscrire(jour, registre, fiche, auteur, distincte=distincte)
        if membre == self.organisation or self._genre(membre) != registre:
            raise Irregularite(f"Le tarif « {self.statuts.tarifs[tarif].nom} » ne convient pas à cette fiche")
        self.registres.lier(jour, self.statuts.fiches["lien"], membre, self.organisation, auteur)
        return membre

    @d_un_bloc
    def adherer(
        self, jour: date, fiche: dict | str, tarif: str, auteur: str, montant=None, distincte: bool = False
    ) -> str:  # fmt: skip
        """Enrol a member and call the first fee. `fiche` is what the register asks, or the code of a record already there."""
        self._exiger(auteur, "inscrire", jour)
        membre = self._inscrire(jour, fiche, auteur, tarif, distincte)
        self._appeler(jour, membre, tarif, self.statuts.periode.contenant(jour), montant, auteur)
        return membre

    @d_un_bloc
    def quitter(self, jour: date, membre: str, motif: str, auteur: str) -> None:
        """A member leaves or is excluded: offices end, the record closes, and the time before erasure starts.

        What the statutes ask before an exclusion, such as hearing the person, is for people to do.
        """
        self._exiger(auteur, "inscrire", jour)
        lien = self._adhesion(membre, jour)
        if lien is None:
            raise Irregularite("Cette fiche n'est pas celle d'un membre")
        if siens := [m.code for m in self.bureau(jour) if m.personne == membre]:
            self._noter(jour, "depart", auteur, mandats=siens)
        self.registres.delier(jour, lien.code, auteur, motif)
        self.registres.clore(jour, membre, auteur, motif)

    @d_un_bloc
    def effacer(self, jour: date, membre: str, auteur: str, demande: bool = False) -> None:
        """Forget who a former member was. Payments stay in the books, under a code that no longer leads to anyone."""
        self._exiger(auteur, "inscrire", jour)
        self.registres.effacer(jour, membre, auteur, demande)

    def _a_depart(self, c: dict, jour: date) -> None:
        self._clore_mandats(c["mandats"], jour)
        self.a_declarer = self.a_declarer or jour

    def _adhesion(self, membre: str, jour: date):
        return next((x for x in self._adhesions(jour) if x.de == membre), None)

    def _adhesions(self, jour: date):
        return self.registres.liens(self.organisation, jour, self.statuts.fiches["lien"])

    def membres(self, jour: date) -> list[str]:
        """In the order they joined."""
        return [x.de for x in sorted(self._adhesions(jour), key=lambda x: x.depuis)]

    def _age(self, membre: str, jour: date) -> int | None:
        if self._genre(membre) != self.statuts.fiches["personnes"]:
            return None
        ne = self.registres.lire(membre, jour).get(self.statuts.fiches["naissance"])
        return ne and jour.year - ne.year - ((jour.month, jour.day) < (ne.month, ne.day))

    def a_jour(self, membre: str, jour: date) -> bool:
        """Whether a period paid by that day still covers it, tolerance included."""
        return any(
            a.debut <= jour and a.paye(jour) and jour <= self.statuts.tolerance.fin(a.fin - timedelta(days=1))
            for a in self.appels.values()
            if a.membre == membre
        )

    def empechement(self, membre: str, jour: date) -> str | None:
        """Why this member cannot vote that day, or None."""
        return self._empechement(membre, self._adhesion(membre, jour), jour)

    def _empechement(self, membre: str, lien, jour: date) -> str | None:
        v = self.statuts.vote
        if lien is None:
            return "n'est pas membre"
        if v.anciennete and jour < (des := v.anciennete.fin(lien.depuis)) and lien.depuis > self._fondation():
            return f"vote à partir du {des:%d/%m/%Y}"
        if v.age_min is not None and self._genre(membre) == self.statuts.fiches["personnes"]:
            if (age := self._age(membre, jour)) is None:
                return "date de naissance à demander"
            if age < v.age_min:
                return f"a moins de {v.age_min} ans"
        if v.a_jour and not self.a_jour(membre, jour):
            return "cotisation à régler"
        return None

    def _fondation(self) -> date:
        return date.fromisoformat(self.vie[0]["jour"])

    def electeurs(self, jour: date) -> list[str]:
        """In the order they joined."""
        liens = sorted(self._adhesions(jour), key=lambda x: x.depuis)
        return [x.de for x in liens if self._empechement(x.de, x, jour) is None]

    # --- Fees

    def tarif(self, code: str, jour: date) -> int:
        """A fee on a day, as last voted."""
        return next(m[code] for depuis, m in reversed(self.montants) if depuis <= jour and code in m)

    def _appeler(self, jour: date, membre: str, tarif: str, debut: date, montant, auteur: str) -> str:
        t, r = self.statuts.tarifs[tarif], self.comptes.regles
        du = self.tarif(tarif, max(jour, debut))
        if montant is not None:
            if (donne := r.lire_montant(montant)) != du and not (t.libre and donne > du):
                raise Irregularite(f"{t.nom} : {r.ecrire_montant(du)}{' au moins' if t.libre else ''}")
            du = donne
        if t.selon_age:
            if (age := self._age(membre, max(jour, debut))) is None:
                raise Irregularite(f"{t.nom} : ce tarif demande la date de naissance")
            if not (t.age_min or 0) <= age <= (t.age_max if t.age_max is not None else age):
                raise Irregularite(f"{t.nom} : ce tarif ne convient pas à {age} ans")
        fin = self.statuts.periode.fin(debut)
        if any(a.membre == membre and not a.annule and a.debut < fin and debut < a.fin for a in self.appels.values()):
            raise Irregularite("La cotisation de cette période est déjà appelée")
        echeance, code = self.statuts.echeance.fin(max(jour, debut)), f"C-{len(self.appels) + 1:05}"
        piece = None
        if self.statuts.appel_comptabilise and du:
            compte = self.statuts.comptes["cotisations"]
            piece = self.comptes.ordonner(
                jour, RECETTE, compte, self._exact(du), membre, "Cotisation", code, auteur, echeance=echeance
            )
        self._noter(
            jour, "appel", auteur,
            code=code, membre=membre, tarif=tarif, debut=debut, fin=fin, montant=du, echeance=echeance, piece=piece,
        )  # fmt: skip
        return code

    def _exact(self, unites: int) -> str:
        """An amount as `Comptes` reads it."""
        d = self.comptes.regles.decimales
        return f"{unites // 10**d}.{unites % 10**d:0{d}}" if d else str(unites)

    def _a_appel(self, c: dict, jour: date) -> None:
        dates = {k: date.fromisoformat(c[k]) for k in ("debut", "fin", "echeance")}
        self.appels[c["code"]] = Appel(**(c | dates))

    @d_un_bloc
    def renouveler(self, jour: date, auteur: str, horizon: int = 45, tarifs: Mapping[str, str] | None = None) -> dict[str, str]:
        """Call the next fee of every member whose period ends within `horizon` days, or has ended.

        Returns the members left aside, with the reason: someone who turned 18 needs another fee, given in `tarifs`.
        """
        self._exiger(auteur, "encaisser", jour)
        ecartes, tarifs = {}, tarifs or {}
        for membre in self.membres(jour):
            siens = [a for a in self.appels.values() if a.membre == membre and not a.annule]
            dernier = max(siens, key=lambda a: a.fin, default=None)
            if dernier and (dernier.fin - jour).days > horizon:
                continue
            tarif = tarifs.get(membre, dernier.tarif if dernier else None)
            if tarif not in self.statuts.tarifs:
                ecartes[membre] = "tarif à choisir"
                continue
            # Someone who comes back after a gap does not pay for it.
            trop_vieux = dernier is None or self.statuts.periode.fin(dernier.fin) <= jour
            debut = self.statuts.periode.contenant(jour) if trop_vieux else dernier.fin
            try:
                self._appeler(jour, membre, tarif, debut, None, auteur)
            except Irregularite as err:
                ecartes[membre] = str(err)
        return ecartes

    @d_un_bloc
    def dispenser(self, jour: date, appel: str, motif: str, auteur: str) -> None:
        """Excuse a member from a fee: the period counts as paid."""
        self._lever(jour, appel, motif, auteur, True)

    @d_un_bloc
    def annuler_appel(self, jour: date, appel: str, motif: str, auteur: str, tarif: str | None = None) -> str | None:
        """Take back a fee called by mistake, and call it again at another rate if one is given."""
        self._lever(jour, appel, motif, auteur, False)
        a = self.appels[appel]
        return self._appeler(jour, a.membre, tarif, a.debut, None, auteur) if tarif else None

    def _lever(self, jour: date, appel: str, motif: str, auteur: str, dispense: bool) -> None:
        self._exiger(auteur, "encaisser", jour)
        a = self._appel(appel)
        if a.annule or a.dispense or a.reste() != a.montant or (dispense and not a.montant):
            raise Irregularite("Cette cotisation est déjà réglée, au moins en partie, ou levée")
        if not motif.strip():
            raise Irregularite("Une dispense ou une annulation dit pourquoi, sans rien de personnel")
        if a.piece:
            self.comptes.contrepasser(jour, a.piece, "cotisation levée", auteur)
        self._noter(jour, "levee", auteur, appel=appel, motif=motif, dispense=dispense)

    def _a_levee(self, c: dict, jour: date) -> None:
        a = self.appels[c["appel"]]
        if c["dispense"]:
            a.dispense = jour
        else:
            a.annule = True

    def _appel(self, code: str) -> Appel:
        if code not in self.appels:
            raise Irregularite(f"Cotisation introuvable : {code}")
        return self.appels[code]

    @d_un_bloc
    def encaisser(self, jour: date, appel: str, compte: str, piece: str, auteur: str, montant=None, inscrit_le: date | None = None
    ) -> None:  # fmt: skip
        """A member pays, in full or in part, into an account of cash or bank."""
        ecrit, le = self._inscription(jour, inscrit_le)
        self._exiger(auteur, "encaisser", ecrit)
        a, r = self._appel(appel), self.comptes.regles
        m = a.reste() if montant is None else r.lire_montant(montant)
        if not 0 < m <= a.reste():
            raise Irregularite(f"Il reste {r.ecrire_montant(a.reste())} à régler. Le surplus s'inscrit comme un don")
        if a.piece:
            entree = self.comptes.regler(jour, a.piece, compte, auteur, montant=self._exact(m), piece=piece, inscrit_le=ecrit)
        else:
            entree = self._recevoir(jour, "cotisations", m, "Cotisation", piece, compte, auteur, ecrit)
        self._noter(ecrit, "versement", auteur, appel=appel, membre=a.membre, montant=m, piece=entree, **le)

    def _recevoir(
        self, jour: date, quoi: str, m: int, libelle: str, piece: str, compte: str, auteur: str, inscrit_le: date, projet=None
    ) -> str:  # fmt: skip
        code = self.statuts.comptes[quoi]
        return self.comptes.comptant(
            jour, RECETTE, code, self._exact(m), libelle, piece, compte, auteur, projet=projet, inscrit_le=inscrit_le
        )

    def _a_versement(self, c: dict, jour: date) -> None:
        jour = _le(c, jour)
        self.appels[c["appel"]].versements.append((jour, c["montant"]))
        self.dons.append(Don(jour, c["membre"], c["montant"], c["piece"], c["appel"]))

    @d_un_bloc
    def rejeter(self, jour: date, piece: str, motif: str, auteur: str, inscrit_le: date | None = None) -> None:
        """Undo a payment or a gift that failed, such as a cheque returned by the bank. The fee is due again."""
        ecrit, le = self._inscription(jour, inscrit_le)
        self._exiger(auteur, "encaisser", ecrit)
        if not any(d.piece == piece for d in self.dons):
            raise Irregularite(f"Aucun versement ne porte la référence {piece}")
        self.comptes.contrepasser(jour, piece, motif, auteur, inscrit_le=ecrit)
        self._noter(ecrit, "rejet", auteur, piece=piece, **le)

    def _a_rejet(self, c: dict, jour: date) -> None:
        jour = _le(c, jour)
        don = next(d for d in self.dons if d.piece == c["piece"])
        self.dons.remove(don)
        if don.appel:
            self.appels[don.appel].versements.append((jour, -don.montant))

    def relances(self, jour: date) -> list[tuple[Appel, int]]:
        """Unpaid fees past their date, with how many reminders are due by now. Nothing is sent."""
        membres = set(self.membres(jour))
        dus = []
        for a in self.appels.values():
            retard = (jour - a.echeance).days
            if a.membre in membres and a.reste(jour) > 0 and retard > 0:
                dus.append((a, sum(retard > n for n in self.statuts.relances)))
        return sorted(dus, key=lambda x: x[0].echeance)

    # --- Gifts

    @d_un_bloc
    def donner(
        self, jour: date, montant, compte: str, piece: str, auteur: str, donateur: str | None = None, projet: str | None = None,
        inscrit_le: date | None = None,
    ) -> None:  # fmt: skip
        """A gift of money. `donateur` is the code of a record, a member or not; without it, no receipt is possible."""
        ecrit, le = self._inscription(jour, inscrit_le)
        self._exiger(auteur, "encaisser", ecrit)
        if donateur is not None:
            self.registres.etat(donateur, jour)
        if (m := self.comptes.regles.lire_montant(montant)) <= 0:
            raise Irregularite("Un montant est positif")
        entree = self._recevoir(jour, "dons", m, "Don", piece, compte, auteur, ecrit, projet)
        self._noter(ecrit, "don", auteur, donateur=donateur, montant=m, piece=entree, **le)

    def _a_don(self, c: dict, jour: date) -> None:
        self.dons.append(Don(_le(c, jour), c["donateur"], c["montant"], c["piece"]))

    @d_un_bloc
    def etablir_recu(self, jour: date, donateur: str, annee: int, auteur: str) -> dict:
        """What the tax receipt of a donor must say for a calendar year. It is to be copied on the official form and signed.

        The association answers for its right to issue one. Keep a copy: once the record is erased, the name is gone from here.
        """
        self._exiger(auteur, "encaisser", jour)
        if not self.statuts.recus.habilitee:
            raise Irregularite("Les statuts ne disent pas que l'association peut établir des reçus fiscaux")
        if jour <= date(annee, 12, 31):
            raise Irregularite("Le reçu d'une année s'établit une fois l'année finie")
        if any((x["donateur"], x["annee"]) == (donateur, annee) for x in self.recus):
            raise Irregularite("Le reçu de cette année est déjà établi")
        siens = [
            d for d in self.dons
            if d.donateur == donateur and d.jour.year == annee and (self.statuts.recus.cotisations or d.appel is None)
        ]  # fmt: skip
        if not siens:
            raise Irregularite("Aucun don cette année-là")
        numero = f"{annee}-{1 + sum(x['annee'] == annee for x in self.recus):04}"
        self._noter(
            jour, "recu", auteur, numero=numero, donateur=donateur, annee=annee, montant=sum(d.montant for d in siens),
            versements=[[d.jour, d.montant] for d in siens],
        )  # fmt: skip
        return self.recus[-1]

    def _a_recu(self, c: dict, jour: date) -> None:
        self.recus.append(c)

    def dons_a_declarer(self, annee: int) -> tuple[int, int]:
        """How many receipts, and for how much in all: what the yearly declaration asks."""
        siens = [x for x in self.recus if x["annee"] == annee]
        return len(siens), sum(x["montant"] for x in siens)

    # --- General meetings

    def _texte(self, point: dict) -> str | None:
        """The fingerprint of what is put to the vote, so that nobody changes it after the notice."""
        if point["genre"] in (DISCUSSION, ELECTION):
            return None
        contenu = {k: v for k, v in point.items() if k not in ("code", "objet")}
        if point["genre"] == COMPTES:
            c, annee = self.comptes, point["annee"]
            contenu["comptes"] = [compte_de_resultat(c, annee), bilan(c, annee), [str(x) for x in execution(c, annee)]]
        return empreinte(json.loads(json.dumps(contenu, ensure_ascii=False, default=str)))

    def _verifier_point(self, p: dict) -> None:
        if p.get("genre") not in POINTS:
            raise Irregularite(f"Genre de point inconnu : {p.get('genre')}. Prévus : {', '.join(POINTS)}")
        requis, permis = POINTS[p["genre"]]
        if manquants := {"code", "genre", "objet", *requis} - set(p):
            raise Irregularite(f"Point « {p.get('code')} » : il manque {', '.join(sorted(manquants))}")
        if inconnus := set(p) - {"code", "genre", "objet", *requis, *permis}:
            raise Irregularite(f"Point « {p['code']} » : champs inconnus, {', '.join(sorted(inconnus))}")
        if p["genre"] == RESOLUTION and p.get("vote", "ordinaire") not in set(self.statuts.votes) - {"election"}:
            raise Irregularite(f"Point « {p['code']} » : majorité inconnue, {p['vote']}")
        if p["genre"] == ELECTION and p["fonction"] not in self.statuts.fonctions:
            raise Irregularite(f"Fonction que les statuts ne prévoient pas : {p['fonction']}")

    @d_un_bloc
    def convoquer(
        self, jour: date, seance: date, points: Sequence[dict], auteur: str, apres_defaut_de_quorum: date | None = None
    ) -> str:
        """Call a general meeting and return its code. Every decision is tried first, so that none is voted in vain."""
        self._exiger(auteur, "convoquer", jour)
        points = [dict(p) for p in points]
        for p in points:
            self._verifier_point(p)
        convocation = self._convocation(seance, jour, points, {}, apres_defaut_de_quorum)
        Seance(self.statuts.regles_assemblee, convocation, [auteur], auteur)  # refuses a notice that comes too late
        for p in points:
            for candidat in p["candidats"] if p["genre"] == ELECTION else ():
                if motif := self._ineligible(candidat, seance):
                    raise Irregularite(f"Candidature impossible, {candidat} : {motif}")
        essai = copy.deepcopy(self)
        essai._executer(
            [(p, ADOPTE) for p in points if p["genre"] not in (DISCUSSION, ELECTION)], seance, seance, auteur, "essai"
        )
        code = f"AG-{seance.isoformat()}"
        if code in self.reunions:
            raise Irregularite("Une assemblée est déjà convoquée ce jour-là")
        textes = {p["code"]: self._texte(p) for p in points}
        self._noter(
            jour, "convocation", auteur,
            code=code, seance=seance, envoyee=jour, points=points, textes=textes, apres=apres_defaut_de_quorum,
        )  # fmt: skip
        return code

    def _ineligible(self, personne: str, jour: date) -> str | None:
        if self._genre(personne) != self.statuts.fiches["personnes"]:
            return "une organisation ne tient pas de fonction"
        lien = self._adhesion(personne, jour)
        return None if lien else "n'est pas membre"

    def _convocation(self, seance: date, envoyee: date, points: list[dict], textes: dict, apres: date | None) -> Convocation:
        lus = []
        for p in points:
            regle = {DISCUSSION: None, ELECTION: "election"}.get(p["genre"], p.get("vote", "ordinaire"))
            secret = p["genre"] == ELECTION
            regle = regle and self.statuts.regles_votes[regle]
            lus.append(Point(p["code"], p["objet"], regle, secret=secret, texte=textes.get(p["code"])))
        return Convocation(self.institution, "Assemblée générale", seance, envoyee, lus, apres_defaut_de_quorum=apres)

    def _a_convocation(self, c: dict, jour: date) -> None:
        apres = c["apres"] and date.fromisoformat(c["apres"])
        seance, envoyee = date.fromisoformat(c["seance"]), date.fromisoformat(c["envoyee"])
        self.reunions[c["code"]] = Reunion(c["code"], seance, envoyee, c["points"], c["textes"], apres)

    def _reunion(self, code: str) -> Reunion:
        if code not in self.reunions:
            raise Irregularite(f"Assemblée introuvable : {code}")
        if self.reunions[code].pv:
            raise Irregularite("Le procès-verbal de cette assemblée est déjà enregistré")
        return self.reunions[code]

    def ouvrir_seance(self, code: str, president: str, secretaire: str | None = None) -> Seance:
        """The sitting, ready for arrivals, proxies and votes. Its members are those who may vote that day."""
        r = self._reunion(code)
        for p in r.points:
            if self._texte(p) != r.textes[p["code"]]:
                raise Irregularite(f"« {p['objet']} » a changé depuis la convocation : convoquer de nouveau")
        convocation = self._convocation(r.seance, r.envoyee, r.points, r.textes, r.apres)
        return Seance(self.statuts.regles_assemblee, convocation, self.electeurs(r.seance), president, secretaire)

    @d_un_bloc
    def conclure(self, jour: date, code: str, pv: dict, auteur: str) -> list[str]:
        """Record the minutes and carry out what was adopted: accounts closed, budget voted, fees set, officers in place.

        Returns what was done, in words.
        """
        self._exiger(auteur, "convoquer", jour)
        r = self._reunion(code)
        if not verifier_proces_verbal(pv):
            raise Irregularite("Le procès-verbal a été modifié depuis la fin de la séance")
        if (pv["institution"], pv["seance"]) != (self.institution, r.seance.isoformat()):
            raise Irregularite("Le procès-verbal est celui d'une autre assemblée ou d'un autre jour")
        votes = {p["code"]: p for p in pv["points"]}
        if any(p["code"] not in votes or votes[p["code"]]["texte"] != r.textes[p["code"]] for p in r.points):
            raise Irregularite("Le procès-verbal ne porte pas sur l'ordre du jour de la convocation")
        for p in r.points:
            if votes[p["code"]]["votes"] and self._texte(p) != r.textes[p["code"]]:
                raise Irregularite(f"« {p['objet']} » a changé depuis le vote")
        self._noter(jour, "seance", auteur, code=code, pv=pv)
        decisions = [(p, votes[p["code"]]["issue"]) for p in r.points if votes[p["code"]]["issue"] is not None]
        return self._executer(decisions, r.seance, jour, auteur, code)

    def _a_seance(self, c: dict, jour: date) -> None:
        self.reunions[c["code"]].pv = c["pv"]

    def _executer(self, decisions: list[tuple[dict, str]], seance: date, jour: date, auteur: str, code: str) -> list[str]:
        """Carry out decisions, elections last. The assembly has the authority here, whoever writes them down."""
        ordonnees = sorted(decisions, key=lambda x: x[0]["genre"] == ELECTION)
        faits = [self._decider(p, issue, seance, jour, auteur, f"{code}, {p['code']}") for p, issue in ordonnees]
        return [f for f in faits if f]

    def _decider(self, p: dict, issue: str, seance: date, jour: date, auteur: str, acte: str) -> str | None:
        if p["genre"] == ELECTION:
            nom = self.statuts.fonctions[p["fonction"]].nom
            if motif := self._ineligible(issue, jour):
                return f"{nom} : élection sans effet, la personne élue {motif}"
            self._noter(jour, "nomination", auteur, **self._nommer(p["fonction"], issue, seance, True))
            return f"{nom} : nouveau mandat"
        if issue != ADOPTE:
            return None
        if p["genre"] == COMPTES:
            return self._approuver(p, jour, auteur, acte)
        if p["genre"] == BUDGET:
            while p["annee"] not in self.comptes.exercices:
                self._ouvrir_suivant(max(self.comptes.exercices), jour, auteur, p["annee"])
            self.comptes.voter(p["annee"], jour, p["lignes"], acte, auteur)
            return f"Budget {self.comptes.exercice(p['annee']).nom} voté"
        if p["genre"] == TARIFS:
            if inconnus := set(p["montants"]) - set(self.statuts.tarifs):
                raise Irregularite(f"Tarif inconnu : {', '.join(sorted(inconnus))}")
            montants = {k: self.comptes.regles.lire_montant(v) for k, v in p["montants"].items()}
            if min(montants.values()) < 0:
                raise Irregularite("Une cotisation n'est pas négative")
            self._noter(jour, "tarifs", auteur, montants=montants, depuis=p["depuis"], acte=acte)
            return "Cotisations fixées"
        return "Résolution adoptée" if p["genre"] == RESOLUTION else None

    def _a_tarifs(self, c: dict, jour: date) -> None:
        self.montants = sorted([*self.montants, (date.fromisoformat(c["depuis"]), c["montants"])], key=lambda x: x[0])

    def _ouvrir_suivant(self, annee: int, jour: date, auteur: str, voulue: int) -> None:
        x = self.comptes.exercice(annee)
        if voulue <= annee:
            raise Irregularite(f"Exercice {voulue} introuvable")
        debut = x.fin + timedelta(days=1)
        fin = Delai(mois=12).fin(debut) - timedelta(days=1)
        self.comptes.ouvrir(debut, fin, auteur, inscrit_le=jour)

    def _approuver(self, p: dict, jour: date, auteur: str, acte: str) -> str:
        c, annee = self.comptes, p["annee"]
        if c.exercice(annee) and c.suivant(annee) is None:
            self._ouvrir_suivant(annee, jour, auteur, annee + 1)
        resultat = c.resultat(annee)
        parts = p.get("parts") or {self.statuts.comptes["excedent" if resultat > 0 else "deficit"]: self._signe(resultat)}
        c.cloturer(annee, jour, acte, auteur)
        if resultat:
            c.affecter(annee, jour, parts, acte, auteur)
        return f"Comptes {c.exercice(annee).nom} approuvés"

    def _signe(self, unites: int) -> str:
        return ("-" if unites < 0 else "") + self._exact(abs(unites))

    # --- What waits

    def a_faire(self, jour: date) -> list[tuple[date | None, str]]:
        """What the officers have to do, with its last day when there is one, the most urgent first. Nothing is sent."""
        s, taches = self.statuts, []
        if dus := self.relances(jour):
            taches.append((None, f"Relancer {len(dus)} cotisation(s) en retard"))
        appelees: dict[str, date] = {}
        for a in self.appels.values():
            if not a.annule:
                appelees[a.membre] = max(a.fin, appelees.get(a.membre, date.min))
        if n := sum(appelees.get(m, date.min) <= jour for m in self.membres(jour)):
            taches.append((None, f"Appeler la nouvelle cotisation de {n} membre(s)"))
        for x in self.comptes.exercices.values():
            if not x.clos and x.fin < jour:
                limite = s.assemblee_annuelle and s.assemblee_annuelle.fin(x.fin)
                taches.append((limite, f"Faire approuver les comptes {x.nom} par l'assemblée générale"))
        for r in self.reunions.values():
            if r.pv is None and r.seance < jour:
                taches.append((None, f"Enregistrer le procès-verbal de l'assemblée du {r.seance:%d/%m/%Y}"))
        en_place = self.bureau(jour)
        for code, f in s.fonctions.items():
            siens = [m for m in en_place if m.role == code]
            if len(siens) < f.minimum:
                taches.append((None, f"Pourvoir une fonction vacante : {f.nom}"))
            taches += [(t, f"Élire de nouveau : {f.nom}") for m in siens if (t := self.termes[m.code]) and (t - jour).days <= 90]
        if self.a_declarer and s.declaration_dirigeants:
            taches.append((s.declaration_dirigeants.fin(self.a_declarer), "Déclarer le changement de dirigeants"))
        if n := len(self.registres.a_effacer(jour)):
            taches.append((None, f"Effacer {n} fiche(s) dont le délai de conservation est passé"))
        taches += [(None, x) for x in echeances(self.comptes, jour)]
        return sorted(taches, key=lambda x: x[0] or jour)


def lire_association(dossier: Path, statuts: Statuts, institution: str) -> Association:
    """The association as last saved. A file altered, or older than the others, is refused."""
    a = Association(statuts, institution)
    a.registres = lire_registres(dossier / "registres.json", statuts.regles_registres)
    a.comptes = lire_comptes(dossier / "comptes.jsonl", statuts.regles_comptables, institution, a.peut)
    a.vie = [json.loads(ligne) for ligne in (dossier / "vie.jsonl").read_text(encoding="utf-8").splitlines()]
    if fautes := a.verifier():
        raise Irregularite(f"Fichiers altérés. {fautes[0]}")
    for e in a.vie:
        a._appliquer(e)
    return a
