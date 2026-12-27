"""The journals of the staff, the goods and the like, each a chain of its own whose contents can be erased.

They are kept whole, apart from the chain of events, which only holds the last fingerprint of each: cutting the end of one shows.
"""

import copy
from collections.abc import Iterator
from contextlib import contextmanager

from modules.agents.journal import Journal
from modules.reglement import Irregularite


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

    @contextmanager
    def _journal_ouvert(self, qui: str, nom: str, j: Journal) -> Iterator[Journal]:
        """Write in a journal just read, along with something else. All of it is kept, or none: `j` is not used again after."""
        rang, connus = len(j.journal), set(j.contenus)
        with self.m.ecriture():
            yield j
            if len(j.journal) > rang:
                self.m.garder_journal(nom, j.journal[rang:], j.contenus, connus - set(j.contenus))
                self._noter(qui, "journal.ecrit", journal=nom, rang=len(j.journal), empreinte=j.tete)

    def controler_journaux(self) -> list[str]:
        fautes = []
        for nom, tete in self.etat.tetes.items():
            j = Journal()
            j.journal, j.contenus = self.m.journal(nom)
            if j.verifier() or j.tete != tete:
                fautes.append(f"Le journal « {nom} » a été modifié hors de l'app")
        return fautes
