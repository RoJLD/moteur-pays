"""A request to an institution, from its form to the decision and the appeal, with every date counted.

The rules of the procedure are data: fields, documents, steps, time to answer, what silence means, appeals. A file is the
list of what happened to it; its state on any day is computed from that list, so silence takes effect without anyone acting.

When the procedure has a `droit`, the dated rules say what the answers entitle to (see `droit.py`). A person still decides, and
may decide otherwise, but must then say why. The content of a document is not judged.
"""

from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path

from modules.demarches.droit import Droit, Examen, HorsRegles, examiner
from modules.registres.champs import Champ, erreurs
from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Delai, Irregularite, construire, lire_delai, lire_fiche

ACCORD, REFUS = "accord", "refus"
ACCEPTATION, REJET, AUCUN = "acceptation", "rejet", "aucun"
SUSPEND, REPART = "suspend", "repart"
BROUILLON, INCOMPLET, INSTRUCTION, EN_RETARD = "brouillon", "incomplet", "instruction", "en retard"
ACCORDE, REFUSE, RETIRE = "accordé", "refusé", "retiré"


@dataclass(frozen=True)
class Piece:
    code: str
    nom: str
    obligatoire: bool = True


@dataclass(frozen=True)
class Recours:
    code: str
    nom: str
    delai: Delai  # to lodge it, from the notice of the decision
    reponse: Delai | None = None  # after which silence rejects it; None when only a decision ends it
    apres: str | None = None  # appeal that must have been rejected first
    proroge: tuple[str, ...] = ()  # appeals whose time starts again once this one is answered

    def __post_init__(self):
        for champ in ("delai", "reponse"):
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, lire_delai(valeur, champ))
        object.__setattr__(self, "proroge", tuple(self.proroge))


@dataclass(frozen=True)
class Demarche:
    nom: str
    source: str
    delai: Delai  # to answer
    silence: str  # what no answer in time amounts to: acceptation, rejet or aucun
    incomplet: str = REPART  # a request for documents makes the time start again on their arrival, or suspends it
    champs: tuple[Champ, ...] = ()
    pieces: tuple[Piece, ...] = ()
    etapes: tuple[str, ...] = ()  # to go through in this order before deciding
    recours: tuple[Recours, ...] = ()
    recours_sans_mention: Delai | None = None  # time to appeal when the notice did not say how; None for no limit
    droit: Droit | None = None  # what the answers entitle to, by the country's own rules

    def __post_init__(self):
        for champ in ("delai", "recours_sans_mention"):
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, lire_delai(valeur, champ))
        for champ, classe in (("champs", Champ), ("pieces", Piece), ("recours", Recours)):
            lus = tuple(x if isinstance(x, classe) else construire(classe, x, champ) for x in getattr(self, champ))
            if len({x.code for x in lus}) != len(lus):
                raise ValueError(f"{champ}: the same code is used twice")
            object.__setattr__(self, champ, lus)
        object.__setattr__(self, "etapes", tuple(self.etapes))
        if isinstance(self.droit, dict):
            object.__setattr__(self, "droit", construire(Droit, self.droit, "droit"))
        if self.droit:
            self.droit.verifier(self.champs)
        if self.silence not in (ACCEPTATION, REJET, AUCUN):
            raise ValueError(f"unknown effect of silence: {self.silence}")
        if self.incomplet not in (SUSPEND, REPART):
            raise ValueError(f"unknown effect of a missing document: {self.incomplet}")
        if not (self.delai.jours or self.delai.mois):
            raise ValueError("a procedure needs a time to answer")
        codes = {r.code for r in self.recours}
        for r in self.recours:
            if manquants := ({r.apres} - {None} | set(r.proroge)) - codes:
                raise ValueError(f"appeal {r.code}: unknown appeal {', '.join(sorted(manquants))}")


def lire_demarche(chemin: Path) -> Demarche:
    return construire(Demarche, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Etat:
    statut: str
    limite: date | None = None  # last day to answer, while an answer is awaited
    depuis: date | None = None  # day of the decision
    implicite: bool = False  # the decision comes from silence
    manquantes: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Demande:
    """Documents asked for on a day, to be received by another."""

    jour: date
    limite: date
    pieces: frozenset[str]


@dataclass
class Dossier:
    demarche: Demarche
    institution: str  # "<country>/<code>"
    demandeur: str
    calendrier: Calendrier = CALENDRIER_ORDINAIRE
    evenements: list[dict] = field(default_factory=list)

    def _noter(self, jour: date, genre: str, **contenu) -> None:
        if self.evenements and jour < self.evenements[-1]["jour"]:
            raise Irregularite("Un événement ne peut pas être daté avant le précédent")
        self.evenements.append({"jour": jour, "genre": genre} | contenu)

    def _tous(self, genre: str) -> list[dict]:
        return [e for e in self.evenements if e["genre"] == genre]

    def _premier(self, genre: str) -> dict | None:
        return next(iter(self._tous(genre)), None)

    # --- The applicant

    def deposer(self, jour: date, reponses: Mapping[str, object], pieces: Sequence[str] = ()) -> Etat:
        """Lodge the request. A badly filled form is refused with every error at once; a missing document is not."""
        if self._premier("dépôt"):
            raise Irregularite("Ce dossier est déjà déposé")
        if fautes := erreurs(self.demarche.champs, reponses):
            raise Irregularite(". ".join(fautes))
        self._connues(pieces)
        if droit := self.demarche.droit:
            if droit.au and reponses[droit.au] < jour:
                raise Irregularite("Le droit ne peut pas commencer avant la demande")
            with suppress(HorsRegles):  # answers that contradict each other are refused now, not later
                examiner(droit, reponses, jour)
        self._noter(jour, "dépôt", reponses=dict(reponses), pieces=sorted(set(pieces)))
        return self.etat(jour)

    def fournir(self, jour: date, *pieces: str) -> Etat:
        self._en_cours(jour)
        self._connues(pieces)
        self._noter(jour, "pièces reçues", pieces=sorted(set(pieces)))
        return self.etat(jour)

    def retirer(self, jour: date) -> Etat:
        self._en_cours(jour)
        self._noter(jour, "retrait")
        return self.etat(jour)

    # --- The institution

    def demander(self, jour: date, limite: date, *pieces: str) -> Etat:
        """Ask for missing documents, with a day to send them by."""
        self._en_cours(jour)
        self._connues(pieces)
        if not pieces or limite <= jour:
            raise Irregularite("Une demande de pièces dit lesquelles, et laisse du temps pour les envoyer")
        if deja := set(pieces) & self._recues():
            raise Irregularite(f"Pièces déjà reçues : {', '.join(sorted(deja))}")
        self._noter(jour, "pièces demandées", pieces=sorted(set(pieces)), limite=limite)
        return self.etat(jour)

    def franchir(self, jour: date, etape: str, avis: str = "") -> None:
        self._en_cours(jour)
        faites = [e["etape"] for e in self._tous("étape")]
        attendue = next((e for e in self.demarche.etapes if e not in faites), None)
        if etape != attendue:
            raise Irregularite(f"L'étape attendue est « {attendue} »" if attendue else "Toutes les étapes sont franchies")
        self._noter(jour, "étape", etape=etape, avis=avis)

    def examiner(self) -> Examen | None:
        """What the rules in force on the day of the request give for its answers. None if the procedure has no such rules."""
        depot = self._premier("dépôt")
        if depot is None:
            raise Irregularite("Ce dossier n'est pas encore déposé")
        return self.demarche.droit and examiner(self.demarche.droit, depot["reponses"], depot["jour"])

    def decider(
        self, jour: date, sens: str, motif: str, auteur: str, mention_recours: bool = True, montant: float | None = None
    ) -> Etat:
        """Answer the request. `jour` is the day the applicant is told, from which the time to appeal runs.

        `montant` is what is granted, the calculated amount if left out. The calculation is kept with the decision.
        """
        if sens not in (ACCORD, REFUS):
            raise ValueError(f"unknown decision {sens}")
        etat = self.etat(jour)
        if etat.statut == BROUILLON:
            raise Irregularite("Ce dossier n'est pas encore déposé")
        if etat.implicite and etat.statut == ACCORDE:
            raise Irregularite(
                f"Le silence vaut acceptation depuis le {etat.depuis:%d/%m/%Y} : décider à présent reviendrait à retirer cet accord"
            )
        if etat.statut in (ACCORDE, REFUSE, RETIRE) and not etat.implicite:
            raise Irregularite(f"Ce dossier est déjà {etat.statut}")
        faites = [e["etape"] for e in self._tous("étape")]
        if reste := [e for e in self.demarche.etapes if e not in faites]:
            raise Irregularite(f"Étapes à franchir avant de décider : {', '.join(reste)}")
        if sens == ACCORD and etat.manquantes:
            raise Irregularite(f"Pièces manquantes : {', '.join(etat.manquantes)}")
        if not auteur.strip() or (sens == REFUS and not motif.strip()):
            raise Irregularite("Une décision porte le nom de son auteur, et un refus dit pourquoi")
        suite = self._comparer(sens, motif, montant)
        self._noter(jour, "décision", sens=sens, motif=motif, auteur=auteur, mention_recours=mention_recours, **suite)
        return self.etat(jour)

    def _comparer(self, sens: str, motif: str, montant: float | None) -> dict:
        """What to keep of the calculation beside a decision. One that departs from it, or does without, says why."""
        if self.demarche.droit is None:
            return {} if montant is None else {"montant": montant}
        try:
            examen = self.examiner()
        except HorsRegles as e:
            examen, impossible = None, str(e)
        if sens == REFUS:
            montant = 0.0
        elif montant is None:
            montant = examen.montant if examen else 0.0
        if sens == ACCORD and montant <= 0:
            raise Irregularite("Un accord porte un montant")
        ecart = examen is None or (sens == ACCORD) != examen.ouvert or abs(montant - examen.montant) >= 0.005
        if ecart and not motif.strip():
            raise Irregularite("Cette décision s'écarte du calcul, ou s'en passe : dire pourquoi")
        return {"montant": montant, "ecart": ecart} | ({"examen": asdict(examen)} if examen else {"sans_calcul": impossible})

    # --- Where it stands

    def _connues(self, pieces: Sequence[str]) -> None:
        if inconnues := set(pieces) - {p.code for p in self.demarche.pieces}:
            raise Irregularite(f"Pièces que la démarche ne prévoit pas : {', '.join(sorted(inconnues))}")

    def _en_cours(self, jour: date) -> None:
        if (statut := self.etat(jour).statut) not in (INCOMPLET, INSTRUCTION, EN_RETARD):
            raise Irregularite(f"Ce dossier n'est pas en cours d'instruction : {statut}")

    def _recues(self, jour: date | None = None) -> set[str]:
        return {
            p
            for e in self.evenements
            if e["genre"] in ("dépôt", "pièces reçues") and (jour is None or e["jour"] <= jour)
            for p in e["pieces"]
        }

    def _recue_le(self, piece: str) -> date | None:
        return next(
            (e["jour"] for e in self.evenements if e["genre"] in ("dépôt", "pièces reçues") and piece in e["pieces"]), None
        )

    def _limite(self, jour: date) -> date | None:
        """The last day to answer as seen on `jour`, or None while documents that hold the time back are awaited."""
        depart, pause = self._premier("dépôt")["jour"], 0
        demandes = [_Demande(e["jour"], e["limite"], frozenset(e["pieces"])) for e in self._tous("pièces demandées")]
        fin_pause = date.min
        for d in demandes:
            # A request made once the time is over does not bring it back.
            if d.jour > jour or d.jour > self.demarche.delai.fin(depart, self.calendrier, pause):
                continue
            recues = [self._recue_le(p) for p in d.pieces]
            complete = None if None in recues or max(recues) > jour else max(recues)
            if self.demarche.incomplet == REPART:
                if complete is None:
                    return None
                depart = max(depart, complete)
            else:
                # Suspended from the request to the documents, or to the day they were due if they do not come.
                fin = min(complete or d.limite, d.limite)
                debut = max(d.jour, fin_pause)  # two requests at once suspend the time only once
                pause += max(0, (fin - debut).days)
                fin_pause = max(fin_pause, fin)
        return self.demarche.delai.fin(depart, self.calendrier, pause)

    def etat(self, jour: date) -> Etat:
        """The state at the end of a day. The last day to answer is still a day to answer: silence counts from the next."""
        depot = self._premier("dépôt")
        if depot is None or depot["jour"] > jour:
            return Etat(BROUILLON)
        if (d := self._premier("décision")) and d["jour"] <= jour:
            return Etat(ACCORDE if d["sens"] == ACCORD else REFUSE, depuis=d["jour"])
        retrait = self._premier("retrait")
        if retrait and retrait["jour"] <= jour:
            return Etat(RETIRE, depuis=retrait["jour"])
        recues = self._recues(jour)
        manquantes = tuple(p.code for p in self.demarche.pieces if p.obligatoire and p.code not in recues)
        limite = self._limite(jour)
        if limite is not None and jour > limite:
            if self.demarche.silence == AUCUN:
                return Etat(EN_RETARD, limite, manquantes=manquantes)
            statut = ACCORDE if self.demarche.silence == ACCEPTATION else REFUSE
            return Etat(statut, depuis=limite + timedelta(days=1), implicite=True, manquantes=manquantes)
        return Etat(INCOMPLET if manquantes else INSTRUCTION, limite, manquantes=manquantes)

    # --- Appeals

    def _recours(self, code: str) -> Recours:
        trouve = next((r for r in self.demarche.recours if r.code == code), None)
        if trouve is None:
            raise Irregularite(f"Recours que la démarche ne prévoit pas : {code}")
        return trouve

    def _reponse(self, code: str, jour: date) -> dict | None:
        """The answer to an appeal, silence included: its day and whether it succeeded."""
        depot = next((e for e in self._tous("recours") if e["code"] == code and e["jour"] <= jour), None)
        if depot is None:
            return None
        for e in self._tous("réponse au recours"):
            if e["code"] == code and e["jour"] <= jour:
                return {"jour": e["jour"], "succes": e["succes"]}
        delai = self._recours(code).reponse
        if delai and jour > (fin := delai.fin(depot["jour"], self.calendrier)):
            return {"jour": fin + timedelta(days=1), "succes": False}
        return None

    def recours_jusquau(self, code: str, jour: date) -> date | None:
        """The last day to lodge an appeal, as seen on `jour`. None when no limit runs against the applicant."""
        r, etat = self._recours(code), self.etat(jour)
        if etat.statut != REFUSE:
            raise Irregularite("Un recours se forme contre un refus")
        depart = etat.depuis
        decision = self._premier("décision")
        delai = r.delai if etat.implicite or decision["mention_recours"] else self.demarche.recours_sans_mention
        if delai is None:
            return None
        if r.apres:
            reponse = self._reponse(r.apres, jour)
            if reponse is None:
                raise Irregularite(f"Il faut d'abord la réponse à un autre recours : {self._recours(r.apres).nom}")
            depart = reponse["jour"]
        for autre in self.demarche.recours:
            if code in autre.proroge and any(e["code"] == autre.code for e in self._tous("recours") if e["jour"] <= jour):
                reponse = self._reponse(autre.code, jour)
                if reponse is None:
                    return None  # still being examined: the time has not started again
                depart = max(depart, reponse["jour"])
        return delai.fin(depart, self.calendrier)

    def former_recours(self, jour: date, code: str, motif: str) -> None:
        limite = self.recours_jusquau(code, jour)
        if any(e["code"] == code for e in self._tous("recours")):
            raise Irregularite("Ce recours a déjà été formé")
        if limite is not None and jour > limite:
            raise Irregularite(f"Le délai de ce recours a pris fin le {limite:%d/%m/%Y}")
        self._noter(jour, "recours", code=code, motif=motif)

    def repondre_recours(self, jour: date, code: str, succes: bool, motif: str) -> None:
        if not any(e["code"] == code for e in self._tous("recours")):
            raise Irregularite("Ce recours n'a pas été formé")
        if any(e["code"] == code for e in self._tous("réponse au recours")):
            raise Irregularite("Ce recours a déjà reçu une réponse")
        self._noter(jour, "réponse au recours", code=code, succes=succes, motif=motif)

    def issue(self, jour: date) -> str:
        """The state once appeals are taken into account: an appeal that succeeds undoes the refusal."""
        gagne = any((x := self._reponse(r.code, jour)) and x["succes"] for r in self.demarche.recours)
        return "refus annulé" if gagne else self.etat(jour).statut
