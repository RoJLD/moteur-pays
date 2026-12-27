"""What the group knows and does: proposals, amendments, arguments, sittings, votes, signed and published acts.

Every action checks the right to do it, then adds one event. The state is computed from the events alone, so it can always be
rebuilt, and any question about the past has its answer in the chain.
"""

import copy
import json
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date

from app.achats import ActionsAchats, EtatAchats
from app.assistants import ActionsAssistants, EtatAssistants
from app.association import ActionsAssociation, EtatAssociation
from app.avis import ActionsAvis, EtatAvis
from app.biens import ActionsBiens, EtatBiens
from app.chiffrage import Fiche, changements, chiffrer
from app.commune import ActionsCommune, EtatCommune
from app.comptes import ActionsComptes, EtatComptes, lire_regles_comptables
from app.courrier import ActionsCourrier
from app.demandes import ActionsDemandes, EtatDemandes
from app.documents import ActionsDocuments, EtatDocuments
from app.donnees import ActionsDonnees
from app.echanges import ActionsEchanges, EtatEchanges
from app.impots import ActionsImpots, EtatImpots
from app.institution import ActionsInstitution, EtatInstitution
from app.journaux import ActionsJournaux, EtatJournaux
from app.magasin import Magasin
from app.participation import ActionsParticipation, EtatParticipation
from app.personnel import ActionsPersonnel, EtatPersonnel
from app.registres import ActionsRegistres, EtatRegistres
from app.sante import ActionsSante
from app.statuts import ASSOCIATION, annexes, lire_copie
from app.subventions import ActionsSubventions
from app.versements import ActionsVersements
from modules.achats.regles import lire_regles_achats, lire_regles_subventions
from modules.association.statuts import lire_statuts
from modules.deliberation.actes import PUBLICATION, Acte, Registre, ReglesActes, lire_regles_actes
from modules.deliberation.assemblees import Assemblee, Convocation, Point, Seance, lire_assemblee
from modules.deliberation.fabrique import Concordance, coder, confronter
from modules.deliberation.textes import (
    Amendement,
    Argument,
    Texte,
    amendement_depuis,
    appliquer,
    lire_texte,
    ordre_de_discussion,
)
from modules.deliberation.votes import Majorite, Resultat, lire_regle
from modules.dette_publique.scenarios import RACINE
from modules.documents.conservation import lire_conservation
from modules.droits.mandats import ORGANISER, Delegation, Mandat, Mandats, ReglesDroits, Representation, lire_droits
from modules.participation.regles import lire_participation
from modules.registres.regles import lire_regles_registres
from modules.reglement import Irregularite
from modules.vie_privee.regles import ReglesViePrivee, lire_vie_privee

DEBAT, INSCRITE, ADOPTEE, REJETEE, RETIREE = "en débat", "à l'ordre du jour", "adoptée", "rejetée", "retirée"
SIGNEE, PUBLIEE = "signée", "publiée"
TEXTE_MAX, PROPOS_MAX = 60_000, 4_000
LECTEURS = {
    "droits": lire_droits,
    "assemblee": lire_assemblee,
    "vote": lire_regle,
    "actes": lire_regles_actes,
    "participation": lire_participation,
    "conservation": lire_conservation,
    "vie_privee": lire_vie_privee,
    "registres": lire_regles_registres,
    "comptabilite": lire_regles_comptables,
    "achats": lire_regles_achats,
    "subventions": lire_regles_subventions,
    "association": lire_statuts,
}
DOSSIERS = {
    "droits": "regles/droits",
    "assemblee": "regles/assemblees",
    "vote": "regles/votes",
    "actes": "regles/actes",
    "participation": "regles/participation",
    "conservation": "regles/conservation",
    "vie_privee": "regles/vie_privee",
    "registres": "regles/registres",
    "comptabilite": "modules/comptabilite/regles",
    "achats": "regles/achats",
    "subventions": "regles/subventions",
    "association": "regles/associations",
}
FACULTATIFS = {"achats", "subventions", "association"}  # what only some groups need


def choix_de_regles() -> dict[str, dict[str, str]]:
    """The rule files a group can start from: {kind: {file: name}}. A proposal is decided for or against."""
    choix = {}
    for genre, dossier in DOSSIERS.items():
        lus = {c.stem: LECTEURS[genre](c) for c in sorted((RACINE / dossier).glob("*.toml"))}
        choix[genre] = {k: r.nom for k, r in lus.items() if genre != "vote" or _convient(r)}
    return choix


def _convient(r) -> bool:
    return isinstance(r, Majorite) and all(c.poids is None for c in r.conditions)


@dataclass
class Proposition:
    code: str
    auteur: str
    jour: date
    texte: Texte
    expose: str
    chiffrage: dict | None = None
    amendements: dict[str, "Depot"] = field(default_factory=dict)
    arguments: list[dict] = field(default_factory=list)
    seance: str | None = None  # the sitting it is on the agenda of
    issue: str | None = None  # adopted or rejected
    retiree: bool = False
    final: Texte | None = None  # as adopted
    chiffrage_final: dict | None = None
    adoptes: tuple[str, ...] = ()
    decision: str | None = None  # the sitting that decided
    numero: str | None = None  # of the act
    publiee: bool = False
    origine: str | None = None  # the petition or the budget it comes from

    @property
    def statut(self) -> str:
        if self.retiree:
            return RETIREE
        if self.numero:
            return PUBLIEE if self.publiee else SIGNEE
        return self.issue or (INSCRITE if self.seance else DEBAT)

    def en_lice(self) -> list["Depot"]:
        return [d for d in self.amendements.values() if not d.retire]


@dataclass
class Depot:
    """An amendment as tabled."""

    amendement: Amendement
    jour: date
    chiffrage: dict | None = None
    retire: bool = False


@dataclass
class Vive:
    """A sitting: the rules of `Seance`, plus the ballots being cast and the amendments adopted so far."""

    code: str
    convocation: Convocation
    points: dict[str, dict]  # agenda code to {proposition, amendement}
    par: str
    s: Seance | None = None  # once opened
    pouvoirs_annonces: dict[str, str] = field(default_factory=dict)
    scrutin: dict | None = None  # {code, point, secret, bulletins}
    adoptes: dict[str, list[str]] = field(default_factory=dict)  # proposal to its adopted amendments, in order
    tombes: dict[str, str] = field(default_factory=dict)  # agenda code to the reason
    resultats: dict[str, Resultat] = field(default_factory=dict)
    pv: dict | None = None
    sans_quorum: bool = False

    @property
    def ouverte(self) -> bool:
        return self.s is not None and self.pv is None

    def votants(self) -> list[str]:
        return [m for m in self.s.membres if m in self.s.presents or m in self.s.pouvoirs]

    def voix_de(self, personne: str) -> list[str]:
        """In whose name this person votes: their own, and those who gave them a proxy."""
        propre = [personne] if personne in self.s.presents else []
        return propre + [a for a, p in self.s.pouvoirs.items() if p == personne]

    def suivant(self) -> str | None:
        return next((c for c in self.points if c not in self.resultats and c not in self.tombes), None)


class Etat(
    EtatAchats,
    EtatAssistants,
    EtatAssociation,
    EtatInstitution,
    EtatAvis,
    EtatComptes,
    EtatDemandes,
    EtatImpots,
    EtatBiens,
    EtatCommune,
    EtatJournaux,
    EtatPersonnel,
    EtatRegistres,
    EtatDocuments,
    EtatEchanges,
    EtatParticipation,
):
    """Everything the events say, up to the last one read."""

    def __init__(self):
        self.rang = 0
        self.nom: str | None = None
        self.institution = self.organe = ""
        self.assemblee: Assemblee
        self.vote: Majorite
        self.actes: ReglesActes
        self.droits: ReglesDroits
        self.mandats: Mandats
        self.registre: Registre
        self.vie_privee: ReglesViePrivee | None = None  # none for a group founded before
        self.propositions: dict[str, Proposition] = {}
        self.seances: dict[str, Vive] = {}
        super().__init__()

    def suivre(self, e: dict) -> None:
        genre = e["genre"].replace(".", "_")
        getattr(self, f"_{genre}")(e["contenu"], e["auteur"], date.fromisoformat(e["jour"]))
        self.rang = e["rang"]
        self._annoncer(e)

    # --- The group and its people

    def _groupe_cree(self, c, auteur, jour) -> None:
        # The rules are copied into the event: changing a file later does not change what the group agreed on.
        lues = {g: LECTEURS[g](Fiche(f"{g}.toml", texte)) for g, texte in c["regles"].items() if g != "association"}
        self.nom, self.institution, self.organe = c["nom"], c["institution"], c["organe"]
        self.assemblee, self.vote, self.actes, self.droits = (lues[g] for g in ("assemblee", "vote", "actes", "droits"))
        self.participation, self.conservation = lues.get("participation"), lues.get("conservation")
        self.vie_privee, self.regles_registres = lues.get("vie_privee"), lues.get("registres")
        self.regles_comptables = lues.get("comptabilite")
        self.regles_achats, self.regles_subventions = lues.get("achats"), lues.get("subventions")
        if texte := c["regles"].get("association"):
            copies = {k: Fiche(f"{k}.toml", t) for k, t in c["annexes"].items()}
            fiche = Fiche("association.toml", texte)
            self.statuts = lire_copie(fiche, copies, self.regles_registres, self.regles_comptables)
            self.classe_institution = ASSOCIATION
        self.mandats, self.registre = Mandats(self.droits), Registre(self.actes, self.institution)

    def _mandat_donne(self, c, auteur, jour) -> None:
        fin = c["fin"] and date.fromisoformat(c["fin"])
        self.mandats.donner(Mandat(c["code"], c["personne"], c["role"], date.fromisoformat(c["debut"]), fin))

    def _mandat_clos(self, c, auteur, jour) -> None:
        self.mandats.clore(c["codes"], jour)

    def _organisation_creee(self, c, auteur, jour) -> None:
        self.mandats.organisations.add(c["code"])

    def _delegation_donnee(self, c, auteur, jour) -> None:
        dates = (date.fromisoformat(c["debut"]), date.fromisoformat(c["fin"]))
        self.mandats.deleguer(Delegation(c["code"], auteur, c["a"], tuple(c["droits"]), *dates))

    def _representation_donnee(self, c, auteur, jour) -> None:
        dates = (date.fromisoformat(c["debut"]), c["fin"] and date.fromisoformat(c["fin"]))
        self.mandats.representer(Representation(c["code"], c["organisation"], c["personne"], *dates))

    def _pouvoirs_clos(self, c, auteur, jour) -> None:
        self.mandats.cesser(c["codes"], jour)

    # --- The debate

    def _proposition_deposee(self, c, auteur, jour) -> None:
        p = Proposition(c["code"], auteur, jour, lire_texte(c["texte"]), c["expose"], c["chiffrage"])
        p.origine = c.get("origine")
        self.propositions[p.code] = p

    def _proposition_retiree(self, c, auteur, jour) -> None:
        self.propositions[c["proposition"]].retiree = True

    def _amendement_depose(self, c, auteur, jour) -> None:
        p = self.propositions[c["proposition"]]
        a = amendement_depuis(c["numero"], auteur, p.texte, lire_texte(c["texte"]), c["expose"])
        p.amendements[a.numero] = Depot(a, jour, c["chiffrage"])

    def _amendement_retire(self, c, auteur, jour) -> None:
        self.propositions[c["proposition"]].amendements[c["numero"]].retire = True

    def _argument_publie(self, c, auteur, jour) -> None:
        p = self.propositions[c["proposition"]]
        a = Argument(auteur, c["sens"], c["propos"], p.texte.empreinte, c["article"], c["alinea"])
        p.arguments.append({"argument": a, "jour": jour})

    # --- The sitting

    def _seance_convoquee(self, c, auteur, jour) -> None:
        points, details = [], {}
        for code in c["propositions"]:
            p = self.propositions[code]
            p.seance = c["code"]
            deposes = [d.amendement for d in p.en_lice()]
            for a in ordre_de_discussion(p.texte, deposes):
                cle = f"{code}-{a.numero}"
                points.append(Point(cle, f"{p.texte.titre} : amendement {a.numero}, {a.auteur}", self.vote, c["secret"]))
                details[cle] = {"proposition": code, "amendement": a.numero}
            points.append(Point(code, f"{p.texte.titre} : ensemble du texte", self.vote, c["secret"]))
            details[code] = {"proposition": code, "amendement": None}
        apres = c["apres"] and self.seances[c["apres"]].convocation.seance
        convocation = Convocation(
            self.institution, self.organe, date.fromisoformat(c["jour"]), jour, points, apres_defaut_de_quorum=apres
        )
        self.seances[c["code"]] = Vive(c["code"], convocation, details, auteur)

    def _seance_annulee(self, c, auteur, jour) -> None:
        self._liberer(self.seances.pop(c["seance"]))

    def _seance_ouverte(self, c, auteur, jour) -> None:
        v = self.seances[c["seance"]]
        v.s = Seance(self.assemblee, v.convocation, c["membres"], auteur)
        self._arriver(v, auteur)

    def _arriver(self, v: Vive, personne: str) -> None:
        v.s.arriver(personne)
        v.pouvoirs_annonces.pop(personne, None)
        for absent, porteur in list(v.pouvoirs_annonces.items()):
            if porteur == personne and absent in v.s.membres:
                v.s.donner_pouvoir(absent, porteur)
                del v.pouvoirs_annonces[absent]

    def _seance_arrivee(self, c, auteur, jour) -> None:
        self._arriver(self.seances[c["seance"]], auteur)

    def _seance_depart(self, c, auteur, jour) -> None:
        self.seances[c["seance"]].s.partir(auteur)

    def _seance_presidee(self, c, auteur, jour) -> None:
        self.seances[c["seance"]].s.presider(auteur)

    def _seance_pouvoir(self, c, auteur, jour) -> None:
        v = self.seances[c["seance"]]
        if v.s and c["porteur"] in v.s.presents:
            v.s.donner_pouvoir(auteur, c["porteur"])
        else:
            v.pouvoirs_annonces[auteur] = c["porteur"]

    def _seance_pouvoir_repris(self, c, auteur, jour) -> None:
        self.seances[c["seance"]].pouvoirs_annonces.pop(auteur)

    def _scrutin_ouvert(self, c, auteur, jour) -> None:
        v = self.seances[c["seance"]]
        point = v.points[c["point"]]
        if point["amendement"] is None:
            v.s.fixer_texte(c["point"], self.texte_amende(v, point["proposition"]).empreinte)
        secret = next(p.secret for p in v.convocation.points if p.code == c["point"])
        v.scrutin = {"code": c["scrutin"], "point": c["point"], "secret": secret, "bulletins": {}}

    def _scrutin_annule(self, c, auteur, jour) -> None:
        self.seances[c["seance"]].scrutin = None

    def _bulletin_depose(self, c, auteur, jour) -> None:
        self.seances[c["seance"]].scrutin["bulletins"][c["pour_le_compte_de"]] = c["choix"]

    def _scrutin_clos(self, c, auteur, jour) -> None:
        v = self.seances[c["seance"]]
        code, bulletins = v.scrutin["point"], v.scrutin["bulletins"]
        if v.scrutin["secret"]:
            # Two separate lists: this pairing means nothing and is only there to count. The minutes do not keep it.
            bulletins = dict(zip(c["votants"], c["bulletins"], strict=True))
        r = v.resultats[code] = v.s.voter(code, bulletins)
        v.scrutin = None
        point = v.points[code]
        if point["amendement"] and r.adopte:
            v.adoptes.setdefault(point["proposition"], []).append(point["amendement"])
            self._faire_tomber(v, point["proposition"])

    def _faire_tomber(self, v: Vive, code: str) -> None:
        p, adoptes = self.propositions[code], v.adoptes[code]
        for cle, x in v.points.items():
            if x["proposition"] == code and x["amendement"] and cle not in v.resultats and cle not in v.tombes:
                essai = appliquer(p.texte, [p.amendements[n].amendement for n in (*adoptes, x["amendement"])])
                if x["amendement"] in essai.tombes:
                    v.tombes[cle] = essai.tombes[x["amendement"]]

    def texte_amende(self, v: Vive, code: str) -> Texte:
        p = self.propositions[code]
        return appliquer(p.texte, [p.amendements[n].amendement for n in v.adoptes.get(code, [])]).texte

    def _seance_levee(self, c, auteur, jour) -> None:
        v = self.seances[c["seance"]]
        comptes, requis = v.s.quorum()
        v.sans_quorum = comptes < requis and not v.resultats
        v.pv = v.s.lever()
        if v.pv["empreinte"] != c["proces_verbal"]:
            raise ValueError(f"sitting {v.code}: the minutes can no longer be rebuilt from the events")
        for code in self._liberer(v):
            if (r := v.resultats.get(code)) is None:
                continue  # not reached: back to the debate
            p = self.propositions[code]
            p.issue, p.decision, p.adoptes = ADOPTEE if r.adopte else REJETEE, v.code, tuple(v.adoptes.get(code, []))
            if r.adopte:
                p.final, p.chiffrage_final = self.texte_amende(v, code), _chiffrage_final(p)

    def _liberer(self, v: Vive) -> list[str]:
        codes = [x["proposition"] for x in v.points.values() if x["amendement"] is None]
        for code in codes:
            self.propositions[code].seance = None
        return codes

    def _regle_accordee(self, c, auteur, jour) -> None:
        self.propositions[c["proposition"]].chiffrage_final = c["chiffrage"]

    # --- Acts

    def _acte_signe(self, c, auteur, jour) -> None:
        p = self.propositions[c["proposition"]]
        v = self.seances[p.decision]
        acte = Acte(
            self.institution, self.organe, c["type"], p.final.titre, v.convocation.seance, auteur, c["qualite"], p.final,
            abroge=tuple(c["abroge"]),
        )  # fmt: skip
        p.numero = self.registre.enregistrer(acte, jour, v.pv, p.code)

    def _acte_formalite(self, c, auteur, jour) -> None:
        self.registre.accomplir(c["numero"], c["formalite"], jour)
        if c["formalite"] == PUBLICATION:
            next(p for p in self.propositions.values() if p.numero == c["numero"]).publiee = True


def _chiffrage_final(p: Proposition) -> dict | None:
    """The costing that holds for the text as adopted. Two amended costings cannot be merged: none is kept then."""
    amendes = [d.chiffrage for n in p.adoptes if (d := p.amendements[n]).chiffrage]
    return p.chiffrage if not amendes else amendes[0] if len(amendes) == 1 else None


class Groupe(
    ActionsAchats,
    ActionsAssistants,
    ActionsAssociation,
    ActionsInstitution,
    ActionsAvis,
    ActionsComptes,
    ActionsCourrier,
    ActionsDemandes,
    ActionsRegistres,
    ActionsSante,
    ActionsBiens,
    ActionsCommune,
    ActionsImpots,
    ActionsJournaux,
    ActionsPersonnel,
    ActionsSubventions,
    ActionsVersements,
    ActionsDocuments,
    ActionsDonnees,
    ActionsEchanges,
    ActionsParticipation,
):
    """The actions open to people. Each one is tried on the state before it is written."""

    def __init__(self, magasin: Magasin):
        self.m = magasin
        self._etat = Etat()
        self._par: str | None = None  # the person acting, when it is for an organisation
        super().__init__()

    @contextmanager
    def agissant(self, personne: str | None, pour: str | None) -> Iterator[None]:
        """Actions inside are those of an organisation. Each event also keeps who acted for it."""
        if pour is not None and pour not in self.etat.mandats.representees(personne, self.m.aujourdhui()):
            raise Irregularite("Vous ne représentez pas cette organisation")
        self._par = personne if pour else None
        try:
            yield
        finally:
            self._par = None

    @property
    def etat(self) -> Etat:
        with self.m.verrou:
            for e in self.m.evenements(self._etat.rang):
                self._etat.suivre(e)
            return self._etat

    def _noter(self, auteur: str | None, genre: str, **contenu) -> None:
        if self._par and auteur in self.etat.mandats.organisations:
            contenu["par"] = self._par
        with self.m.verrou:
            try:
                with self.m.ecriture():
                    self._etat.suivre(self.m.noter(auteur, genre, contenu))
            except BaseException:
                # What was refused may have half changed the state: read it again from what was kept.
                self._etat = Etat()
                raise

    def controler(self) -> list[str]:
        """What shows that something was altered outside the app: the chain, then what is kept apart from it."""
        return self.m.verifier() or [
            *self.controler_registres(),
            *self.controler_comptes(),
            *self.controler_association(),
            *self.controler_achats(),
            *self.controler_impots(),
            *self.controler_journaux(),
            *self.controler_demandes(),
            *self.controler_echanges(),
        ]

    def _exiger(self, personne: str, droit: str) -> None:
        self.etat.mandats.exiger(personne, droit, self.m.aujourdhui())

    def peut(self, personne: str | None, droit: str) -> bool:
        return personne is not None and self.etat.mandats.peut(personne, droit, self.m.aujourdhui())

    def representees(self, personne: str) -> list[str]:
        return self.etat.mandats.representees(personne, self.m.aujourdhui()) if self.etat.nom else []

    # --- The group and its people

    def fonder(self, nom: str, regles: dict[str, str], fondateur: str) -> None:
        nom = " ".join(nom.split())
        if self.etat.nom:
            raise Irregularite("Ce groupe existe déjà")
        if not 2 <= len(nom) <= 80:
            raise Irregularite("Donnez au groupe un nom de 2 à 80 caractères")
        permis, regles = choix_de_regles(), {g: x for g, x in regles.items() if x or g not in FACULTATIFS}
        if set(permis) - set(regles) - FACULTATIFS or any(regles[g] not in permis.get(g, ()) for g in regles):
            raise Irregularite("Choisissez une règle dans chaque liste")
        textes = {g: (RACINE / DOSSIERS[g] / f"{regles[g]}.toml").read_text(encoding="utf-8") for g in regles}
        plus = {}
        if x := regles.get("association"):
            for genre, voulu in (("registres", lire_statuts(x).registres), ("comptabilite", lire_statuts(x).comptabilite)):
                if regles[genre] != voulu:
                    raise Irregularite(f"Ces statuts vont avec un autre choix : « {permis[genre][voulu]} »")
            plus = {"annexes": annexes(x)}
        with self.m.ecriture():
            institution = f"groupe/{secrets.token_hex(4)}"
            cree = {"nom": nom, "institution": institution, "organe": "Assemblée du groupe", "regles": textes}
            self._noter(fondateur, "groupe.cree", **cree, **plus)
            for role in self._etat.droits.fondateur:
                self._donner(fondateur, fondateur, role, self.m.aujourdhui(), None)

    def _donner(self, par: str, personne: str, role: str, debut: date, fin: date | None) -> None:
        code = f"m{len(self.etat.mandats.liste) + 1}"
        self._noter(
            par, "mandat.donne", code=code, personne=personne, role=role, debut=debut.isoformat(), fin=fin and fin.isoformat()
        )

    def donner_role(self, par: str, personne: str, role: str, debut: date | None = None, fin: date | None = None) -> None:
        self._exiger(par, ORGANISER)
        if personne not in self.m.noms():
            raise Irregularite("Cette personne n'a pas de compte dans le groupe")
        jour = self.m.aujourdhui()
        if debut and debut < jour:
            raise Irregularite("Un rôle ne se donne pas dans le passé")
        self._donner(par, personne, role, debut or jour, fin)

    def retirer_role(self, par: str, code: str) -> None:
        self._exiger(par, ORGANISER)
        self._noter(par, "mandat.clos", codes=[code])

    def creer_organisation(self, par: str, nom: str, role: str, personne: str) -> str:
        """An organisation joins the group, with a first person to act for it."""
        self._exiger(par, ORGANISER)
        with self.m.ecriture():
            code = self.m.creer_organisation(nom)
            self._noter(par, "organisation.creee", code=code)
            self._donner(par, code, role, self.m.aujourdhui(), None)
            self.representer(par, code, personne)
        return code

    def _debut(self, debut: date | None) -> date:
        jour = self.m.aujourdhui()
        if debut and debut < jour:
            raise Irregularite("Un pouvoir ne se donne pas dans le passé")
        return debut or jour

    def _code_pouvoir(self) -> str:
        return f"d{len(self.etat.mandats.delegations) + len(self.etat.mandats.representations) + 1}"

    def representer(self, par: str, organisation: str, personne: str, debut: date | None = None, fin: date | None = None) -> None:
        self._exiger(par, ORGANISER)
        if personne not in self.m.personnes():
            raise Irregularite("Cette personne n'a pas de compte dans le groupe")
        self._noter(
            par, "representation.donnee", code=self._code_pouvoir(), organisation=organisation, personne=personne,
            debut=self._debut(debut).isoformat(), fin=fin and fin.isoformat(),
        )  # fmt: skip

    def deleguer(self, de: str, a: str, droits: list[str], fin: date | None, debut: date | None = None) -> None:
        """Lend rights one holds. Whoever receives them cannot pass them on."""
        if a not in self.m.personnes():
            raise Irregularite("Choisissez une personne du groupe")
        if fin is None:
            raise Irregularite("Une délégation a une date de fin")
        self._noter(
            de, "delegation.donnee", code=self._code_pouvoir(), a=a, droits=sorted(set(droits)),
            debut=self._debut(debut).isoformat(), fin=fin.isoformat(),
        )  # fmt: skip

    def cesser(self, personne: str, code: str) -> None:
        """Either side can end a delegation. A representation is ended by the person or by an organiser."""
        etat = self.etat.mandats
        concernes = {d.code: {d.de, d.a} for d in etat.delegations} | {r.code: {r.personne} for r in etat.representations}
        if personne not in concernes.get(code, set()) and not (code in concernes and self.peut(personne, ORGANISER)):
            raise Irregularite("Ce pouvoir n'est pas le vôtre")
        self._noter(personne, "pouvoirs.clos", codes=[code])

    def inviter(self, par: str, roles: list[str]) -> str:
        self._exiger(par, ORGANISER)
        if not roles or set(roles) - set(self.etat.droits.roles):
            raise Irregularite("Choisissez au moins un rôle pour la personne invitée")
        return self.m.creer_lien(roles, par)

    def rouvrir(self, par: str, compte: str) -> str:
        """A link for a member who lost their key. It is logged where that member and the organisers can see it."""
        self._exiger(par, ORGANISER)
        if compte not in self.m.personnes():
            raise Irregularite("Compte introuvable")
        with self.m.ecriture():
            self.m.tracer("lien de retour créé", compte, par)
            return self.m.creer_lien([], par, compte)

    def revoquer(self, par: str, lien: str) -> None:
        self._exiger(par, ORGANISER)
        self.m.fermer_lien(lien, "révoqué")

    def accueillir(self, lien: str, nom: str) -> str:
        """Use an invitation: open the account and give the roles it promised, if whoever wrote it still organises."""
        with self.m.ecriture():
            x = self.m.lien(lien)
            if x is None or x["compte"]:
                raise Irregularite("Cette invitation n'est plus valable. Demandez-en une autre")
            self._exiger(x["cree_par"], ORGANISER)
            compte = self.m.creer_compte(nom)
            self.m.fermer_lien(x["id"], "utilisé")
            for role in json.loads(x["roles"]):
                self._donner(x["cree_par"], compte, role, self.m.aujourdhui(), None)
            return compte

    def partir(self, compte: str, meme_en_seance: bool = False) -> None:
        """Close one's account. What was voted and signed stays, under an identifier that no longer has a name."""
        if not meme_en_seance and any(v.ouverte and compte in v.s.presents for v in self.etat.seances.values()):
            raise Irregularite("Quittez d'abord la séance en cours")
        with self.m.ecriture():
            self.retirer_ses_demandes(compte)
            jour = self.m.aujourdhui()
            codes = [x.code for x in self.etat.mandats.de(compte) if x.fin is None or x.fin > jour]
            if codes:
                self._noter(compte, "mandat.clos", codes=codes)
            mandats = self.etat.mandats
            pouvoirs = [d.code for d in mandats.delegations if compte in (d.de, d.a) and d.fin > jour]
            pouvoirs += [r.code for r in mandats.representations if r.personne == compte and (r.fin is None or r.fin > jour)]
            if pouvoirs:
                self._noter(compte, "pouvoirs.clos", codes=pouvoirs)
            self.m.effacer_compte(compte)
        self.atelier_ia.oublier(compte)
        if self.copies:
            self.copies.oublier(compte)

    # --- The debate

    def _proposition(self, code: str) -> Proposition:
        if code not in self.etat.propositions:
            raise Irregularite("Proposition introuvable")
        return self._etat.propositions[code]

    def _en_debat(self, code: str) -> Proposition:
        p = self._proposition(code)
        if p.statut != DEBAT:
            raise Irregularite(f"Cette proposition n'est plus ouverte au débat : elle est {p.statut}")
        return p

    @staticmethod
    def _texte(titre: str, corps: str) -> Texte:
        if len(corps) > TEXTE_MAX:
            raise Irregularite(f"Ce texte est trop long : {TEXTE_MAX} caractères au plus")
        titre, corps = " ".join(titre.split()), corps.replace("\r\n", "\n").strip()
        if not titre or len(titre) > 200 or not corps:
            raise Irregularite("Il faut un titre, 200 caractères au plus, et un texte")
        if not corps.startswith("## Article"):
            corps = f"## Article 1\n\n{corps}"  # a short text needs no headings
        try:
            return lire_texte(f"# {titre}\n\n{corps}")
        except ValueError as e:
            raise Irregularite(
                "Écrivez « ## Article 1 » sur sa ligne, puis ses paragraphes, chacun séparé par une ligne vide"
            ) from e

    @staticmethod
    def _propos(texte: str, requis: bool) -> str:
        texte = texte.replace("\r\n", "\n").strip()
        if requis and not texte:
            raise Irregularite("Écrivez votre message")
        if len(texte) > PROPOS_MAX:
            raise Irregularite(f"{PROPOS_MAX} caractères au plus")
        return texte

    def proposer(self, auteur: str, titre: str, corps: str, expose: str = "", reforme: str = "", origine: str = "") -> str:
        self._exiger(auteur, "proposer")
        if origine:
            self.titre_participation(origine)  # refuses what does not exist
        texte, code = self._texte(titre, corps), f"P{len(self.etat.propositions) + 1}"
        chiffrage = chiffrer(reforme) if reforme.strip() else None
        self._noter(
            auteur, "proposition.deposee", code=code, texte=texte.en_markdown(), expose=self._propos(expose, False),
            reforme=reforme, chiffrage=chiffrage, origine=origine or None,
        )  # fmt: skip
        return code

    def retirer(self, auteur: str, code: str) -> None:
        if self._en_debat(code).auteur != auteur:
            raise Irregularite("Seul son auteur peut retirer une proposition")
        self._noter(auteur, "proposition.retiree", proposition=code)

    def amender(self, auteur: str, code: str, corps: str, expose: str = "", reforme: str = "") -> str:
        """Table an amendment by rewriting the text: the changes are found by comparing."""
        self._exiger(auteur, "amender")
        p = self._en_debat(code)
        texte, numero = self._texte(p.texte.titre, corps), str(len(p.amendements) + 1)
        chiffrage = chiffrer(reforme) if reforme.strip() else None
        if texte == p.texte:
            raise Irregularite("Cet amendement ne change rien au texte")
        try:
            amendement_depuis(numero, auteur, p.texte, texte)
        except ValueError as e:
            raise Irregularite("Gardez les articles dans leur ordre. Pour en ajouter un, numérotez-le « 1 bis »") from e
        self._noter(
            auteur, "amendement.depose", proposition=code, numero=numero, texte=texte.en_markdown(),
            expose=self._propos(expose, False), reforme=reforme, chiffrage=chiffrage,
        )  # fmt: skip
        return numero

    def retirer_amendement(self, auteur: str, code: str, numero: str) -> None:
        d = self._en_debat(code).amendements.get(numero)
        if d is None or d.retire or d.amendement.auteur != auteur:
            raise Irregularite("Seul son auteur peut retirer un amendement, une seule fois")
        self._noter(auteur, "amendement.retire", proposition=code, numero=numero)

    def argumenter(self, auteur: str, code: str, article: str, alinea: int, sens: str, propos: str) -> None:
        self._exiger(auteur, "debattre")
        p = self._en_debat(code)
        if sens not in ("pour", "contre", "question") or not 1 <= alinea <= len(p.texte.articles.get(article, ())):
            raise Irregularite("Choisissez un alinéa du texte, et dites si vous êtes pour, contre, ou si c'est une question")
        propos = self._propos(propos, True)
        self._noter(auteur, "argument.publie", proposition=code, article=article, alinea=alinea, sens=sens, propos=propos)

    # --- The sitting

    def _seance(self, code: str, ouverte: bool = True) -> Vive:
        v = self.etat.seances.get(code)
        if v is None:
            raise Irregularite("Séance introuvable")
        if ouverte and not v.ouverte:
            raise Irregularite("Cette séance n'est pas ouverte")
        return v

    def _hors_scrutin(self, v: Vive) -> None:
        if v.scrutin:
            raise Irregularite("Un vote est en cours : attendez qu'il soit clos")

    def _presidence(self, personne: str, v: Vive) -> None:
        if v.s.president != personne:
            raise Irregularite("Seule la personne qui préside la séance peut faire cela")

    def convoquer(self, auteur: str, jour: date, propositions: list[str], secret: bool = False, apres: str | None = None) -> str:
        self._exiger(auteur, "presider")
        aujourdhui = self.m.aujourdhui()
        if jour < aujourdhui:
            raise Irregularite("Une séance ne se convoque pas dans le passé")
        if not propositions or len(set(propositions)) != len(propositions):
            raise Irregularite("Choisissez au moins une proposition à mettre à l'ordre du jour")
        for p in propositions:
            self._en_debat(p)
        if apres is not None:
            avant = self._seance(apres, ouverte=False)
            prevues = {x["proposition"] for x in avant.points.values()}
            if not avant.sans_quorum or not set(propositions) <= prevues:
                raise Irregularite("Une seconde séance reprend l'ordre du jour d'une première qui n'a pas eu le quorum")
        code = f"S{secrets.token_hex(3)}"
        premiere = avant.convocation.seance if apres is not None else None
        essai = Convocation(self._etat.institution, self._etat.organe, jour, aujourdhui, (Point("x", "x"),), None, premiere)
        Seance(self._etat.assemblee, essai, [auteur], auteur)  # refuses a notice that is too short
        self._noter(
            auteur, "seance.convoquee", code=code, jour=jour.isoformat(), propositions=propositions, secret=secret, apres=apres
        )
        return code

    def annuler_seance(self, auteur: str, code: str) -> None:
        self._exiger(auteur, "presider")
        if self._seance(code, ouverte=False).s:
            raise Irregularite("Cette séance a déjà été ouverte")
        self._noter(auteur, "seance.annulee", seance=code)

    def ouvrir(self, auteur: str, code: str) -> None:
        self._exiger(auteur, "presider")
        v, jour = self._seance(code, ouverte=False), self.m.aujourdhui()
        if v.s:
            raise Irregularite("Cette séance a déjà été ouverte")
        if v.convocation.seance != jour:
            raise Irregularite(f"Cette séance se tient le {v.convocation.seance:%d/%m/%Y}")
        membres = self._etat.mandats.titulaires("voter", jour)
        if auteur not in membres:
            raise Irregularite("Pour présider, il faut aussi être membre")
        self._noter(auteur, "seance.ouverte", seance=code, membres=membres)

    def arriver(self, personne: str, code: str) -> None:
        v = self._seance(code)
        self._hors_scrutin(v)
        if personne not in v.s.membres:
            raise Irregularite("Vous n'étiez pas membre à l'ouverture de la séance")
        if personne in v.s.presents:
            raise Irregularite("Vous êtes déjà compté parmi les présents")
        self._noter(personne, "seance.arrivee", seance=code)

    def quitter(self, personne: str, code: str) -> None:
        v = self._seance(code)
        self._hors_scrutin(v)
        if v.s.president == personne:
            raise Irregularite("Confiez d'abord la présidence, ou levez la séance")
        self._noter(personne, "seance.depart", seance=code)

    def prendre_presidence(self, personne: str, code: str) -> None:
        self._exiger(personne, "presider")
        v = self._seance(code)
        self._hors_scrutin(v)
        if v.s.president == personne:
            raise Irregularite("Vous présidez déjà")
        self._noter(personne, "seance.presidee", seance=code)

    def donner_pouvoir(self, absent: str, code: str, porteur: str) -> None:
        """Let someone else vote for oneself, ahead of the sitting or while it is held."""
        self._exiger(absent, "voter")
        v = self._seance(code, ouverte=False)
        if v.pv:
            raise Irregularite("Cette séance est terminée")
        self._hors_scrutin(v)
        if absent == porteur or not self.peut(porteur, "voter"):
            raise Irregularite("Choisissez un autre membre pour porter votre pouvoir")
        if v.s and absent in v.s.presents:
            raise Irregularite("Vous êtes présent : votez en personne, ou quittez d'abord la séance")
        en_seance = v.s.pouvoirs if v.s else {}
        if absent in v.pouvoirs_annonces or absent in en_seance:
            raise Irregularite("Vous avez déjà donné votre pouvoir")
        portes = [p for a, p in (v.pouvoirs_annonces | en_seance).items() if p == porteur]
        if len(portes) >= self._etat.assemblee.pouvoirs:
            raise Irregularite(f"Un membre porte au plus {self._etat.assemblee.pouvoirs} pouvoir(s) dans ce groupe")
        self._noter(absent, "seance.pouvoir", seance=code, porteur=porteur)

    def reprendre_pouvoir(self, absent: str, code: str) -> None:
        v = self._seance(code, ouverte=False)
        if absent not in v.pouvoirs_annonces:
            raise Irregularite("Aucun pouvoir à reprendre. En séance, il prend fin dès que vous arrivez")
        self._noter(absent, "seance.pouvoir_repris", seance=code)

    def ouvrir_scrutin(self, personne: str, code: str, point: str) -> None:
        v = self._seance(code)
        self._presidence(personne, v)
        self._hors_scrutin(v)
        if point != v.suivant():
            raise Irregularite("Les points se votent dans l'ordre du jour, une seule fois")
        comptes, requis = v.s.quorum()
        if comptes < requis:
            raise Irregularite(f"Quorum non atteint : {comptes} membres comptés, {requis} requis")
        self._noter(personne, "scrutin.ouvert", seance=code, point=point, scrutin=f"V{secrets.token_hex(6)}")

    def voter(self, personne: str, code: str, scrutin: str, choix: str, pour_le_compte_de: str | None = None) -> None:
        v, votant = self._seance(code), pour_le_compte_de or personne
        if v.scrutin is None or v.scrutin["code"] != scrutin:
            raise Irregularite("Ce vote est clos")
        if choix not in ("pour", "contre", "abstention"):
            raise Irregularite("Votez pour, contre, ou abstenez-vous")
        if votant not in v.voix_de(personne):
            raise Irregularite("Vous ne pouvez voter que pour vous, si vous êtes présent, et pour qui vous a donné pouvoir")
        if v.scrutin["secret"]:
            self.m.voter_secretement(scrutin, votant, choix)
        else:
            self._noter(personne, "bulletin.depose", seance=code, scrutin=scrutin, pour_le_compte_de=votant, choix=choix)

    def ont_vote(self, v: Vive) -> list[str]:
        return self.m.emarges(v.scrutin["code"]) if v.scrutin["secret"] else sorted(v.scrutin["bulletins"])

    def clore_scrutin(self, personne: str, code: str) -> None:
        v = self._seance(code)
        self._presidence(personne, v)
        if v.scrutin is None:
            raise Irregularite("Aucun vote n'est ouvert")
        with self.m.ecriture():
            votants, bulletins = self.m.vider_urne(v.scrutin["code"]) if v.scrutin["secret"] else (None, None)
            self._noter(personne, "scrutin.clos", seance=code, scrutin=v.scrutin["code"], votants=votants, bulletins=bulletins)

    def annuler_scrutin(self, personne: str, code: str) -> None:
        """Stop a vote opened by mistake, before it is counted. Its ballots are not looked at."""
        v = self._seance(code)
        self._presidence(personne, v)
        if v.scrutin is None:
            raise Irregularite("Aucun vote n'est ouvert")
        with self.m.ecriture():
            if v.scrutin["secret"]:
                self.m.vider_urne(v.scrutin["code"])
            self._noter(personne, "scrutin.annule", seance=code, scrutin=v.scrutin["code"])

    def lever(self, personne: str, code: str) -> None:
        v = self._seance(code)
        self._presidence(personne, v)
        self._hors_scrutin(v)
        empreinte = copy.deepcopy(v.s).lever()["empreinte"]
        self._noter(personne, "seance.levee", seance=code, proces_verbal=empreinte)

    # --- From the text to the rule

    def concordance(self, p: Proposition, texte: Texte, chiffrage: dict | None) -> Concordance | None:
        """What the coded figures and the text say of each other, or nothing when no rule is coded."""
        regles = changements(chiffrage)
        return confronter(regles, texte) if regles else None

    def regle_a_accorder(self, p: Proposition) -> bool:
        """An adopted text that came with a costing, whose rules no longer say what was voted."""
        if p.final is None or not any([p.chiffrage, *(d.chiffrage for d in p.amendements.values())]):
            return False
        x = self.concordance(p, p.final, p.chiffrage_final)
        return p.chiffrage_final is None or (x is not None and not x.complete)

    def accorder_regle(self, auteur: str, code: str, reforme: str) -> None:
        """Give the adopted text the costing that matches it. The text itself no longer moves."""
        p = self._proposition(code)
        if auteur != p.auteur:
            self._exiger(auteur, "signer")
        if not self.regle_a_accorder(p):
            raise Irregularite("Le chiffrage de ce texte n'est pas à refaire")
        chiffrage = chiffrer(reforme)
        x = self.concordance(p, p.final, chiffrage)
        if x and not x.complete:
            absents = [c.nom for c, liens in x.liens if not all(y.lieu for y in liens)]
            raise Irregularite(f"Le texte adopté ne dit pas ces chiffres : {', '.join(absents)}")
        self._noter(auteur, "regle.accordee", proposition=code, reforme=reforme, chiffrage=chiffrage)

    def regle_codee(self, code: str) -> str:
        """The rule file of a published act, ready for the engine."""
        p = self._proposition(code)
        debut = self.etat.registre.en_vigueur_le(p.numero) if p.numero else None
        regles = changements(p.chiffrage_final)
        if debut is None or not regles:
            raise Irregularite("Une règle codée se télécharge quand la décision est en vigueur")
        return coder(p.final, p.numero, regles, debut)

    # --- Acts

    def signer(self, personne: str, code: str, type_: str, qualite: str, abroge: list[str] = ()) -> None:
        self._exiger(personne, "signer")
        if self._proposition(code).statut != ADOPTEE:
            raise Irregularite("On ne signe qu'une proposition adoptée, une seule fois")
        qualite = " ".join(qualite.split())
        if qualite and (de := self.etat.mandats.delegant(personne, "signer", self.m.aujourdhui())):
            qualite += f", par délégation de {de}"
        self._noter(personne, "acte.signe", proposition=code, type=type_, qualite=qualite, abroge=list(abroge))

    def accomplir(self, personne: str, numero: str, formalite: str) -> None:
        self._exiger(personne, "publier")
        self._noter(personne, "acte.formalite", numero=numero, formalite=formalite)

    def regroupes(self) -> dict[str, list[Proposition]]:
        """Proposals by status, the latest first."""
        ordre = [INSCRITE, DEBAT, ADOPTEE, SIGNEE, PUBLIEE, REJETEE, RETIREE]
        par_statut = {k: [p for p in self.etat.propositions.values() if p.statut == k][::-1] for k in ordre}
        return {k: x for k, x in par_statut.items() if x}
