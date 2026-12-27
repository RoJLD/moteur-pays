"""The journals of the staff, the goods and the like, each a chain of its own whose contents can be erased.

They are kept whole, apart from the chain of events, which only holds the last fingerprint of each: cutting the end of one shows.
"""

import copy
from collections.abc import Iterator
from contextlib import contextmanager

from modules.agents.journal import ORIGINE, Journal
from modules.deliberation.textes import empreinte
from modules.reglement import Irregularite

A_PART = ("echanges.",)  # read back by whoever keeps them: they are erased another way
LIVRES = {"commune.comptes", "commune.actes"}  # whole entries, that nobody may erase


def _livre_intact(entrees: list[dict]) -> bool:
    precedente = ORIGINE
    for rang, e in enumerate(entrees, 1):
        corps = {k: v for k, v in e.items() if k != "empreinte"}
        if e["rang"] != rang or e["precedente"] != precedente or e["empreinte"] != empreinte(corps):
            return False
        precedente = e["empreinte"]
    return True


class EtatJournaux:
    def __init__(self):
        super().__init__()
        self.tetes: dict[str, str] = {}

    def _journal_ecrit(self, c, auteur, jour) -> None:
        self.tetes[c["journal"]] = c["empreinte"]


class ActionsJournaux:
    def _relire_journal(self, nom: str, vide: Journal) -> Journal:
        """Fill an empty journal with what was kept under a name."""
        vide.journal, vide.contenus = self.m.journal(nom)
        fautes = vide.verifier()
        if fautes or (nom in self.etat.tetes and vide.tete != self.etat.tetes[nom]):
            raise Irregularite(f"Le journal « {nom} » a été modifié hors de l'app. {(fautes or ['Sa fin a été coupée'])[0]}")
        for e in vide.journal:
            if (contenu := vide.contenus.get(e["rang"])) is not None:
                vide._appliquer(e, copy.deepcopy({k: v for k, v in contenu.items() if k != "sel"}))
        return vide

    def _relire_livre(self, nom: str) -> list[dict]:
        entrees = self.m.journal(nom)[0]
        if not _livre_intact(entrees) or (entrees[-1]["empreinte"] if entrees else None) != self.etat.tetes.get(nom):
            raise Irregularite(f"Le livre « {nom} » a été modifié hors de l'app")
        return entrees

    def _garder_suite(self, qui: str, nom: str, ecritures: list[dict], rang: int, contenus: dict, oublies: set[int]) -> None:
        """Keep what was written after `rang`, if anything was."""
        if len(ecritures) > rang:
            self.m.garder_journal(nom, ecritures[rang:], contenus, oublies)
            self._noter(qui, "journal.ecrit", journal=nom, rang=len(ecritures), empreinte=ecritures[-1]["empreinte"])

    @contextmanager
    def _journal_ouvert(self, qui: str, nom: str, j: Journal) -> Iterator[Journal]:
        """Write in a journal just read, along with something else. All of it is kept, or none: `j` is not used again after."""
        rang, connus = len(j.journal), set(j.contenus)
        with self.m.ecriture():
            yield j
            self._garder_suite(qui, nom, j.journal, rang, j.contenus, connus - set(j.contenus))

    def controler_journaux(self) -> list[str]:
        fautes = []
        for nom, tete in self.etat.tetes.items():
            if nom.startswith(A_PART):
                continue
            j = Journal()
            j.journal, j.contenus = self.m.journal(nom)
            if j.tete != tete or (not _livre_intact(j.journal) if nom in LIVRES else j.verifier()):
                fautes.append(f"Le journal « {nom} » a été modifié hors de l'app")
        return fautes
