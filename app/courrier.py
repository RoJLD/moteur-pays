"""Letters between the group and one person: a question, its answer, what the group has to tell someone and nobody else.

They are private, so they stay out of the chain of events: they can be erased, and the chain cannot. Each time someone from the group
opens a person's letters, that person can see it in their own access log.
"""

import secrets
from dataclasses import dataclass

from modules.reglement import Irregularite

CORRESPONDRE = "correspondre"
FILS_MAX = 50  # open at once for one person


@dataclass(frozen=True)
class Message:
    du_groupe: bool
    auteur: str
    instant: str
    texte: str
    lu: bool


@dataclass(frozen=True)
class Fil:
    code: str
    personne: str
    objet: str
    clos: bool
    messages: tuple[Message, ...]

    def a_lire(self, pour_le_groupe: bool) -> bool:
        """Whether something from the other side was not opened yet."""
        return any(not x.lu and x.du_groupe != pour_le_groupe for x in self.messages)


class ActionsCourrier:
    def courrier_prevu(self) -> bool:
        """A group founded before has nobody to read letters."""
        return self.etat.nom is not None and any(CORRESPONDRE in r["droits"] for r in self.etat.droits.roles.values())

    def _fils(self, lignes) -> list[Fil]:
        fils = []
        for x in lignes:
            messages = tuple(
                Message(bool(y["du_groupe"]), y["auteur"], y["instant"], y["texte"], bool(y["lu"]))
                for y in self.m.messages(x["code"])
            )
            fils.append(Fil(x["code"], x["personne"], x["objet"], x["clos_le"] is not None, messages))
        return sorted(fils, key=lambda f: f.messages[-1].instant, reverse=True)

    def fils_de(self, personne: str) -> list[Fil]:
        return self._fils(self.m.fils(personne))

    def fils_du_groupe(self, agent: str) -> list[Fil]:
        """Everyone's letters, except one's own: nobody answers themselves for the group."""
        self._exiger(agent, CORRESPONDRE)
        return [f for f in self._fils(self.m.fils()) if f.personne != agent]

    def fil(self, qui: str, code: str) -> Fil:
        """A thread this person may see. Another one is not even said to exist."""
        fil = next(iter(self._fils(self.m.fils(code=code))), None)
        if fil is None or (fil.personne != qui and not self.peut(qui, CORRESPONDRE)):
            raise Irregularite("Courrier introuvable")
        return fil

    def ouvrir_fil(self, qui: str, code: str) -> Fil:
        """Read it. What the other side wrote is then marked as read."""
        fil = self.fil(qui, code)
        du_groupe = fil.personne != qui
        with self.m.ecriture():
            if du_groupe:
                self.m.tracer("courrier avec le groupe ouvert", fil.personne, self._par or qui)
            self.m.marquer_messages(code, lus_par_le_groupe=du_groupe)
        return fil

    def _objet(self, objet: str) -> str:
        objet = " ".join(objet.split())
        if not objet or len(objet) > 200:
            raise Irregularite("Il faut un objet, 200 caractères au plus")
        return objet

    def ecrire(self, qui: str, objet: str, texte: str, a: str | None = None) -> str:
        """Write to the group, or with `a` write to someone for the group."""
        self._exiger(qui, CORRESPONDRE if a else "lire")
        if not self.courrier_prevu():
            raise Irregularite("Les règles de ce groupe ne prévoient pas de courrier")
        personne = a or qui
        if a is not None and (a == qui or a not in self.m.noms()):
            raise Irregularite("Choisissez une autre personne du groupe")
        if sum(not f["clos_le"] for f in self.m.fils(personne)) >= FILS_MAX:
            raise Irregularite("Trop d'échanges sont ouverts avec cette personne : terminez-en un d'abord")
        objet, texte, code = self._objet(objet), self._propos(texte, True), secrets.token_hex(6)
        with self.m.ecriture():
            self.m.creer_fil(code, personne, objet)
            self.m.ajouter_message(code, a is not None, self._par or qui, texte)
        return code

    def repondre_courrier(self, qui: str, code: str, texte: str) -> None:
        fil = self.fil(qui, code)
        if fil.clos:
            raise Irregularite("Cet échange est terminé. Écrivez un nouveau message")
        self.m.ajouter_message(code, fil.personne != qui, self._par or qui, self._propos(texte, True))

    def terminer_fil(self, qui: str, code: str) -> None:
        """Either side can end it. The time it is kept then starts."""
        if self.fil(qui, code).clos:
            raise Irregularite("Cet échange est déjà terminé")
        self.m.clore_fil(code)

    def courrier_a_lire(self, qui: str) -> int:
        n = sum(f.a_lire(False) for f in self.fils_de(qui))
        return n + (sum(f.a_lire(True) for f in self.fils_du_groupe(qui)) if self.peut(qui, CORRESPONDRE) else 0)
