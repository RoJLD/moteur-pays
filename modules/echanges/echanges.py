"""Institutions that ask each other for what a person already told one of them, and a log of every reading.

There is no central file and no common number. Each institution keeps its registers and its own log. A reading finds the person
by what the person wrote in the request, returns only the fields the rules list, or a yes or no, and leaves the same line on
both sides, so that neither can hide it. A refused reading leaves a line too.

The person sees who read what, when and why, and can have a reading looked into. The log holds the names of the fields, never
their values. Knowing who is asking, by a password or a certificate, is left to whoever calls this.
"""

import secrets
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

from modules.demarches.dossier import EN_RETARD, INCOMPLET, INSTRUCTION, Demarche, Dossier
from modules.droits.mandats import Mandats
from modules.echanges.regles import OUI_NON, Lecture, ReglesEchanges
from modules.registres.chaine import EFFACEMENT, Chaine
from modules.registres.registres import Registres
from modules.reglement import Irregularite

LECTURE, REFUS, SIGNALEMENT, REPONSE = "lecture", "refus", "signalement", "réponse"
PERSONNE = "la personne elle-même"


@dataclass
class JournalAcces(Chaine):
    regles: ReglesEchanges
    journal: list[dict] = field(default_factory=list)
    contenus: dict[int, dict] = field(default_factory=dict)

    def __post_init__(self):
        self._classer()

    def _lignes(self, *genres: str) -> list[tuple[dict, dict]]:
        return [(e, self.contenus[e["rang"]]) for e in self.journal if e["genre"] in genres and e["rang"] in self.contenus]

    def lectures_de(self, personne: str, jour: date) -> list[dict]:
        """What the person sees: each reading of their data, in words. One that is still held back is not listed."""
        vues = []
        for e, c in self._lignes(LECTURE):
            x = self.regles.lectures.get(c["type"])
            le = date.fromisoformat(e["jour"])
            if c["personne"] != personne or (x and x.differe and jour <= x.differe.fin(le)):
                continue
            vues.append({"code": e["code"], "jour": le, "par": c["par"], "champs": c["champs"], "pourquoi": c["pourquoi"]})
        return vues

    def signaler(self, jour: date, personne: str, code: str, motif: str) -> None:
        """The person does not understand a reading: someone has to answer."""
        if code not in {x["code"] for x in self.lectures_de(personne, jour)}:
            raise Irregularite("Cette lecture ne vous concerne pas, ou n'existe pas")
        if not motif.strip():
            raise Irregularite("Un signalement dit ce qui étonne")
        self._noter(jour, SIGNALEMENT, code, personne, motif=motif)

    def repondre(self, jour: date, code: str, conclusion: str, auteur: str) -> None:
        lue = next((e for e, _ in self._lignes(LECTURE, REFUS) if e["code"] == code), None)
        if lue is None:
            raise Irregularite(f"Lecture introuvable : {code}")
        if not conclusion.strip():
            raise Irregularite("Une réponse dit ce qui a été constaté")
        if auteur == lue["auteur"]:
            raise Irregularite("Une lecture est examinée par quelqu'un d'autre que son auteur")
        self._noter(jour, REPONSE, code, auteur, conclusion=conclusion)

    def a_examiner(self) -> dict[str, str]:
        """The readings someone must look into, and why: urgent ones, those a person reported, and unusual numbers."""
        raisons: dict[str, str] = {}
        par_jour = Counter((e["auteur"], e["jour"]) for e in self.journal if e["genre"] in (LECTURE, REFUS))
        for e in self.journal:
            if e["rang"] not in self.contenus:
                continue
            if e["genre"] in (LECTURE, REFUS):
                seuil = self.regles.alerte_par_jour
                if self.contenus[e["rang"]].get("urgence"):
                    raisons[e["code"]] = "Lue en urgence, sans demande ouverte"
                elif seuil and e["auteur"] != PERSONNE and par_jour[e["auteur"], e["jour"]] >= seuil:
                    raisons[e["code"]] = f"{par_jour[e['auteur'], e['jour']]} lectures par la même personne ce jour-là"
            elif e["genre"] == SIGNALEMENT:
                raisons[e["code"]] = f"Signalée par la personne : {self.contenus[e['rang']]['motif']}"
            elif e["genre"] == REPONSE:
                raisons.pop(e["code"], None)
        return raisons

    def oublier(self, jour: date, auteur: str) -> int:
        """Erase the lines whose time is over, unless someone still has to look into them. Returns how many readings."""
        effaces = {c for _, x in self._lignes(EFFACEMENT) for c in x["codes"]}
        attendues = self.a_examiner()
        codes = [
            e["code"]
            for e in self.journal
            if e["genre"] in (LECTURE, REFUS)
            and e["code"] not in effaces
            and e["code"] not in attendues
            and self.regles.conservation.fin(date.fromisoformat(e["jour"])) < jour
        ]
        if codes:
            self._noter(jour, EFFACEMENT, f"effacement-{secrets.token_hex(6)}", auteur, codes=codes, raison="fin de conservation")
            self._oublier(codes)
        return len(codes)


@dataclass
class Institution:
    code: str
    registres: Registres
    mandats: Mandats
    journal: JournalAcces


@dataclass(frozen=True)
class Reponse:
    code: str  # the same line in both logs
    valeurs: Mapping[str, object] = field(default_factory=dict)  # what is not known is absent
    oui: bool | None = None  # None when the holder does not know


def _age(naissance: date, jour: date) -> int:
    return jour.year - naissance.year - ((jour.month, jour.day) < (naissance.month, naissance.day))


class Echanges:
    def __init__(self, regles: ReglesEchanges, institutions: list[Institution]):
        self.regles, self.institutions = regles, {i.code: i for i in institutions}
        for x in regles.lectures.values():
            if manquantes := {x.detenteur, x.demandeur} - self.institutions.keys():
                raise ValueError(f"unknown institution {', '.join(sorted(manquantes))}")
        for i in institutions:
            regles.verifier(i.code, i.registres.regles)

    def lire(self, jour: date, type_: str, agent: str, dossier: Dossier | None = None, **options) -> Reponse:
        """An agent reads what an open request needs. The person is the one who made it, whoever the agent has in mind.

        Without a request: `identite`, the fields that find the person, and `urgence`, why it cannot wait, when the rules
        ask for one. With a yes or no and no age: `annonce`, the values to be checked.
        """
        return self._lire(jour, type_, agent, dossier, **options)

    def _lire(
        self,
        jour: date,
        type_: str,
        agent: str,
        dossier: Dossier | None = None,
        identite: Mapping[str, object] | None = None,
        urgence: str = "",
        annonce: Mapping[str, object] | None = None,
        demarche: Demarche | None = None,
    ) -> Reponse:
        if type_ not in self.regles.lectures:
            raise Irregularite("Aucune règle ne prévoit cette lecture")
        x = self.regles.lectures[type_]
        ici, la_bas = self.institutions[x.demandeur], self.institutions[x.detenteur]
        code = f"lecture-{secrets.token_hex(6)}"
        fiche, sujet = None, dossier.demandeur if dossier else PERSONNE if demarche else ""
        try:
            pourquoi = self._raison(jour, x, ici, agent, dossier, urgence, demarche)
            if dossier:
                identite = next(e for e in dossier.evenements if e["genre"] == "dépôt")["reponses"]
            fiche = self._trouver(jour, x, la_bas.registres, {k: (identite or {}).get(v) for k, v in x.identite.items()})
            reponse = self._repondre(jour, x, la_bas.registres, fiche, code, annonce or {})
        except Irregularite as e:
            self._tracer(jour, REFUS, code, agent, ici, la_bas, fiche or "", sujet, type_, motif=str(e))
            raise
        trace = {"champs": self._en_mots(x, la_bas.registres), "pourquoi": pourquoi, "urgence": bool(urgence and not dossier)}
        self._tracer(jour, LECTURE, code, agent, ici, la_bas, fiche, sujet, type_, **trace)
        return reponse

    def preremplir(self, jour: date, type_: str, demarche: Demarche, identite: Mapping[str, object]) -> Reponse:
        """The person starts a request and has the form filled in with what another institution knows. They may correct it.

        The caller has made sure that the person is who they say.
        """
        x = self.regles.lectures.get(type_)
        if x is None or not x.formulaire:
            raise Irregularite("Aucune règle ne prévoit de remplir ce formulaire")
        lue = self._lire(jour, type_, PERSONNE, identite=identite, demarche=demarche)
        connus = {c.code for c in demarche.champs}
        if inconnus := set(x.formulaire) - connus:
            raise ValueError(f"the form has no field {', '.join(sorted(inconnus))}")
        return Reponse(lue.code, {f: lue.valeurs[c] for f, c in x.formulaire.items() if c in lue.valeurs})

    # --- One reading, step by step

    def _raison(
        self,
        jour: date,
        x: Lecture,
        ici: Institution,
        agent: str,
        dossier: Dossier | None,
        urgence: str,
        demarche: Demarche | None,
    ) -> str:
        """Why the reading is allowed, in words the person will read, or a refusal."""
        if agent != PERSONNE:
            ici.mandats.exiger(agent, x.droit, jour)
        if demarche:
            if demarche.nom not in x.procedures:
                raise Irregularite("Cette démarche ne donne pas droit à cette lecture")
            return f"Vous remplissez une demande : {demarche.nom}"
        if dossier:
            if dossier.demarche.nom not in x.procedures:
                raise Irregularite("Cette démarche ne donne pas droit à cette lecture")
            if dossier.institution.rpartition("/")[2] != ici.code:
                raise Irregularite("Cette demande est faite à une autre institution")
            if (statut := dossier.etat(jour).statut) not in (INCOMPLET, INSTRUCTION, EN_RETARD):
                raise Irregularite(f"Cette demande n'est pas en cours d'instruction : {statut}")
            return f"{x.finalite}, pour votre demande : {dossier.demarche.nom}"
        if urgence.strip():
            if not x.urgence:
                raise Irregularite("Cette lecture n'est pas permise en urgence")
            return f"En urgence : {urgence}"
        if x.procedures:
            raise Irregularite("Cette lecture demande une demande en cours")
        return x.finalite

    @staticmethod
    def _trouver(jour: date, x: Lecture, registres: Registres, traits: dict) -> str:
        """One record and one only, or nothing: a near match would show someone else's data."""
        if any(v in (None, "") for v in traits.values()):
            raise Irregularite("Il manque de quoi trouver la personne")
        trouvees = registres.retrouver(x.registre, jour, traits)
        if len(trouvees) != 1:
            raise Irregularite("Personne introuvable avec ces informations, ou plusieurs à la fois")
        return trouvees[0]

    @staticmethod
    def _valeurs(jour: date, x: Lecture, registres: Registres, fiche: str) -> dict:
        propres, valeurs = registres.lire(fiche, jour), {}
        for champ in x.champs:
            lien, _, code = champ.rpartition(".")
            source = propres
            if lien:
                liens = [y for y in registres.liens(fiche, jour, lien) if y.de == fiche]
                source = registres.lire(liens[0].vers, jour) if len(liens) == 1 else {}  # several: nobody chooses for the person
            if code in source:
                valeurs[champ] = source[code]
        return valeurs

    def _repondre(self, jour: date, x: Lecture, registres: Registres, fiche: str, code: str, annonce: Mapping) -> Reponse:
        valeurs = self._valeurs(jour, x, registres, fiche)
        if x.reponse != OUI_NON:
            return Reponse(code, valeurs)
        if x.age_minimum is not None:
            naissance = valeurs.get(x.champs[0])
            return Reponse(code, oui=None if naissance is None else _age(naissance, jour) >= x.age_minimum)
        if set(annonce) != set(x.champs):
            raise Irregularite("Dire quelles valeurs vérifier, ni plus ni moins")
        connues = len(valeurs) == len(x.champs)
        return Reponse(code, oui=all(valeurs[c] == annonce[c] for c in x.champs) if connues else None)

    @staticmethod
    def _en_mots(x: Lecture, registres: Registres) -> list[str]:
        regles, noms = registres.regles, []
        for champ in x.champs:
            lien, _, code = champ.rpartition(".")
            types = regles.liens[lien].vers if lien else (x.registre,)
            nom = next(c.nom for t in types for c in regles.registres[t].champs if c.code == code)
            noms.append(f"{nom} (réponse par oui ou non)" if x.reponse == OUI_NON else nom)
        return noms

    @staticmethod
    def _tracer(
        jour: date,
        genre: str,
        code: str,
        agent: str,
        ici: Institution,
        la_bas: Institution,
        fiche: str,
        sujet: str,
        type_: str,
        **suite,
    ) -> None:
        """The same line on both sides, each with its own code for the person."""
        commun = {"type": type_, "par": ici.code, "chez": la_bas.code} | suite
        la_bas.journal._noter(jour, genre, code, agent, personne=fiche, **commun)
        if ici is not la_bas:
            ici.journal._noter(jour, genre, code, agent, personne=sujet, **commun)


def ecarts(lues: Mapping[str, object], reponses: Mapping[str, object]) -> list[str]:
    """The fields the person corrected in a form filled in for them: the holder has something to put right."""
    return [c for c, v in lues.items() if reponses.get(c) != v]


def comparer(a: Institution, b: Institution) -> list[str]:
    """Readings between two institutions that only one of them logged. Lines erased at the end of their time are left out."""

    def codes(i: Institution) -> dict[str, tuple]:
        return {e["code"]: (c["par"], c["chez"]) for e, c in i.journal._lignes(LECTURE, REFUS)}

    ca, cb, tous = codes(a), codes(b), []
    for ici, autre, chez in ((ca, cb, b), (cb, ca, a)):
        connus = {e["code"] for e in chez.journal.journal}
        tous += [
            f"{c} : absente du journal de {chez.code}"
            for c, deux in ici.items()
            if set(deux) == {a.code, b.code} and c not in autre and c not in connus
        ]
    return tous
