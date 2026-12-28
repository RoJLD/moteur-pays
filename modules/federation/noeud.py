"""One institution of a federation, on its own machine, with its registers, its log and its key.

It asks another for what an open request needs, or answers. Nothing goes through a middle point. Whoever asks checks its own
agent and its own request, then signs what it states. Whoever keeps the data checks the signature, that the sender is still a
member, and that its own copy of the rules allows the reading. Both write the line in their logs before anyone sees a value.

The holder cannot see the other's request: it trusts a signed statement, which an inspection can later hold against its author.
"""

import json
import secrets
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from threading import RLock

from modules.deliberation.textes import empreinte
from modules.demarches.dossier import Demarche, Dossier
from modules.echanges.echanges import (
    LECTURE,
    PERSONNE,
    REFUS,
    Institution,
    Reponse,
    en_mots,
    raison,
    repondre,
    trouver,
)
from modules.echanges.regles import Lecture, ReglesEchanges
from modules.federation.annuaire import Annuaire, ReglesFederation, approuver, octets
from modules.federation.signature import publique, signer, valable
from modules.reglement import Irregularite

LIRE, RELEVE, LISTE = "lire", "relevé", "liste"
DEMANDE, REPONSE = b"demande\n", b"reponse\n"

Transport = Callable[[str, bytes], bytes]  # address and message to the answer; OSError when nobody answers


class Injoignable(Irregularite):
    """The other institution does not answer. The request can go on by hand."""


def regle_commune(x: Lecture) -> str:
    """Fingerprint of a reading: both sides must have published the same one."""
    return empreinte(json.loads(json.dumps(asdict(x), default=str)))


def _coder(valeurs: Mapping[str, object]) -> dict:
    return {k: {"date": v.isoformat()} if isinstance(v, date) else v for k, v in valeurs.items()}


def _decoder(valeurs: Mapping[str, object]) -> dict:
    return {k: date.fromisoformat(v["date"]) if isinstance(v, dict) else v for k, v in valeurs.items()}


@dataclass
class Noeud:
    institution: Institution
    echanges: ReglesEchanges
    regles: ReglesFederation
    annuaire: Annuaire
    cle: bytes  # private: it never leaves the machine
    transport: Transport
    maintenant: Callable[[], datetime] = lambda: datetime.now(UTC)
    garder: Callable[[], None] = lambda: None  # saves the log, called before any value goes out or is shown
    rejets: Counter = field(default_factory=Counter)  # messages from nobody we know: counted, never logged one by one
    tetes: dict[str, str] = field(default_factory=dict)  # the last fingerprint each member gave of its own log

    def __post_init__(self):
        self._verrou = RLock()
        self._vues: dict[str, datetime] = {}  # messages already used, while they are still valid
        self.echanges.verifier(self.code, self.institution.registres.regles)

    @property
    def code(self) -> str:
        return self.institution.code

    def approuver(self, evenement: dict) -> None:
        """Sign an event of the list of members. A person decides this, never the machine."""
        approuver(evenement, self.code, lambda m: signer(self.cle, m))

    # --- Asking

    def lire(self, type_: str, agent: str, dossier: Dossier | None = None, **options) -> Reponse:
        """As `Echanges.lire`, but the holder is elsewhere. `identite`, `urgence`, `annonce` mean the same."""
        return self._lire(type_, agent, dossier, **options)

    def preremplir(self, type_: str, demarche: Demarche, identite: Mapping[str, object]) -> Reponse:
        """The person starts a request, and the form is filled in. The caller has made sure they are who they say."""
        x = self.echanges.lectures.get(type_)
        if x is None or not x.formulaire:
            raise Irregularite("Aucune règle ne prévoit de remplir ce formulaire")
        lue = self._lire(type_, PERSONNE, identite=identite, demarche=demarche)
        return Reponse(lue.code, {f: lue.valeurs[c] for f, c in x.formulaire.items() if c in lue.valeurs})

    def _lire(
        self,
        type_: str,
        agent: str,
        dossier: Dossier | None = None,
        identite: Mapping[str, object] | None = None,
        urgence: str = "",
        annonce: Mapping[str, object] | None = None,
        demarche: Demarche | None = None,
    ) -> Reponse:
        x, jour = self.echanges.lectures.get(type_), self.maintenant().date()
        if x is None or x.demandeur != self.code:
            raise Irregularite("Aucune règle ne prévoit cette lecture")
        code, sujet = f"lecture-{secrets.token_hex(16)}", dossier.demandeur if dossier else PERSONNE if demarche else ""
        try:
            pourquoi = raison(jour, x, self.institution, agent, dossier, urgence, demarche)
            if dossier:
                identite = next(e for e in dossier.evenements if e["genre"] == "dépôt")["reponses"]
            corps = {
                "code": code,
                "type": type_,
                "regle": regle_commune(x),
                "agent": agent,
                "pourquoi": pourquoi,
                "urgence": bool(urgence and not dossier),
                "traits": _coder({k: (identite or {}).get(v) for k, v in x.identite.items()}),
                "annonce": _coder(annonce or {}),
            }
            r = self._demander(x.detenteur, LIRE, corps)
        except Irregularite as e:
            self._noter(REFUS, code, agent, x, type_, sujet, motif=str(e))
            raise
        trace = {"champs": r["champs"], "pourquoi": pourquoi, "urgence": corps["urgence"]}
        self._noter(LECTURE, code, agent, x, type_, sujet, **trace)
        return Reponse(code, _decoder(r["valeurs"]), r["oui"])

    def _demander(self, a: str, genre: str, corps: dict) -> dict:
        membre = self.annuaire.membre(a)
        message = {"de": self.code, "a": a, "genre": genre, "instant": self.maintenant().isoformat(), "corps": corps}
        message["unique"] = secrets.token_hex(16)
        envoi = self._sceller(DEMANDE, message)
        try:
            recu = self.transport(membre.adresse, envoi)
        except OSError as e:
            raise Injoignable(f"{membre.nom} ne répond pas : réessayer plus tard, ou demander une pièce à la personne") from e
        r = self._ouvrir(REPONSE, recu, membre.cle)
        # The answer carries the request it answers: an old answer cannot be passed off as this one.
        if r is None or r.get("de") != a or r.get("demande") != empreinte(message):
            raise Irregularite(f"La réponse reçue ne vient pas de {membre.nom} : ne pas s'en servir, et prévenir")
        if "refus" in r:
            raise Irregularite(r["refus"])
        self.tetes[a] = r["tete"]
        return r["corps"]

    # --- Answering

    def recevoir(self, octets_recus: bytes) -> bytes | None:
        """The signed answer to a message. None when nothing proves that a member sent it: it then deserves no answer."""
        with self._verrou:
            message = self._authentifier(octets_recus)
            if message is None:
                return None
            r = {"de": self.code, "demande": empreinte(message)}
            try:
                r["corps"] = {LIRE: self._servir, RELEVE: self._relever, LISTE: self._lister}[message["genre"]](message)
            except Irregularite as e:
                r["refus"] = str(e)
            r["tete"] = self.institution.journal.tete
            return self._sceller(REPONSE, r)

    def _authentifier(self, octets_recus: bytes) -> dict | None:
        if len(octets_recus) > self.regles.taille_max:
            return self._rejeter("trop long")
        try:
            de = json.loads(octets_recus)["message"]["de"]
            membre = self.annuaire.membres.get(de)
        except (ValueError, KeyError, TypeError, RecursionError):
            return self._rejeter("illisible")
        if membre is None:
            return self._rejeter("inconnu")
        message = self._ouvrir(DEMANDE, octets_recus, membre.cle)
        if message is None:
            return self._rejeter("mal signé")
        try:
            forme = set(message) == {"de", "a", "genre", "instant", "corps", "unique"} and isinstance(message["corps"], dict)
            ecart = abs((self.maintenant() - datetime.fromisoformat(message["instant"])).total_seconds())
            forme = forme and message["genre"] in (LIRE, RELEVE, LISTE) and isinstance(message["unique"], str)
        except (KeyError, TypeError, ValueError):
            forme = False
        if not forme:
            return self._rejeter("illisible")
        if message["a"] != self.code:
            return self._rejeter("destiné à un autre")
        if ecart > self.regles.validite:
            return self._rejeter("périmé")
        ici = self.maintenant()
        # Twice the time allowed, as the sender's clock may be ahead.
        self._vues = {k: v for k, v in self._vues.items() if (ici - v).total_seconds() <= 2 * self.regles.validite}
        if (cle := f"{de}|{message['unique']}") in self._vues:
            return self._rejeter("déjà reçu")
        self._vues[cle] = ici
        return message

    def _rejeter(self, motif: str) -> None:
        self.rejets[motif] += 1

    def _servir(self, message: dict) -> dict:
        c, de, jour = message["corps"], message["de"], self.maintenant().date()
        try:
            code, type_, agent, pourquoi, urgence = (c[k] for k in ("code", "type", "agent", "pourquoi", "urgence"))
            traits, annonce, regle = _decoder(c["traits"]), _decoder(c["annonce"]), c["regle"]
            bien_formee = all(isinstance(v, str) and v.strip() for v in (code, type_, agent, pourquoi)) and type(urgence) is bool
        except (KeyError, TypeError, ValueError, AttributeError):
            bien_formee = False
        if not bien_formee or not code.startswith("lecture-"):
            raise Irregularite("Cette demande est mal formée")
        journal, x, fiche = self.institution.journal, self.echanges.lectures.get(type_), ""
        if any(e["code"] == code for e in journal.journal):  # even after a restart, which forgets the messages seen
            raise Irregularite("Cette demande a déjà servi")
        # Not provided for, or not for them: the reading is unknown here, and the refusal says no more.
        if x is None or (x.detenteur, x.demandeur) != (self.code, de):
            raise Irregularite("Aucune règle ne prévoit cette lecture")
        try:
            if regle != regle_commune(x):
                raise Irregularite("Les deux institutions n'ont pas la même règle pour cette lecture : comparer leurs versions")
            if urgence and not x.urgence:
                raise Irregularite("Cette lecture n'est pas permise en urgence")
            if set(traits) != set(x.identite):
                raise Irregularite("Il manque de quoi trouver la personne")
            fiche = trouver(jour, x, self.institution.registres, traits)
            r = repondre(jour, x, self.institution.registres, fiche, code, annonce)
        except Irregularite as e:
            self._noter(REFUS, code, agent, x, type_, fiche, motif=str(e))
            raise
        champs = en_mots(x, self.institution.registres)
        self._noter(LECTURE, code, agent, x, type_, fiche, champs=champs, pourquoi=pourquoi, urgence=urgence)
        return {"valeurs": _coder(r.valeurs), "oui": r.oui, "champs": champs}

    def _noter(self, genre: str, code: str, agent: str, x: Lecture, type_: str, personne: str, **suite) -> None:
        with self._verrou:
            commun = {"type": type_, "par": x.demandeur, "chez": x.detenteur}
            self.institution.journal._noter(self.maintenant().date(), genre, code, agent, personne=personne, **commun, **suite)
            self.garder()

    # --- Watching each other

    def _communes(self, autre: str) -> list[str]:
        """Codes of the readings between the two. They say nothing about anyone."""
        lignes = self.institution.journal._lignes(LECTURE, REFUS)
        return [e["code"] for e, c in lignes if {c["par"], c["chez"]} == {self.code, autre}]

    def _relever(self, message: dict) -> dict:
        connues = {e["code"] for e in self.institution.journal.journal}
        siennes = message["corps"].get("codes")
        if not isinstance(siennes, list) or not all(isinstance(x, str) for x in siennes):
            raise Irregularite("Cette demande est mal formée")
        return {"codes": self._communes(message["de"]), "absentes": [x for x in siennes if x not in connues]}

    def comparer(self, autre: str) -> list[str]:
        """Readings that only one of the two logs holds. A reading lost on the way is in both, as refused by whoever asked."""
        miennes = self._communes(autre)
        r = self._demander(autre, RELEVE, {"codes": miennes})
        connues = {e["code"] for e in self.institution.journal.journal}
        tous = [f"{x} : absente du journal de {autre}" for x in r["absentes"]]
        return tous + [f"{x} : absente du journal de {self.code}" for x in r["codes"] if x not in connues]

    def _lister(self, message: dict) -> dict:
        return {"evenements": self.annuaire.evenements}

    def actualiser(self, aupres: str) -> int:
        """Bring one's list of members up to date from any other member. Returns how many events were new."""
        return self.annuaire.suivre(self._demander(aupres, LISTE, {})["evenements"])

    # --- Envelopes

    def _sceller(self, usage: bytes, message: dict) -> bytes:
        if publique(self.cle).hex() != self.annuaire.membre(self.code).cle:
            raise Irregularite("Notre clé n'est plus celle de la liste des membres")
        return octets({"message": message, "signature": signer(self.cle, usage + octets(message)).hex()})

    @staticmethod
    def _ouvrir(usage: bytes, recu: bytes, cle: str) -> dict | None:
        try:
            e = json.loads(recu)
            message, signature = e["message"], bytes.fromhex(e["signature"])
            bonne = isinstance(message, dict) and valable(bytes.fromhex(cle), usage + octets(message), signature)
        except (ValueError, KeyError, TypeError, RecursionError):
            return None
        return message if bonne else None
