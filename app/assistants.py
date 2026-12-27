"""AI assistants in the app: which one the group uses, what each may read, and the work it does apart from the pages.

The rules are in `modules/assistants`. An answer takes from seconds to minutes, so a thread of its own asks the model, with texts taken
beforehand: it never reads the group. What it wrote stays in memory, for the person who asked, and goes when the app stops.
"""

import queue
import sys
import threading
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field

from app.chiffrage import Fiche
from app.saisie import en_clair
from modules.assistants.acces import (
    EXTERIEUR,
    GROUPE,
    LOCAL,
    PERSONNEL,
    PUBLIC,
    ReglesAssistants,
    Source,
    lire_regles_assistants,
)
from modules.assistants.assistant import Assistant, Ecrit
from modules.assistants.modeles import choisir
from modules.demarches.dossier import Demarche, Dossier
from modules.dette_publique.scenarios import RACINE
from modules.registres.champs import LISTE
from modules.reglement import Irregularite

REGLES = RACINE / "regles" / "assistants"
QUESTION, PROJET, FORMULAIRE, INSTRUCTION = "question", "projet", "formulaire", "instruction"
ATTEND, TRAVAILLE, FINI, ECHOUE = "attend son tour", "en cours", "prêt", "sans réponse"
GARDES, FILE_MAX = 10, 20  # answers kept for each person, and work waiting for everyone


@dataclass
class Travail:
    numero: int
    compte: str
    genre: str
    titre: str
    faire: Callable[[], Ecrit] | None
    objet: str = ""  # the procedure or the request it is about
    etat: str = ATTEND
    ecrit: Ecrit | None = None
    faute: str = ""

    @property
    def finie(self) -> bool:
        return self.etat in (FINI, ECHOUE)


class Atelier:
    """One piece of work at a time: a machine that runs a model has no room for two."""

    def __init__(self):
        self.verrou, self.travaux, self.suivant = threading.Lock(), {}, 1
        self.file: queue.Queue[Travail] = queue.Queue()
        self.fil: threading.Thread | None = None

    def confier(self, compte: str, genre: str, titre: str, faire: Callable[[], Ecrit], objet: str = "") -> int:
        with self.verrou:
            siens = [t for t in self.travaux.values() if t.compte == compte]
            if any(not t.finie for t in siens):
                raise Irregularite("L'IA travaille déjà pour vous. Attendez sa réponse")
            if sum(not t.finie for t in self.travaux.values()) >= FILE_MAX:
                raise Irregularite("Trop de demandes attendent déjà. Réessayez plus tard")
            for t in siens[: max(0, len(siens) - GARDES + 1)]:
                del self.travaux[t.numero]
            t = Travail(self.suivant, compte, genre, titre, faire, objet)
            self.travaux[t.numero], self.suivant = t, self.suivant + 1
            if self.fil is None:
                self.fil = threading.Thread(target=self._travailler, daemon=True)
                self.fil.start()
        self.file.put(t)
        return t.numero

    def _travailler(self) -> None:
        while True:
            t = self.file.get()
            with self.verrou:
                if t.numero not in self.travaux:  # forgotten while it waited
                    continue
                t.etat = TRAVAILLE
            ecrit, faute = None, ""
            try:
                ecrit = t.faire()
            except Irregularite as e:
                faute = str(e)
            except Exception:  # noqa: BLE001  one failed answer must not stop the next ones
                traceback.print_exc(file=sys.stderr)
                faute = "L'IA s'est arrêtée sur un problème imprévu"
            with self.verrou:
                t.ecrit, t.faute, t.faire, t.etat = ecrit, faute, None, ECHOUE if faute else FINI

    def de(self, compte: str) -> list[Travail]:
        with self.verrou:
            return [t for t in reversed(self.travaux.values()) if t.compte == compte]

    def lire(self, compte: str, numero: int) -> Travail:
        with self.verrou:
            t = self.travaux.get(numero)
        if t is None or t.compte != compte:
            raise Irregularite("Cette réponse n'est plus gardée")
        return t

    def oublier(self, compte: str, numero: int | None = None) -> None:
        with self.verrou:
            for t in [t for t in self.travaux.values() if t.compte == compte and numero in (None, t.numero)]:
                del self.travaux[t.numero]


@dataclass(frozen=True)
class ReglagesIA:
    """What the group chose: the rules, a model of this machine, and whether Claude may be asked."""

    regles: ReglesAssistants
    local: str = ""
    claude: bool = False
    lieux: dict[str, str] = field(init=False)  # where a model may be asked, and what people call it

    def __post_init__(self):
        lieux = {LOCAL: f"{self.local}, sur cet ordinateur"} if self.local else {}
        object.__setattr__(self, "lieux", lieux | ({EXTERIEUR: "Claude, chez Anthropic"} if self.claude else {}))


class EtatAssistants:
    def __init__(self):
        super().__init__()
        self.ia: ReglagesIA | None = None

    def _assistants_regles(self, c, auteur, jour) -> None:
        regles = lire_regles_assistants(Fiche("assistants.toml", c["texte"]))
        self.ia = ReglagesIA(regles, c["local"], c["claude"]) if c["local"] or c["claude"] else None


def _dire_demarche(d: Demarche) -> str:
    """The rules of a procedure, in words."""
    lignes = [f"Démarche : {d.nom}", f"Source : {d.source}", f"Délai de réponse : {d.delai.mois} mois et {d.delai.jours} jours"]
    for c in d.champs:
        dedans = f" ({', '.join(x.nom for x in c.champs)})" if c.type == LISTE else ""
        lignes.append(f"Demandé : {c.nom}{dedans}{'' if c.obligatoire else ', facultatif'}{'. ' + c.raison if c.raison else ''}")
    lignes += [f"Pièce : {p.nom}{'' if p.obligatoire else ', facultative'}" for p in d.pieces]
    lignes += [f"Étape : {x}" for x in d.etapes]
    return "\n".join([*lignes, *(f"À vérifier par une personne : {x}" for x in (d.droit.a_verifier if d.droit else ()))])


def _dire_dossier(d: Dossier) -> str:
    """What the person answered and handed in, without saying who they are: that is not needed here."""
    champs, reponses = {c.code: c for c in d.demarche.champs}, d.evenements[0]["reponses"]
    lignes = [f"Déposée le {d.evenements[0]['jour']:%d/%m/%Y}"]
    for k, v in reponses.items():
        if champs[k].type == LISTE:
            dedans = {c.code: c for c in champs[k].champs}
            lignes += [f"{champs[k].nom} : " + ", ".join(f"{dedans[a].nom} {en_clair(dedans[a], b)}" for a, b in x.items() if b is not None) for x in v or ()]  # fmt: skip
        elif v is not None:
            lignes.append(f"{champs[k].nom} : {en_clair(champs[k], v)}")
    recues = d._recues()
    return "\n".join([*lignes, *(f"Pièce {'reçue' if p.code in recues else 'manquante'} : {p.nom}" for p in d.demarche.pieces)])


class ActionsAssistants:
    choisir_ia = staticmethod(choisir)  # replaced in the tests: none of them asks a real model

    def __init__(self, *a):
        super().__init__(*a)
        self.atelier_ia = Atelier()

    def regler_assistants(self, qui: str, local: str, claude: bool) -> None:
        self._exiger(qui, "organiser")
        local, fichier = local.strip(), REGLES / "exemple-institution.toml"
        regles = lire_regles_assistants(fichier)
        if local:
            self.choisir_ia(regles, local)  # refuses a model that is not there, or not on this machine
        if claude:
            self.choisir_ia(regles, None)
        if self.etat.ia is None and not (local or claude):
            raise Irregularite("Donnez le nom d'un modèle de cet ordinateur, ou choisissez Claude")
        self._noter(qui, "assistants.regles", texte=fichier.read_text(encoding="utf-8"), local=local, claude=claude)

    def _ia(self, qui: str) -> ReglagesIA:
        self._exiger(qui, "lire")
        if self.etat.ia is None:
            raise Irregularite("Ce groupe n'utilise aucune IA")
        return self.etat.ia

    def preferer_ia(self, qui: str, lieu: str) -> None:
        """The one shown first to this person. It opens nothing: what each may read stays the same."""
        if lieu not in self._ia(qui).lieux:
            raise Irregularite("Choisissez une IA dans la liste")
        self.m.preferer_ia(qui, lieu)

    def _confier(self, qui: str, lieu: str, genre: str, titre: str, faire: Callable[[Assistant], Ecrit], objet="") -> int:
        ia = self._ia(qui)
        if lieu not in ia.lieux:
            raise Irregularite("Choisissez une IA dans la liste" if ia.lieux.keys() - {LOCAL} else "Aucune IA de cet ordinateur n'est réglée")  # fmt: skip
        choix, nom = self.choisir_ia, ia.local if lieu == LOCAL else None
        return self.atelier_ia.confier(qui, genre, titre, lambda: faire(Assistant(ia.regles, choix(ia.regles, nom))), objet)

    def source_ia(self, sur: str) -> tuple[str, Source] | None:
        """A text one may ask about: its name, and what a model gets. Only what every member already reads."""
        if p := self.etat.propositions.get(sur):
            texte = (p.final or p.texte).en_markdown()
            nature = PUBLIC if p.publiee else GROUPE
            return p.texte.titre, Source(sur, nature, texte if p.publiee else f"{texte}\nExposé : {p.expose}")
        if (x := self.etat.demarches.get(sur)) and x.ouverte:
            return x.demarche.nom, Source(sur, GROUPE, _dire_demarche(x.demarche))
        return None

    def lieux_pour(self, sur: str) -> dict[str, str]:
        """The models that may read this text."""
        ia = self.etat.ia
        if ia is None:
            return {}
        nature = lu[1].nature if (lu := self.source_ia(sur)) else PUBLIC
        return {k: x for k, x in ia.lieux.items() if nature in getattr(ia.regles, k)}

    def interroger_ia(self, qui: str, lieu: str, question: str, sur: str = "") -> int:
        self._ia(qui)
        lu = self.source_ia(sur)
        sources = [lu[1]] if lu else []
        titre = " ".join(question.split())
        titre = titre if len(titre) <= 90 else titre[:89] + "…"
        return self._confier(qui, lieu, QUESTION, titre or "Question", lambda a: a.repondre(question, sources))

    def rediger_ia(self, qui: str, lieu: str, demande: str) -> int:
        self._exiger(qui, "proposer")
        return self._confier(qui, lieu, PROJET, "Projet de proposition", lambda a: a.rediger(demande))

    def remplir_ia(self, qui: str, code: str, recit: str) -> int:
        """Someone's own story: for a model of this machine only, as the module checks again."""
        d = self.demarche(code).demarche
        return self._confier(qui, LOCAL, FORMULAIRE, f"Formulaire : {d.nom}", lambda a: a.remplir(d, recit), code)

    def preparer_ia(self, qui: str, code: str, question: str = "") -> int:
        """For whoever may examine this request. The person concerned sees that an AI read it, as for anyone who opens it."""
        d = self._instruire(qui, code)
        regle = Source("démarche", GROUPE, _dire_demarche(d.demarche))
        dossier = [Source("demande", PERSONNEL, _dire_dossier(d))]
        if d.demarche.droit:
            try:
                dossier.append(Source("calcul du droit", PERSONNEL, "\n".join(d.examiner().explication)))
            except Irregularite as e:
                dossier.append(Source("calcul du droit", PERSONNEL, str(e)))
        numero = self._confier(qui, LOCAL, INSTRUCTION, f"Préparer la demande {code}", lambda a: a.preparer(regle, dossier, question), code)  # fmt: skip
        self.m.tracer(f"demande {code} lue par une IA ({self.etat.ia.local})", d.demandeur, self._par or qui)
        return numero

    # --- What the person takes up, after reading it

    def _pret(self, qui: str, numero: int, genre: str) -> Travail:
        t = self.atelier_ia.lire(qui, numero)
        if t.genre != genre or t.etat != FINI:
            raise Irregularite("Cette réponse n'est pas prête, ou ne va pas ici")
        return t

    def brouillon_ia(self, qui: str, numero: int) -> dict[str, str]:
        x = self._pret(qui, numero, PROJET).ecrit
        corps = x.texte.en_markdown().split("\n\n", 1)[-1].strip()
        return {"titre": x.texte.titre, "corps": corps, "expose": f"{x.expose.strip()}\n\nPréparé avec une IA ({x.modele})."}

    def reponses_ia(self, qui: str, numero: int, code: str) -> dict[str, object]:
        t = self._pret(qui, numero, FORMULAIRE)
        if t.objet != code:
            raise Irregularite("Cette réponse va avec un autre formulaire")
        return dict(t.ecrit.valeurs)

    def mes_travaux_ia(self, qui: str) -> list[dict]:
        return [{"titre": t.titre, "etat": t.etat, "reponse": t.ecrit} for t in self.atelier_ia.de(qui)]
