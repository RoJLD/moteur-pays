"""A municipality from day to day: its council decides, its acts become binding, and only then do they change anything.

It holds no rule of its own. A decision goes through four steps, each one dated: put on the agenda and tried, voted, published and
sent as the law asks, carried out. Books, staff, services, civil registers and letters are the other modules; the council's own
journal ties them, and keeps the last fingerprint of each.
"""

import copy
import functools
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path

from modules.agents.courrier import Courrier
from modules.agents.journal import Journal
from modules.agents.patrimoine import Patrimoine
from modules.agents.personnel import Personnel
from modules.commune.etat_civil import EtatCivil
from modules.commune.regles import GESTES, PAIE, ReglesCommune
from modules.commune.services import Services, en_mots, lire_tarif
from modules.comptabilite.etats import echeances
from modules.comptabilite.livre import Comptes, de, lire_comptes
from modules.comptabilite.regles import DEPENSE, RECETTE
from modules.deliberation.actes import Acte, Registre, lire_registre
from modules.deliberation.assemblees import Convocation, Point, Seance, verifier_proces_verbal
from modules.deliberation.textes import Texte
from modules.deliberation.votes import ADOPTE, Departage
from modules.droits.mandats import Mandat
from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Delai, Irregularite

CONSEILLER = "conseiller"
DISCUSSION, COMPTE_RENDU, DELIBERATION, BUDGET, MODIFICATION = (
    "discussion",
    "compte_rendu",
    "deliberation",
    "budget",
    "modification",
)
COMPTES, EMPLOIS, TARIFS, SUBVENTION, DELEGATIONS = "comptes", "emplois", "tarifs", "subvention", "delegations"
ELECTION_MAIRE, ELECTION_ADJOINTS = "election_maire", "election_adjoints"
# What each kind of item needs, beside `code`, `genre` and `objet`, then what it may have. `retraits` lists the councillors
# with an interest in it, who must stay out of the vote.
POINTS = {
    DISCUSSION: ((), ()),
    COMPTE_RENDU: ((), ()),  # the executive tells what it decided by delegation
    DELIBERATION: (("texte",), ("retraits",)),
    BUDGET: (("annee", "lignes"), ("delegation",)),
    MODIFICATION: (("annee", "lignes"), ()),
    COMPTES: (("annee",), ("parts",)),
    EMPLOIS: (("emplois",), ()),
    TARIFS: (("service", "tranches", "depuis"), ()),
    SUBVENTION: (("tiers", "montant"), ("retraits",)),
    DELEGATIONS: (("accordees",), ()),
    ELECTION_MAIRE: ((), ()),
    ELECTION_ADJOINTS: (("nombre",), ()),
}
SANS_VOTE = {DISCUSSION, COMPTE_RENDU}
ELECTIONS = {ELECTION_MAIRE, ELECTION_ADJOINTS}
PARTIES = ("comptes", "actes", "personnel", "patrimoine", "courrier", "etat_civil", "services")


@dataclass(frozen=True)
class Elu:
    nom: str
    naissance: date


@dataclass
class Reunion:
    code: str
    seance: date
    envoyee: date
    points: list[dict]
    textes: dict[str, str] = field(default_factory=dict)  # fingerprint of what each item put to the vote at the notice
    apres: date | None = None
    urgence: str | None = None
    pv: dict | None = None


@dataclass
class Effet:
    """What an adopted item will change once its act is binding."""

    numero: str
    point: dict
    seance: date
    fait: date | None = None


@dataclass
class Decision:
    """Taken alone by the executive, and told to the council."""

    numero: str
    delegation: str
    jour: date
    objet: str
    rendue: bool = False


@dataclass
class _Etat:
    elus: dict[str, Elu] = field(default_factory=dict)
    mandats: list[Mandat] = field(default_factory=list)
    reunions: dict[str, Reunion] = field(default_factory=dict)
    effets: dict[str, Effet] = field(default_factory=dict)
    delegations: dict[str, int | None] = field(default_factory=dict)  # power to its ceiling
    decisions: list[Decision] = field(default_factory=list)
    installe_le: date | None = None
    reprises: dict[str, str] = field(default_factory=dict)  # notebooks kept on paper and typed in since, with their fingerprint


def d_un_bloc(methode):
    """Try on a copy, then keep the copy: an error half way leaves everything as it was."""

    @functools.wraps(methode)
    def jouer(self, *a, **k):
        essai = copy.deepcopy(self)
        resultat = methode(essai, *a, **k)
        self.__dict__.update(essai.__dict__)
        self._brancher()
        return resultat

    return jouer


class Commune(Journal):
    GESTES = GESTES

    def __init__(
        self, regles: ReglesCommune, institution: str, employeur: Mapping[str, float] | None = None,
        calendrier: Calendrier = CALENDRIER_ORDINAIRE,
    ):  # fmt: skip
        super().__init__()
        self.regles, self.institution, self.calendrier = regles, institution, calendrier
        self.etat = _Etat()
        self.actes = Registre(regles.regles_actes, institution)
        self.comptes = Comptes(regles.regles_comptables, institution, None, calendrier)
        self.personnel = Personnel(regles.regles_paie, employeur, None, calendrier)
        self.patrimoine = Patrimoine(regles.regles_patrimoine, None, calendrier)
        self.courrier = Courrier(regles.reponse, regles.conservation_courrier, None, calendrier)
        self.etat_civil = EtatCivil(regles.regles_etat_civil, None, calendrier)
        self.services = Services(regles.regles_services, regles.regles_comptables)
        self._brancher()

    def __deepcopy__(self, memo):
        # The rules never change, nor do entries once written: sharing them keeps a copy cheap.
        journaux = (self, self.personnel, self.patrimoine, self.courrier, self.etat_civil, self.services)
        partages = [self.regles, self.calendrier, self.comptes.regles, self.actes.regles, self.personnel.regles]
        partages += [self.patrimoine.regles, self.etat_civil.regles, self.services.regles]
        partages += [*self.comptes.entrees, *self.actes.entrees]
        for j in journaux:
            partages += [*j.journal, *j.contenus.values()]
        for x in partages:
            memo[id(x)] = x
        copie = object.__new__(type(self))
        memo[id(self)] = copie
        for k, v in self.__dict__.items():
            copie.__dict__[k] = copy.deepcopy(v, memo)
        return copie

    # --- Who may do what

    def _brancher(self) -> None:
        """Every module asks here before it writes."""
        for m in (self.comptes, self.patrimoine, self.courrier, self.etat_civil, self.services):
            m.autorise = self.peut
        self.personnel.autorise = self._peut_personnel

    def _exiger(self, personne: str, geste: str, jour: date) -> None:
        """Only inside `d_un_bloc`. The right to the act covers what it writes in the other modules."""
        if not self.peut(personne, geste, jour):
            raise Irregularite(f"Votre fonction ne permet pas {de(GESTES[geste])}")
        for m in (self.comptes, self.personnel, self.patrimoine, self.courrier, self.etat_civil, self.services):
            m.autorise = None  # until the end of the block

    def peut(self, personne: str, geste: str, jour: date) -> bool:
        if geste not in GESTES:
            raise ValueError(f"unknown act: {geste}")
        roles = (m.role for m in self.etat.mandats if m.personne == personne and m.actif(jour))
        return any(geste in self.regles.fonctions[r].gestes for r in roles if r in self.regles.fonctions)

    def _peut_personnel(self, personne: str, geste: str, jour: date) -> bool:
        if geste == "demander":
            return any(c.personne == personne for c in self.personnel.presents(jour))
        return self.peut(personne, PAIE if geste == "payer" else geste, jour)

    def en_place(self, role: str, jour: date) -> list[str]:
        return [m.personne for m in self.etat.mandats if m.role == role and m.actif(jour)]

    def conseil(self, jour: date) -> list[str]:
        """In the order given when it was installed."""
        return self.en_place(CONSEILLER, jour)

    def maire(self, jour: date) -> str | None:
        return next(iter(self.en_place(self.regles.maire, jour)), None)

    def nom(self, personne: str) -> str:
        return self.etat.elus[personne].nom if personne in self.etat.elus else personne

    # --- The journal

    def _parties(self) -> dict:
        return {p: getattr(self, p) for p in PARTIES}

    def _ecrire(self, genre: str, code: str, jour: date, auteur: str, **contenu) -> None:
        contenu = json.loads(json.dumps(contenu, ensure_ascii=False, default=str))
        self._noter("conseil", genre, code, jour, auteur, **contenu, tetes={k: v.tete for k, v in self._parties().items()})

    def verifier(self, tete: str | None = None) -> list[str]:
        """What shows that a file was altered, or that one is older than the others."""
        dernier = self.contenus.get(len(self.journal), {}).get("tetes", {})
        fautes = [f"conseil : {f}" for f in super().verifier(tete)]
        return fautes + [f"{k} : {f}" for k, v in self._parties().items() for f in v.verifier(dernier.get(k))]

    def ecrire(self, dossier: Path) -> None:
        """One file for each part. The council's journal comes last, so that it never knows more than the others."""
        dossier.mkdir(parents=True, exist_ok=True)
        for nom, partie in self._parties().items():
            (partie.ecrire_fichier if nom == "comptes" else partie.ecrire)(dossier / f"{nom}.nouveau")
        super().ecrire(dossier / "conseil.nouveau")
        for nom in (*PARTIES, "conseil"):
            (dossier / f"{nom}.nouveau").replace(dossier / _fichier(nom))

    # --- The council

    @d_un_bloc
    def installer(
        self, jour: date, elus: Mapping[str, tuple[str, date]], auteur: str, agents: Mapping[str, Sequence[str]] | None = None
    ) -> None:
        """Start a term with the elected councillors, as code to name and date of birth, in the order the body keeps.

        The first time, `agents` says who helps the council until it has a mayor. The outgoing executive stays until replaced.
        """
        r, agents = self.regles, dict(agents or {})
        if self.journal:
            self._exiger(auteur, "conseil", jour)
            if agents:
                raise Irregularite("Les agents reçoivent leurs fonctions avec `habiliter`")
        if not elus or len(elus) > r.sieges:
            raise Irregularite(f"Le conseil compte {r.sieges} sièges au plus")
        for f in agents:
            self._fonction_d_agent(f)
        self._ecrire("installation", "conseil", jour, auteur, elus={k: [n, j] for k, (n, j) in elus.items()}, agents=agents)
        if not self._qui_peut("conseil", jour):
            raise Irregularite("Une personne au moins doit pouvoir convoquer le conseil : la donner dans `agents`")

    def _qui_peut(self, geste: str, jour: date) -> bool:
        return any(self.peut(m.personne, geste, jour) for m in self.etat.mandats)

    def _fonction_d_agent(self, code: str) -> None:
        f = self.regles.fonctions.get(code)
        if f is None or f.elue:
            raise Irregularite(f"Fonction inconnue, ou qui revient à un élu : {code}")

    def _a_installation(self, code: str, c: dict, jour: date) -> None:
        self._clore(CONSEILLER, jour)
        for personne, (nom, naissance) in c["elus"].items():
            self.etat.elus[personne] = Elu(nom, date.fromisoformat(naissance))
            self._mandater(personne, CONSEILLER, jour)
        for fonction, personnes in c["agents"].items():
            for p in personnes:
                self._mandater(p, fonction, jour)
        self.etat.installe_le = jour

    def _mandater(self, personne: str, role: str, jour: date) -> None:
        self.etat.mandats.append(Mandat(f"mandat-{len(self.etat.mandats) + 1}", personne, role, jour))

    def _clore(self, role: str | None, jour: date, personne: str | None = None) -> None:
        self.etat.mandats = [
            replace(m, fin=max(jour, m.debut))
            if m.fin is None and role in (None, m.role) and personne in (None, m.personne)
            else m
            for m in self.etat.mandats
        ]

    @d_un_bloc
    def cesser(self, jour: date, personne: str, motif: str, auteur: str, suivant: tuple[str, str, date] | None = None) -> None:
        """A councillor leaves, with every office held. `suivant` is who takes the seat: code, name, date of birth."""
        self._exiger(auteur, "conseil", jour)
        if personne not in self.conseil(jour):
            raise Irregularite("Cette personne ne siège pas")
        if suivant and suivant[0] in self.conseil(jour):
            raise Irregularite("La personne qui suit siège déjà")
        if not motif.strip():
            raise Irregularite("Une fin de mandat dit pourquoi")
        self._ecrire("cessation", personne, jour, auteur, motif=motif, suivant=suivant)

    def _a_cessation(self, code: str, c: dict, jour: date) -> None:
        self._clore(None, jour, code)
        if c["suivant"]:
            personne, nom, naissance = c["suivant"]
            self.etat.elus[personne] = Elu(nom, date.fromisoformat(naissance))
            self._mandater(personne, CONSEILLER, jour)

    @d_un_bloc
    def habiliter(self, jour: date, personne: str, fonction: str, auteur: str, retirer: bool = False) -> None:
        """Give an agent a function, or take it back."""
        self._exiger(auteur, "habiliter", jour)
        self._fonction_d_agent(fonction)
        if (personne in self.en_place(fonction, jour)) != retirer:
            raise Irregularite("Cette personne n'a pas cette fonction" if retirer else "Cette personne a déjà cette fonction")
        self._ecrire("habilitation", personne, jour, auteur, fonction=fonction, retirer=retirer)

    def _a_habilitation(self, code: str, c: dict, jour: date) -> None:
        if c["retirer"]:
            self._clore(c["fonction"], jour, code)
        else:
            self._mandater(code, c["fonction"], jour)

    # --- Items of the agenda

    def _verifier_point(self, p: dict) -> None:
        if p.get("genre") not in POINTS:
            raise Irregularite(f"Genre de point inconnu : {p.get('genre')}. Prévus : {', '.join(POINTS)}")
        requis, permis = POINTS[p["genre"]]
        if manquants := {"code", "genre", "objet", *requis} - set(p):
            raise Irregularite(f"Point « {p.get('code')} » : il manque {', '.join(sorted(manquants))}")
        if inconnus := set(p) - {"code", "genre", "objet", *requis, *permis}:
            raise Irregularite(f"Point « {p['code']} » : champs inconnus, {', '.join(sorted(inconnus))}")
        if p["genre"] == ELECTION_ADJOINTS and not (type(p["nombre"]) is int and 1 <= p["nombre"] <= self.regles.adjoints_max):
            raise Irregularite(f"Le conseil peut élire de 1 à {self.regles.adjoints_max} adjoints")

    def texte(self, p: dict) -> Texte | None:
        """What the item puts to the vote, in words. It is computed from the books, so a change after the notice shows."""
        if p["genre"] in SANS_VOTE | ELECTIONS:
            return None
        articles = getattr(self, f"_dire_{p['genre']}")(p)
        return Texte(p["objet"], {str(n): tuple(a) for n, a in enumerate(articles, 1)})

    def _somme(self, valeur) -> str:
        return self.comptes.regles.ecrire_montant(self.comptes.regles.lire_montant(valeur))

    def _dire_deliberation(self, p: dict) -> list[list[str]]:
        return [[a] if isinstance(a, str) else list(a) for a in p["texte"]]

    def _dire_budget(self, p: dict) -> list[list[str]]:
        regles, totaux = self.comptes.regles, {}
        for (sens, chapitre, _), m in self.comptes._lire_budget(p["lignes"], signe=p["genre"] == MODIFICATION).items():
            totaux[sens, chapitre] = totaux.get((sens, chapitre), 0) + m
        lignes = []
        for section, s in regles.sections.items():
            for sens in (DEPENSE, RECETTE):
                siens = {ch: m for (x, ch), m in sorted(totaux.items()) if x == sens and regles.chapitres[ch].section == section}
                if siens:
                    lignes.append(f"{s.nom}, {sens}s : {regles.ecrire_montant(sum(siens.values()))}")
                    lignes += [
                        f"Chapitre {ch}, {regles.chapitres[ch].nom} : {regles.ecrire_montant(m)}" for ch, m in siens.items()
                    ]
        quoi = "modifié" if p["genre"] == MODIFICATION else "voté"
        articles = [[f"Le budget {p['annee']} est {quoi} par chapitre, ainsi :", *lignes]]
        if p.get("delegation"):
            articles.append(
                [f"Le maire peut virer des crédits entre chapitres, à hauteur de {p['delegation']} de chaque section."]
            )
        return articles

    _dire_modification = _dire_budget

    def _dire_comptes(self, p: dict) -> list[list[str]]:
        c, annee = self.comptes, p["annee"]
        regles, resultats = c.regles, c.resultats_budget(annee)
        etat = [f"{regles.sections[s].nom} : {regles.ecrire_montant(m)}" for s, m in resultats.items()]
        parts = [f"Compte {k}, {regles.nom_compte(k)} : {self._somme(v)}" for k, v in p["parts"].items()]
        return [
            [f"Les comptes {annee} sont approuvés. Résultats, avec ce qui venait des années précédentes :", *etat],
            [f"Le résultat de l'année, {regles.ecrire_montant(c.resultat(annee))}, est affecté ainsi :", *(parts or ["Rien à affecter"])],
        ]  # fmt: skip

    def _dire_emplois(self, p: dict) -> list[list[str]]:
        return [[f"Est créé un emploi : {e['nom']}, service {e['service']}, au {_jour(e['depuis'])}."] for e in p["emplois"]]

    def _dire_tarifs(self, p: dict) -> list[list[str]]:
        if (s := self.regles.regles_services.services.get(p["service"])) is None:
            raise Irregularite(f"Service inconnu : {p['service']}")
        prix = en_mots(self.comptes.regles, s, lire_tarif(p["tranches"]))
        return [[f"{s.nom}, tarifs au {_jour(p['depuis'])} :", *(f"{k} : {v}" for k, v in prix.items())]]

    def _dire_subvention(self, p: dict) -> list[list[str]]:
        return [[f"Une subvention de {self._somme(p['montant'])} est accordée à {p['tiers']}, compte {self.regles.subventions}."]]

    def _dire_delegations(self, p: dict) -> list[list[str]]:
        lignes = []
        for code, plafond in p["accordees"].items():
            d = self.regles.delegation(code)
            if d.plafonne != (plafond is not None):
                raise Irregularite(f"« {d.nom} » : {'indiquer un plafond' if d.plafonne else 'sans plafond'}")
            lignes.append(d.nom + (f", jusqu'à {self._somme(plafond)}" if d.plafonne else ""))
        dit = (
            "Le maire peut décider seul, pour la durée de son mandat :"
            if lignes
            else "Le maire n'a plus de délégation du conseil."
        )
        return [[dit, *lignes]]

    # --- Sittings

    @d_un_bloc
    def convoquer(
        self, jour: date, seance: date, points: Sequence[dict], auteur: str, apres_defaut_de_quorum: date | None = None,
        urgence: str | None = None,
    ) -> str:  # fmt: skip
        """Call the council and return the code of the sitting. Every decision is tried first, so that none is voted in vain."""
        self._exiger(auteur, "conseil", jour)
        points = json.loads(json.dumps([dict(p) for p in points], ensure_ascii=False, default=str))
        for p in points:
            self._verifier_point(p)
        code = f"CM-{seance.isoformat()}"
        if code in self.etat.reunions:
            raise Irregularite("Le conseil est déjà convoqué ce jour-là")
        essai = copy.deepcopy(self)
        essai._rattraper(seance)
        for p in points:
            if p["genre"] == COMPTES and "parts" not in p:
                p["parts"] = essai._parts(p["annee"])
            if essai.texte(p) is not None:
                essai._porter_effet(p, seance, seance, auteur, "essai")
        r = Reunion(code, seance, jour, points, {}, apres_defaut_de_quorum, urgence)
        membres = self.conseil(seance)
        if not membres:
            raise Irregularite("Aucun conseil installé")
        Seance(self.regles.regles_assemblee, self._convocation(r), membres, membres[0])  # refuses a notice that comes too late
        textes = {p["code"]: t.empreinte for p in points if (t := self._texte_ou_rien(p))}
        self._ecrire(
            "convocation", code, jour, auteur,
            seance=seance, points=points, textes=textes, apres=apres_defaut_de_quorum, urgence=urgence,
        )  # fmt: skip
        return code

    def _rattraper(self, jour: date) -> None:
        """In a trial: carry out what is voted and waits for its formalities."""
        for x in list(self.etat.effets.values()):
            if x.fait is None:
                essai = copy.deepcopy(self)
                try:
                    essai._porter_effet(x.point, x.seance, jour, "essai", x.numero)
                except Irregularite:
                    continue
                self.__dict__.update(essai.__dict__)

    def _texte_ou_rien(self, p: dict) -> Texte | None:
        """None too when it rests on something the same sitting must decide first."""
        try:
            return self.texte(p)
        except Irregularite:
            return None

    def _parts(self, annee: int) -> dict[str, str]:
        """How the result is shared out unless the council says otherwise: first what must be covered, the rest carried over."""
        c, comptes = self.comptes, self.regles.affectation
        if not (resultat := c.resultat(annee)):
            return {}
        reserve = c.proposer_affectation(annee)["reserve"] if resultat > 0 else 0
        parts = {comptes["reserve"]: reserve, comptes["excedent" if resultat > 0 else "deficit"]: resultat - reserve}
        return {k: self._exact(m) for k, m in parts.items() if m}

    def _exact(self, unites: int) -> str:
        """An amount as `Comptes` reads it."""
        d, m = self.comptes.regles.decimales, abs(unites)
        return ("-" if unites < 0 else "") + (f"{m // 10**d}.{m % 10**d:0{d}}" if d else str(m))

    def _convocation(self, r: Reunion) -> Convocation:
        votes, lus = self.regles.regles_votes, []
        for p in r.points:
            t = self._texte_ou_rien(p)
            regle = None if p["genre"] in SANS_VOTE else votes["election" if p["genre"] in ELECTIONS else "ordinaire"]
            lus.append(Point(p["code"], p["objet"], regle, secret=p["genre"] in ELECTIONS, texte=t and t.empreinte))
        return Convocation(self.institution, self.regles.organe, r.seance, r.envoyee, lus, r.urgence, r.apres)

    def _a_convocation(self, code: str, c: dict, jour: date) -> None:
        apres = c["apres"] and date.fromisoformat(c["apres"])
        self.etat.reunions[code] = Reunion(
            code, date.fromisoformat(c["seance"]), jour, c["points"], c["textes"], apres, c["urgence"]
        )

    def _reunion(self, code: str) -> Reunion:
        if (r := self.etat.reunions.get(code)) is None:
            raise Irregularite(f"Séance introuvable : {code}")
        if r.pv:
            raise Irregularite("Le procès-verbal de cette séance est déjà enregistré")
        return r

    def ouvrir_seance(self, code: str, president: str | None = None, secretaire: str | None = None) -> Seance:
        """The sitting, ready for arrivals, proxies and votes. The oldest presides until there is a mayor."""
        r = self._reunion(code)
        for p in r.points:
            if (avant := r.textes.get(p["code"])) and avant != self.texte(p).empreinte:
                raise Irregularite(f"« {p['objet']} » a changé depuis la convocation : convoquer de nouveau")
        membres = self.conseil(r.seance)
        if president is None:
            sans_maire = any(p["genre"] == ELECTION_MAIRE for p in r.points) or self.maire(r.seance) not in membres
            president = self.par_age(membres)[0] if sans_maire else self.maire(r.seance)
        return Seance(self.regles.regles_assemblee, self._convocation(r), membres, president, secretaire)

    def par_age(self, personnes: Sequence[str]) -> list[str]:
        return sorted(personnes, key=lambda p: self.etat.elus[p].naissance)

    def departage(self, listes: Mapping[str, Sequence[str]] | None = None, jour: date | None = None) -> Departage:
        """To settle a tie in an election: the oldest first, or the list whose members are the oldest on average."""
        if listes is None:
            return Departage(ordre=tuple(self.par_age(self.conseil(jour))))
        ages = {k: sum(self.etat.elus[p].naissance.toordinal() for p in v) / len(v) for k, v in listes.items()}
        return Departage(ordre=tuple(sorted(listes, key=ages.get)))

    @d_un_bloc
    def conclure(
        self, jour: date, code: str, pv: dict, auteur: str, listes: Mapping[str, Mapping[str, Sequence[str]]] | None = None
    ) -> dict[str, str]:
        """Record the minutes. Elections count at once; each adopted item becomes a numbered act, still to publish and send.

        `listes` gives, for an election by list, the names behind each one. Returns the number of the act of each item.
        """
        self._exiger(auteur, "conseil", jour)
        r = self._reunion(code)
        if not verifier_proces_verbal(pv):
            raise Irregularite("Le procès-verbal a été modifié depuis la fin de la séance")
        if (pv["institution"], pv["organe"], pv["seance"]) != (self.institution, self.regles.organe, r.seance.isoformat()):
            raise Irregularite("Le procès-verbal est celui d'une autre assemblée ou d'un autre jour")
        votes = {p["code"]: p for p in pv["points"]}
        if any(p["code"] not in votes or votes[p["code"]]["objet"] != p["objet"] for p in r.points):
            raise Irregularite("Le procès-verbal ne porte pas sur l'ordre du jour de la convocation")
        elections = {}
        for p in r.points:
            issue = votes[p["code"]]["issue"]
            if p["genre"] in ELECTIONS and issue is not None:
                elections[p["genre"]] = self._elus_de(p, issue, r.seance, (listes or {}).get(p["code"], {}))
        maire = elections.get(ELECTION_MAIRE, [self.maire(r.seance)])[0]
        numeros = {}
        for p in r.points:
            if p["genre"] in SANS_VOTE | ELECTIONS or votes[p["code"]]["issue"] != ADOPTE:
                continue
            self._verifier_retraits(p, votes[p["code"]]["votes"][-1], maire)
            if maire is None:
                raise Irregularite("Une délibération est signée par le maire : il faut d'abord l'élire")
            acte = Acte(
                self.institution, self.regles.organe, self.regles.types["deliberation"], p["objet"], r.seance, self.nom(maire),
                self.regles.fonctions[self.regles.maire].nom, self._texte_vote(p, votes[p["code"]]["texte"]),
            )  # fmt: skip
            numeros[p["code"]] = self.actes.enregistrer(acte, jour, pv, p["code"])
        rendu = any(p["genre"] == COMPTE_RENDU for p in r.points)
        self._ecrire("seance", code, jour, auteur, pv=pv, elections=elections, numeros=numeros, rendu=rendu)
        return numeros

    def _texte_vote(self, p: dict, empreinte: str | None) -> Texte:
        """The text of the item, provided it is still the one that was voted on."""
        if (t := self.texte(p)) is None or t.empreinte != empreinte:
            raise Irregularite(f"« {p['objet']} » a changé depuis le vote : le soumettre de nouveau")
        return t

    def _verifier_retraits(self, p: dict, vote: dict, maire: str | None) -> None:
        a_l_ecart = set(p.get("retraits", ()))
        if p["genre"] == COMPTES and self.regles.retrait_comptes and maire in vote["presents"]:
            a_l_ecart.add(maire)
        if restes := a_l_ecart & (set(vote["presents"]) | set(vote["pouvoirs"])) - set(vote["deports"]):
            noms = ", ".join(sorted(self.nom(x) for x in restes))
            raise Irregularite(f"« {p['objet']} » : doivent se retirer du vote, {noms}")

    def _elus_de(self, p: dict, issue: str, seance: date, listes: Mapping[str, Sequence[str]]) -> list[str]:
        elus = [issue] if p["genre"] == ELECTION_MAIRE else list(listes.get(issue, ()))
        if p["genre"] == ELECTION_ADJOINTS and len(set(elus)) != p["nombre"]:
            raise Irregularite(f"Donner dans `listes` les {p['nombre']} noms de la liste « {issue} »")
        if hors := set(elus) - set(self.conseil(seance)):
            raise Irregularite(f"Ne siègent pas au conseil : {', '.join(sorted(hors))}")
        return elus

    def _a_seance(self, code: str, c: dict, jour: date) -> None:
        e, r = self.etat, self.etat.reunions[code]
        r.pv = c["pv"]
        if maire := c["elections"].get(ELECTION_MAIRE):
            for role in (self.regles.maire, self.regles.adjoint):
                self._clore(role, r.seance)
            self._mandater(maire[0], self.regles.maire, r.seance)
            e.delegations = {}
        if adjoints := c["elections"].get(ELECTION_ADJOINTS):
            self._clore(self.regles.adjoint, r.seance)
            for p in adjoints:
                self._mandater(p, self.regles.adjoint, r.seance)
        points = {p["code"]: p for p in r.points}
        for point, numero in c["numeros"].items():
            if points[point]["genre"] != DELIBERATION:  # its words are all it does
                e.effets[numero] = Effet(numero, points[point], r.seance)
        if c["rendu"]:
            for d in e.decisions:
                d.rendue = d.rendue or d.jour <= r.seance

    # --- From the vote to the effect

    @d_un_bloc
    def accomplir(self, jour: date, numero: str, formalite: str, auteur: str) -> date | None:
        """Note that an act was published or sent. Returns the day it became binding, once it is."""
        self._exiger(auteur, "publier", jour)
        self.actes.accomplir(numero, formalite, jour)
        self._ecrire("formalite", numero, jour, auteur, formalite=formalite)
        return self.actes.executoire_le(numero)

    def _a_formalite(self, code: str, c: dict, jour: date) -> None:
        pass  # the register of acts holds it

    @d_un_bloc
    def annuler(self, jour: date, numero: str, motif: str, auteur: str) -> None:
        """Note that an act was cancelled. If it was already carried out, people must undo what it did."""
        self._exiger(auteur, "publier", jour)
        self.actes.annuler(numero, jour, motif)
        self._ecrire("annulation", numero, jour, auteur)

    def _a_annulation(self, code: str, c: dict, jour: date) -> None:
        if (x := self.etat.effets.get(code)) and x.fait is None:
            del self.etat.effets[code]

    @d_un_bloc
    def executer(self, jour: date, numero: str, auteur: str) -> str:
        """Carry out a decision of the council, once it is binding. Returns what was done, in words."""
        self._exiger(auteur, "conseil", jour)
        if (x := self.etat.effets.get(numero)) is None or x.fait:
            raise Irregularite(f"{numero} : rien à exécuter, ou c'est déjà fait")
        depuis = self.actes.en_vigueur_le(numero)
        if depuis is None or depuis > jour:
            raise Irregularite(f"{numero} n'est pas encore exécutoire : il faut {', '.join(self.regles.regles_actes.formalites)}")
        if self.texte(x.point).empreinte != self.actes.actes()[numero]["empreinte_texte"]:
            raise Irregularite(f"{numero} : ce que le conseil a voté a changé depuis, le lui soumettre de nouveau")
        fait = self._porter_effet(x.point, x.seance, jour, auteur, numero)
        self._ecrire("execution", numero, jour, auteur, accordees=self._plafonds(x.point))
        return fait

    def _plafonds(self, p: dict) -> dict | None:
        if p["genre"] != DELEGATIONS:
            return None
        return {k: v and self.comptes.regles.lire_montant(v) for k, v in p["accordees"].items()}

    def _a_execution(self, code: str, c: dict, jour: date) -> None:
        self.etat.effets[code].fait = jour
        if c["accordees"] is not None:
            self.etat.delegations = c["accordees"]

    def _porter_effet(self, p: dict, seance: date, jour: date, auteur: str, numero: str) -> str:
        """What the item changes in the other modules. The council has the authority here, whoever writes it down."""
        comptes, genre = self.comptes, p["genre"]
        self.texte(p)  # refuses what cannot even be written down
        if genre == BUDGET:
            while p["annee"] not in comptes.exercices:
                if not comptes.exercices or p["annee"] < max(comptes.exercices):
                    raise Irregularite(f"Exercice {p['annee']} introuvable")
                self._ouvrir_suivant(jour, auteur)
            comptes.voter(p["annee"], seance, p["lignes"], numero, auteur, p.get("delegation"), inscrit_le=jour)
            return f"Budget {p['annee']} inscrit"
        if genre == MODIFICATION:
            comptes.modifier(p["annee"], seance, p["lignes"], numero, auteur, inscrit_le=jour)
            return f"Budget {p['annee']} modifié"
        if genre == COMPTES:
            if comptes.exercice(p["annee"]) and comptes.suivant(p["annee"]) is None:
                self._ouvrir_suivant(jour, auteur)
            comptes.cloturer(p["annee"], jour, numero, auteur)
            if p["parts"]:
                comptes.affecter(p["annee"], jour, p["parts"], numero, auteur)
            return f"Exercice {p['annee']} clos, résultat affecté"
        if genre == EMPLOIS:
            for e in p["emplois"]:
                self.personnel.creer_poste(jour, e["nom"], e["service"], numero, auteur, date.fromisoformat(e["depuis"]))
            return f"{len(p['emplois'])} emploi(s) créé(s)"
        if genre == TARIFS:
            self.services.fixer(jour, p["service"], p["tranches"], date.fromisoformat(p["depuis"]), numero, auteur)
            return "Tarifs fixés"
        if genre == SUBVENTION:
            compte = self.regles.subventions
            return f"Subvention engagée : {comptes.engager(jour, DEPENSE, compte, p['montant'], p['tiers'], p['objet'], auteur)}"
        return "Délégations données" if genre == DELEGATIONS else "Rien d'autre à faire"

    def _ouvrir_suivant(self, jour: date, auteur: str) -> None:
        debut = self.comptes.exercices[max(self.comptes.exercices)].fin + timedelta(days=1)
        self.comptes.ouvrir(debut, Delai(mois=12).fin(debut) - timedelta(days=1), auteur, inscrit_le=jour)

    # --- What the executive decides alone

    @d_un_bloc
    def decider(
        self, jour: date, objet: str, articles: Sequence[str], auteur: str, delegation: str | None = None, montant=None
    ) -> str:
        """An order made by the mayor's own power, or, with `delegation`, a decision the council let the mayor take."""
        self._exiger(auteur, "decider", jour)
        type_acte = "arrete"
        if delegation is not None:
            d, type_acte = self.regles.delegation(delegation), "decision"
            if delegation not in self.etat.delegations:
                raise Irregularite(f"Le conseil n'a pas délégué ce pouvoir : {d.nom}")
            plafond = self.etat.delegations[delegation]
            if plafond is not None:
                if montant is None:
                    raise Irregularite("Indiquer le montant : cette délégation a un plafond")
                if self.comptes.regles.lire_montant(montant) > plafond:
                    raise Irregularite(f"Au-delà de {self.comptes.regles.ecrire_montant(plafond)}, le conseil décide")
        role = next(
            m.role for m in self.etat.mandats if m.personne == auteur and m.actif(jour) and self._donne(m.role, "decider")
        )
        qualite = self.regles.fonctions[role].nom
        texte = Texte(objet, {str(n): (a,) for n, a in enumerate(articles, 1)})
        numero = self.actes.enregistrer(
            Acte(self.institution, qualite, self.regles.types[type_acte], objet, jour, self.nom(auteur), qualite, texte), jour
        )
        self._ecrire("decision", numero, jour, auteur, delegation=delegation, objet=objet)
        return numero

    def _donne(self, role: str, geste: str) -> bool:
        return role in self.regles.fonctions and geste in self.regles.fonctions[role].gestes

    def _a_decision(self, code: str, c: dict, jour: date) -> None:
        if c["delegation"]:
            self.etat.decisions.append(Decision(code, c["delegation"], jour, c["objet"]))

    # --- What touches several modules at once

    @d_un_bloc
    def payer_agents(
        self, jour: date, mois: date, auteur: str, variables: Mapping | None = None, taux: Mapping | None = None
    ) -> list[str]:
        """Establish the pay of a month and send it to the books. Returns the bills to settle."""
        self._exiger(auteur, PAIE, jour)
        self.personnel.payer(jour, mois, auteur, variables, taux)
        numeros = self.personnel.comptabiliser(self.comptes, mois, jour, auteur)
        self._ecrire("paie", f"paie-{mois:%Y-%m}", jour, auteur, factures=numeros)
        return numeros

    def _a_paie(self, code: str, c: dict, jour: date) -> None:
        pass  # staff and books hold it

    @d_un_bloc
    def facturer(self, jour: date, jusqu_au: date, auteur: str) -> dict[str, list[str]]:
        """Bill families for what they used. Returns the numbers of the bills of each one."""
        self._exiger(auteur, "facturer", jour)
        numeros = self.services.facturer(self.comptes, jour, jusqu_au, auteur)
        self._ecrire("facturation", f"facturation-{jusqu_au}", jour, auteur, nombre=len(numeros))
        return numeros

    def _a_facturation(self, code: str, c: dict, jour: date) -> None:
        pass  # services and books hold it

    @d_un_bloc
    def reprendre_cahier(self, jour: date, cahier: str, empreinte: str, nombre: int, auteur: str) -> None:
        """Note that what was written on paper while the machines were down is now typed in: see `modules/continuite`."""
        self._exiger(auteur, "conseil", jour)
        if cahier in self.etat.reprises:
            raise Irregularite(f"Le cahier {cahier} est déjà repris")
        self._ecrire("reprise", cahier, jour, auteur, empreinte=empreinte, nombre=nombre)

    def _a_reprise(self, code: str, c: dict, jour: date) -> None:
        self.etat.reprises[code] = c["empreinte"]

    # --- What waits

    def a_faire(self, jour: date) -> list[tuple[date | None, str]]:
        """What the town hall has to do, with its last day when there is one, the most urgent first. Nothing is sent."""
        e, taches = self.etat, []
        maire = self.maire(jour)
        if e.installe_le and (maire is None or maire not in self.conseil(jour)):
            taches.append((None, "Élire le maire"))
        elif maire and not self.en_place(self.regles.adjoint, jour):
            taches.append((None, "Élire les adjoints"))
        for r in e.reunions.values():
            if r.pv is None and r.seance < jour:
                taches.append((None, f"Enregistrer le procès-verbal de la séance du {_jour(r.seance)}"))
        if e.installe_le and self.regles.reunion:
            dernieres = [r.seance for r in e.reunions.values() if r.pv or r.seance >= jour]
            taches.append((self.regles.reunion.fin(max([e.installe_le, *dernieres])), "Réunir le conseil"))
        annules = self.actes._annulations()
        for numero in self.actes.actes():
            if numero not in annules and (reste := set(self.actes.regles.formalites) - set(self.actes.formalites(numero))):
                taches.append((None, f"{numero} : {', '.join(sorted(reste))} à faire"))
        for x in e.effets.values():
            depuis = self.actes.en_vigueur_le(x.numero)
            if x.fait is None and depuis and depuis <= jour:
                taches.append((None, f"Exécuter {x.numero}, {x.point['objet']}"))
        if n := sum(not d.rendue for d in e.decisions):
            taches.append((None, f"Rendre compte au conseil de {n} décision(s) prise(s) par délégation"))
        for f in self.comptes.factures.values():
            if f.reste and f.echeance and f.echeance < jour:
                quoi = "Payer" if f.sens == DEPENSE else "Relancer"
                taches.append((f.echeance, f"{quoi} {f.numero}, {f.libelle}"))
        if n := len(self.services.a_effacer(jour)):
            taches.append((None, f"Effacer {n} dossier(s) de famille dont le délai de conservation est passé"))
        for partie in (self.personnel, self.patrimoine, self.courrier, self.etat_civil):
            taches += partie.a_faire(jour)
        taches += [(None, x) for x in echeances(self.comptes, jour)]
        return sorted(taches, key=lambda x: x[0] or jour)


def _jour(j: date | str) -> str:
    return (date.fromisoformat(j) if isinstance(j, str) else j).strftime("%d/%m/%Y")


def _fichier(nom: str) -> str:
    return f"{nom}.{'jsonl' if nom in ('comptes', 'actes') else 'json'}"


def lire_commune(
    dossier: Path, regles: ReglesCommune, institution: str, employeur: Mapping[str, float] | None = None,
    calendrier: Calendrier = CALENDRIER_ORDINAIRE,
) -> Commune:  # fmt: skip
    """The municipality as last saved. A file altered, or older than the others, is refused."""
    c = Commune(regles, institution, employeur, calendrier)
    c.comptes = lire_comptes(dossier / _fichier("comptes"), regles.regles_comptables, institution, None, calendrier)
    c.actes = lire_registre(dossier / _fichier("actes"), regles.regles_actes, institution)
    for nom in PARTIES[2:]:
        getattr(c, nom).relire(dossier / _fichier(nom))
    c.relire(dossier / _fichier("conseil"))
    c._brancher()
    return c
