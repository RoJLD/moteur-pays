"""The payments of a benefit that was granted: what is due each month, new answers, and what must be given back.

They follow a request, so they are kept with it, sealed and erased the same way. The app moves no money: it says what is due, and
keeps what someone says was paid. The rules and the arithmetic are in `modules/versements`.
"""

import copy
from datetime import date
from functools import cache

from modules.demarches.dossier import Dossier
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite
from modules.versements.suivi import ReglesVersement, Suivi, lire_versement

VERSEMENTS = RACINE / "regles" / "versements"


@cache
def versements_possibles() -> dict[str, str]:
    """For each procedure that leads to payments, the text of the rules that follow it."""
    return {lire_versement(f).demarche: f.read_text(encoding="utf-8") for f in sorted(VERSEMENTS.glob("*.toml"))}


class ActionsVersements:
    def suivi(self, code: str, d: Dossier) -> Suivi | None:
        """The payments of a request this person was already allowed to see. None when nothing is to be paid."""
        regles: ReglesVersement | None = self.etat.versements.get(self.m.demande(code)["version"])
        if regles is None or d.demarche.droit is None:
            return None
        try:
            s = Suivi(regles, d)
        except Irregularite:  # not granted
            return None
        s.evenements = self._evenements_de(code, "versement")
        return s

    def _suivre(self, code: str, d: Dossier) -> Suivi:
        if (s := self.suivi(code, d)) is None:
            raise Irregularite("Cette demande ne donne lieu à aucun versement")
        return s

    def _ecrire_suivi(self, qui: str, code: str, s: Suivi, action) -> None:
        with self.m.ecriture():
            rang = len(s.evenements)
            action(s)
            self._sceller(qui, code, "versement", s.evenements[rang:])

    # --- What is to be paid

    def a_verser(self, s: Suivi) -> list[dict]:
        """The payments whose day has come, worked out without keeping them."""
        essai = copy.copy(s)
        essai.evenements = list(s.evenements)
        return essai.payer(self.m.aujourdhui())

    def prochain_versement(self, s: Suivi) -> tuple[date, date, float] | None:
        """The next month to come: its day, the month, and what is due for it."""
        mois = s._prochain()
        du = s.du(mois)
        return (s.paiement_du(mois), mois, du) if du else None

    def noter_versements(self, qui: str, code: str) -> None:
        s, jour = self._suivre(code, self._instruire(qui, code)), self.m.aujourdhui()
        if not self.a_verser(s):
            raise Irregularite("Aucun versement n'est dû aujourd'hui")
        self._ecrire_suivi(qui, code, s, lambda s: s.payer(jour))

    # --- What changes

    def declarer_changement(self, qui: str, code: str, reponses: dict, depuis: date | None) -> None:
        s, jour = self._suivre(code, self._la_sienne(qui, code)), self.m.aujourdhui()
        if depuis is None:
            raise Irregularite("Dites depuis quand ces réponses sont vraies")
        if depuis > jour:
            raise Irregularite("Un changement se déclare une fois arrivé")
        reponses = {k: v for k, v in reponses.items() if v not in (None, "", [])}
        self._ecrire_suivi(qui, code, s, lambda s: s.declarer(jour, reponses, depuis))

    def arreter_versements(self, qui: str, code: str, mois: date | None, motif: str) -> None:
        d = self.demande(qui, code)
        if d.demandeur != qui:
            d = self._instruire(qui, code)
        s, jour, motif = self._suivre(code, d), self.m.aujourdhui(), self._propos(motif, True)
        if mois is None:
            raise Irregularite("Dites à partir de quel mois")
        self._ecrire_suivi(qui, code, s, lambda s: s.arreter(jour, mois, motif))

    # --- What must be given back

    def contester_trop_percu(self, qui: str, code: str, dette: str, motif: str) -> None:
        s, jour, motif = self._suivre(code, self._la_sienne(qui, code)), self.m.aujourdhui(), self._propos(motif, True)
        if not s.reste(dette):
            raise Irregularite("Il n'y a plus rien à rendre")
        self._ecrire_suivi(qui, code, s, lambda s: s.contester(jour, dette, motif))

    def traiter_trop_percu(self, qui: str, code: str, dette: str, geste: str, montant: float, motif: str) -> None:
        """`geste`: answer a contestation, waive, note money given back, or agree on what is held back each month."""
        s, jour, par = self._suivre(code, self._instruire(qui, code)), self.m.aujourdhui(), self._par or qui
        motif = self._propos(motif, geste in ("repondre", "remettre"))
        gestes = {
            "repondre": lambda s: s.repondre(jour, dette, montant, motif, par),
            "remettre": lambda s: s.remettre(jour, dette, montant, motif, par),
            "rembourser": lambda s: s.rembourser(jour, dette, montant),
            "convenir": lambda s: s.convenir(jour, montant, par),
        }
        if geste not in gestes:
            raise Irregularite("Choisissez ce que vous faites de ce trop-perçu")
        self._ecrire_suivi(qui, code, s, gestes[geste])

    def dettes(self, s: Suivi) -> dict[str, float]:
        return {e["code"]: r for e in s._tous("trop-perçu") if (r := s.reste(e["code"])) > 0}

    def versements_finis(self, s: Suivi) -> bool:
        """Nothing more will be paid, and nothing is left to give back."""
        return not self.dettes(s) and not self.a_verser(s) and (s.du(s._prochain()) == 0.0 and bool(s._fin() or s.regles.duree))
