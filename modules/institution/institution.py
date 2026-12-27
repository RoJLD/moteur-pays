"""What every institution with members does: a journal, members, offices, general meetings, accounts to approve, and what waits.

It holds no rule of its own. Members are in `registres`, money in `comptabilite`, votes in `deliberation`; what ties them is a
journal, chained like the others. Everyone is a random code there, so a member can be erased and the journal stays whole.

The pieces of `pieces/` add how money comes in and where the result goes, by the methods gathered under « What each piece adds ».
Each action goes through whole or not at all: a wrong payment leaves neither half a member nor half an entry.
"""

import copy
import functools
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from typing import ClassVar

from modules.comptabilite.etats import bilan, compte_de_resultat, echeances, execution
from modules.comptabilite.livre import Comptes, de, lire_comptes
from modules.deliberation.assemblees import Convocation, Point, Seance, verifier_proces_verbal
from modules.deliberation.textes import empreinte
from modules.deliberation.votes import ADOPTE
from modules.droits.mandats import Mandat
from modules.institution.statuts import StatutsInstitution, ajouts
from modules.registres.registres import ACTIVE, lire_registres
from modules.reglement import Delai, Irregularite

ORIGINE = "0" * 64
DISCUSSION, RESOLUTION, COMPTES, BUDGET, ELECTION = "discussion", "resolution", "comptes", "budget", "election"
# What each kind of item needs, beside `code`, `genre` and `objet`, then what it may have.
POINTS = {
    DISCUSSION: ((), ()),
    RESOLUTION: (("texte",), ("vote",)),
    COMPTES: (("annee",), ()),
    BUDGET: (("annee", "lignes"), ()),
    ELECTION: (("fonction", "candidats"), ()),
}


@dataclass
class Reunion:
    code: str
    seance: date
    envoyee: date
    points: list[dict]
    textes: dict[str, str]  # fingerprint of what each item puts to the vote
    apres: date | None = None
    pv: dict | None = None


def d_un_bloc(methode):
    """Try on a copy, then keep the copy: an error half way leaves the institution as it was."""

    @functools.wraps(methode)
    def jouer(self, *a, **k):
        essai = copy.deepcopy(self)
        resultat = methode(essai, *a, **k)
        self.__dict__.update(essai.__dict__)
        self.comptes.autorise = self.peut
        return resultat

    return jouer


class Institution:
    POINTS: ClassVar[dict] = POINTS
    ENTREE: ClassVar[dict[str, bool]] = {}  # what one joins with, and whether it is needed

    def __init_subclass__(cls, **options):
        super().__init_subclass__(**options)
        cls.POINTS, cls.ENTREE = dict(POINTS), {}
        for points in ajouts(cls, "POINTS_EN_PLUS"):
            for genre, (requis, permis) in points.items():
                avant = cls.POINTS.get(genre, ((), ()))
                cls.POINTS[genre] = (avant[0] + requis, avant[1] + permis)
        for entree in ajouts(cls, "ENTREE_EN_PLUS"):
            cls.ENTREE |= entree

    def __init__(self, statuts: StatutsInstitution, institution: str):
        self.statuts, self.institution = statuts, institution
        self.registres = statuts.nouveaux_registres()
        self.comptes = Comptes(statuts.regles_comptables, institution, self.peut)
        self.vie: list[dict] = []
        self.organisation: str | None = None  # its own record
        self.mandats: list[Mandat] = []
        self.termes: dict[str, date | None] = {}  # mandate to the end of its term
        self.reunions: dict[str, Reunion] = {}
        self.a_declarer: date | None = None  # day the officers changed, until it is declared

    # --- What each piece adds. A piece calls `super()`, so that several work together.

    def _registre_voulu(self, entree: Mapping) -> str | None:
        """`personnes` or `organisations`, when what one joins with is only for one of them."""
        return None

    def _refus_de_fiche(self, entree: Mapping) -> str:
        return "Cette fiche ne peut pas être celle d'un membre"

    def _accueillir(self, jour: date, membre: str, entree: Mapping, auteur: str) -> None:
        """What a new member owes or brings: a first fee, shares."""

    def _a_regler(self, membre: str, jour: date) -> str | None:
        """What the member must still pay before voting, or None."""
        return None

    def _absorbe(self) -> int:
        """What was kept from past years, and absorbs losses before the members do."""
        return 0

    def _au_depart(self, jour: date, membre: str, auteur: str) -> None:
        """Before a member's record closes."""

    def _avant_oubli(self, membre: str) -> None:
        """Refuse to erase someone to whom something is still owed."""

    def _repartition(self, point: dict) -> object | None:
        """How the result of the year is shared out, when it is more than carried over. The members vote on it too."""

    def _affectation(self, point: dict, resultat: int, repartition) -> Mapping[str, object]:
        """Which accounts receive the result of the year. One piece answers: `report` or `partage`."""
        raise NotImplementedError

    def _apres_affectation(self, point: dict, repartition, jour: date, auteur: str, acte: str) -> None:
        """Once the accounts are closed and their result shared out."""

    def _decider_autre(self, point: dict, jour: date, auteur: str, acte: str) -> str | None:
        """Carry out an item that only one piece knows."""
        return None

    def _dire(self, point: dict) -> list[str]:
        """What an item decides, in words anyone can read, with no name in it."""
        r, genre = self.comptes.regles, point["genre"]
        if genre == RESOLUTION:
            return [str(point["texte"])]
        if genre == BUDGET:
            lignes = [f"{sens} {poste} : {r.ecrire_montant(r.lire_montant(m))}" for sens, poste, m, *_ in point["lignes"]]
            return [f"Le budget {point['annee']} est voté.", *lignes]
        if genre == COMPTES:
            resultat = self.comptes.resultat(point["annee"])
            return [f"Les comptes {point['annee']} sont approuvés. Résultat : {r.ecrire_montant(resultat)}"]
        return []

    def _donner_effet(self, decisions: list[tuple[dict, str]], seance: date, jour: date, auteur: str, code: str) -> list[str]:
        """What follows the vote: decisions are carried out at once, unless a piece makes them wait."""
        return self._executer(decisions, seance, jour, auteur, code)

    def _rattraper(self, jour: date, auteur: str) -> None:
        """In a trial: carry out what is voted and still waits."""

    def _en_attente(self) -> set[int]:
        """The years whose accounts are approved, and wait to be closed."""
        return set()

    def _partages(self) -> list:
        """What a copy may share: rules never change, nor do entries once written."""
        r = [self.statuts, self.registres.regles, self.comptes.regles]
        return [*r, *self.vie, *self.comptes.entrees, *self.registres.journal, *self.registres.contenus.values()]

    def _tetes(self) -> dict[str, str]:
        """The last fingerprint of each other journal, kept in this one."""
        return {"registres": self.registres.tete, "comptes": self.comptes.tete}

    def _fichiers(self) -> list[tuple[str, list[dict]]]:
        return [("comptes.jsonl", self.comptes.entrees)]

    def _relire(self, dossier: Path) -> None:
        """Read back what a piece keeps in a file of its own."""

    def _taches(self, jour: date) -> list[tuple[date | None, str]]:
        """What waits, for each piece."""
        return []

    def __deepcopy__(self, memo):
        for x in self._partages():
            memo[id(x)] = x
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
        } | self._tetes() | {"precedente": self.tete}  # fmt: skip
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
        """One file for each journal. This one comes last, so that after a power cut it never knows more than the others."""
        dossier.mkdir(parents=True, exist_ok=True)
        self.registres.ecrire(dossier / "registres.json")
        for nom, entrees in [*self._fichiers(), ("vie.jsonl", self.vie)]:
            provisoire = dossier / f"{nom}.nouveau"
            lignes = "".join(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n" for e in entrees)
            provisoire.write_text(lignes, encoding="utf-8", newline="\n")
            provisoire.replace(dossier / nom)

    # --- Who may do what

    def peut(self, personne: str, geste: str, jour: date) -> bool:
        """Whether an office gives the right. `Comptes` asks it before every entry."""
        if geste not in self.statuts.GESTES:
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
            raise Irregularite(f"Votre fonction ne permet pas {de(self.statuts.GESTES[geste])}")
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

    def _lire_entree(self, voulu) -> Mapping:
        """What one joins with, by name. When only one thing is needed, it may be given alone."""
        requis = [k for k, v in self.ENTREE.items() if v]
        if not isinstance(voulu, Mapping):
            voulu = {requis[0]: voulu} if len(requis) == 1 else {} if voulu is None else {"": voulu}
        if set(requis) - set(voulu) or set(voulu) - set(self.ENTREE):
            raise Irregularite(f"Pour adhérer, indiquer : {', '.join(requis) or 'rien'}")
        return voulu

    def _inscrire(
        self, jour: date, fiche: dict | str, auteur: str, entree: Mapping, organisation: bool = False, distincte: bool = False
    ) -> str:  # fmt: skip
        """Check who joins, and tie the record to the institution."""
        registre = self._registre_voulu(entree)
        if registre is None and isinstance(fiche, str):
            registre = next((k for k in ("personnes", "organisations") if self.statuts.fiches[k] == self._genre(fiche)), None)
        registre = self.statuts.fiches[registre or ("organisations" if organisation else "personnes")]
        membre = fiche if isinstance(fiche, str) else self.registres.inscrire(jour, registre, fiche, auteur, distincte=distincte)
        if membre == self.organisation or self._genre(membre) != registre:
            raise Irregularite(self._refus_de_fiche(entree))
        if self._adhesion(membre, jour):
            raise Irregularite("Cette fiche est déjà celle d'un membre")
        self.registres.lier(jour, self.statuts.fiches["lien"], membre, self.organisation, auteur)
        return membre

    @d_un_bloc
    def adherer(
        self, jour: date, fiche: dict | str, voulu, auteur: str, organisation: bool = False, distincte: bool = False
    ) -> str:  # fmt: skip
        """Enrol a member. `fiche` is what the register asks, or the code of a record already there.

        `voulu` is what they join with, such as {"tarif": "plein", "parts": 2}. `organisation` is for a new record whose fee does
        not say it.
        """
        self._exiger(auteur, "inscrire", jour)
        entree = self._lire_entree(voulu)
        membre = self._inscrire(jour, fiche, auteur, entree, organisation, distincte)
        self._accueillir(jour, membre, entree, auteur)
        return membre

    def a_jour(self, membre: str, jour: date) -> bool:
        """Whether the member paid what is needed to vote."""
        return self._a_regler(membre, jour) is None

    @d_un_bloc
    def fonder(
        self, jour: date, valeurs: dict | str, bureau: Mapping[str, Sequence[tuple[dict | str, str]]], debut: date | None = None,
        fin: date | None = None,
    ) -> dict[str, list[str]]:  # fmt: skip
        """Start: its own record, the first officers as (record, what they join with), the first year of accounts. Returns the members' codes.

        A record already in the registers is given by its code. Without `debut` and `fin`, the years already open are kept.
        """
        if self.vie:
            raise Irregularite("Cette institution existe déjà")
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
                raise Irregularite("La fiche de l'institution n'est pas celle d'une organisation active")
        else:
            organisation = self.registres.inscrire(jour, registre, valeurs, "fondation")
        self._noter(jour, "fondation", "fondation", organisation=organisation)
        codes, choix = {}, {}
        for fonction, personnes in bureau.items():
            codes[fonction] = []
            for fiche, voulu in personnes:
                entree = self._lire_entree(voulu)
                membre = self._inscrire(jour, fiche, "fondation", entree)
                self._noter(jour, "nomination", "fondation", **self._nommer(fonction, membre, jour, False), initiale=True)
                codes[fonction].append(membre)
                choix[membre] = entree
        qui = next((m for f in codes.values() for m in f if self.peut(m, "cloturer", jour)), None)
        if qui is None:
            raise Irregularite("Une fonction pourvue au moins doit pouvoir ouvrir les comptes (geste `cloturer`)")
        if debut is not None:
            self.comptes.ouvrir(debut, fin, qui, inscrit_le=jour)
        for membre, entree in choix.items():
            self._accueillir(jour, membre, entree, qui)
        return codes

    def _a_fondation(self, c: dict, jour: date) -> None:
        self.organisation = c["organisation"]

    def _genre(self, membre: str) -> str:
        return membre.rpartition("-")[0]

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
        self._au_depart(jour, membre, auteur)
        self.registres.delier(jour, lien.code, auteur, motif)
        self.registres.clore(jour, membre, auteur, motif)

    @d_un_bloc
    def effacer(self, jour: date, membre: str, auteur: str, demande: bool = False) -> None:
        """Forget who a former member was. Payments stay in the books, under a code that no longer leads to anyone."""
        self._exiger(auteur, "inscrire", jour)
        self._avant_oubli(membre)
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
        return self._a_regler(membre, jour) if v.a_jour else None

    def _fondation(self) -> date:
        return date.fromisoformat(self.vie[0]["jour"])

    def electeurs(self, jour: date) -> list[str]:
        """In the order they joined."""
        liens = sorted(self._adhesions(jour), key=lambda x: x.depuis)
        return [x.de for x in liens if self._empechement(x.de, x, jour) is None]

    def _exact(self, unites: int) -> str:
        """An amount as `Comptes` reads it."""
        d = self.comptes.regles.decimales
        return f"{unites // 10**d}.{unites % 10**d:0{d}}" if d else str(unites)

    # --- General meetings

    def _texte(self, point: dict) -> str | None:
        """The fingerprint of what is put to the vote, so that nobody changes it after the notice."""
        if point["genre"] in (DISCUSSION, ELECTION):
            return None
        contenu = {k: v for k, v in point.items() if k not in ("code", "objet")}
        if point["genre"] == COMPTES:
            c, annee = self.comptes, point["annee"]
            contenu["comptes"] = [compte_de_resultat(c, annee), bilan(c, annee), [str(x) for x in execution(c, annee)]]
            if (repartition := self._repartition(point)) is not None:
                contenu["repartition"] = asdict(repartition)
        return empreinte(json.loads(json.dumps(contenu, ensure_ascii=False, default=str)))

    def _verifier_point(self, p: dict) -> None:
        if p.get("genre") not in self.POINTS:
            raise Irregularite(f"Genre de point inconnu : {p.get('genre')}. Prévus : {', '.join(self.POINTS)}")
        requis, permis = self.POINTS[p["genre"]]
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
        essai._rattraper(seance, auteur)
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
        return self._donner_effet(decisions, r.seance, jour, auteur, code)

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
        if p["genre"] == RESOLUTION:
            return "Résolution adoptée"
        return self._decider_autre(p, jour, auteur, acte)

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
        # Worked out before the closing, which changes the reserves it depends on.
        repartition = self._repartition(p)
        parts = self._affectation(p, resultat, repartition)
        c.cloturer(annee, jour, acte, auteur)
        if resultat:
            c.affecter(annee, jour, parts, acte, auteur)
        self._apres_affectation(p, repartition, jour, auteur, acte)
        return f"Comptes {c.exercice(annee).nom} approuvés"

    def _signe(self, unites: int) -> str:
        return ("-" if unites < 0 else "") + self._exact(abs(unites))

    # --- What waits

    def a_faire(self, jour: date) -> list[tuple[date | None, str]]:
        """What the officers have to do, with its last day when there is one, the most urgent first. Nothing is sent."""
        s, taches = self.statuts, self._taches(jour)
        for annee, x in self.comptes.exercices.items():
            if not x.clos and x.fin < jour and annee not in self._en_attente():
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


def lire_institution(classe: type[Institution], dossier: Path, statuts: StatutsInstitution, institution: str) -> Institution:
    """The institution as last saved. A file altered, or older than the others, is refused."""
    a = classe(statuts, institution)
    a.registres = lire_registres(dossier / "registres.json", statuts.regles_registres)
    a.comptes = lire_comptes(dossier / "comptes.jsonl", statuts.regles_comptables, institution, a.peut)
    a._relire(dossier)
    a.vie = [json.loads(ligne) for ligne in (dossier / "vie.jsonl").read_text(encoding="utf-8").splitlines()]
    if fautes := a.verifier():
        raise Irregularite(f"Fichiers altérés. {fautes[0]}")
    for e in a.vie:
        a._appliquer(e)
    return a
