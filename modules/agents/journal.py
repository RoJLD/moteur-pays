"""A chained journal whose contents can be erased. What it says about people sits apart, under a salted fingerprint.

Same idea as `modules/registres`, for things that are not records: a pay, a leave, a letter received.
"""

import json
import secrets
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import ClassVar

from modules.deliberation.textes import empreinte
from modules.reglement import Irregularite

ORIGINE = "0" * 64
EFFACEMENT = "effacement"
Autorise = Callable[[str, str, date], bool]  # (who, act, day)


class Journal:
    """State is rebuilt from what happened: each kind of event has a method `_a_<kind>(code, content, day)`."""

    GESTES: ClassVar[dict[str, str]] = {}

    def __init__(self, autorise: Autorise | None = None):
        self.autorise = autorise
        self.journal: list[dict] = []
        self.contenus: dict[int, dict] = {}  # rank of the event to what it says; missing once erased

    @property
    def tete(self) -> str:
        return self.journal[-1]["empreinte"] if self.journal else ORIGINE

    def _noter(self, geste: str, genre: str, code: str, jour: date, auteur: str, **contenu) -> None:
        if not auteur.strip():
            raise Irregularite("Une écriture dit qui l'a faite")
        if self.autorise and not self.autorise(auteur, geste, jour):
            raise Irregularite(f"Votre rôle ne le permet pas : {self.GESTES[geste]}")
        if self.journal and jour < date.fromisoformat(self.journal[-1]["jour"]):
            raise Irregularite("Une écriture ne peut pas être datée avant la précédente")
        contenu = json.loads(json.dumps(contenu, ensure_ascii=False, allow_nan=False))  # exactly what a file will give
        scelle = contenu | {"sel": secrets.token_hex(16)}
        corps = {
            "rang": len(self.journal) + 1,
            "jour": jour.isoformat(),
            "genre": genre,
            "code": code,
            "auteur": auteur,
            "scelle": empreinte(scelle),
            "precedente": self.tete,
        }
        self._appliquer(corps, contenu)
        self.journal.append(corps | {"empreinte": empreinte(corps)})
        self.contenus[corps["rang"]] = scelle

    def _appliquer(self, e: dict, contenu: dict) -> None:
        getattr(self, f"_a_{e['genre']}")(e["code"], contenu, date.fromisoformat(e["jour"]))

    def _oublier(self, geste: str, code: str, jour: date, auteur: str) -> None:
        """Erase all that was said under a code. The chain keeps the days and the kinds of event."""
        self._noter(geste, EFFACEMENT, code, jour, auteur)
        for e in self.journal[:-1]:
            if e["code"] == code:
                self.contenus.pop(e["rang"], None)

    def verifier(self, tete: str | None = None) -> list[str]:
        """What shows that the journal was altered. `tete` is the last fingerprint published elsewhere."""
        fautes, precedente = [], ORIGINE
        effaces = {e["code"]: e["rang"] for e in self.journal if e["genre"] == EFFACEMENT}
        for rang, e in enumerate(self.journal, 1):
            corps = {k: v for k, v in e.items() if k != "empreinte"}
            if e.get("rang") != rang or e.get("precedente") != precedente or e.get("empreinte") != empreinte(corps):
                fautes.append(f"Écriture {rang} : elle a été modifiée, ou ne suit pas la précédente")
            contenu = self.contenus.get(rang)
            if contenu is None and rang >= effaces.get(e["code"], 0):
                fautes.append(f"Écriture {rang} : son contenu manque")
            elif contenu is not None and empreinte(contenu) != e.get("scelle"):
                fautes.append(f"Écriture {rang} : son contenu a été modifié")
            precedente = e.get("empreinte")
        if tete is not None and tete not in {ORIGINE, *(e.get("empreinte") for e in self.journal)}:
            fautes.append("L'empreinte publiée ne figure plus dans le journal : la fin a été coupée ou réécrite")
        return fautes

    def ecrire(self, chemin: Path) -> None:
        contenus = {str(k): v for k, v in self.contenus.items()}
        texte = json.dumps({"journal": self.journal, "contenus": contenus}, ensure_ascii=False, indent=1)
        chemin.write_text(texte + "\n", encoding="utf-8", newline="\n")

    def relire(self, chemin: Path) -> None:
        """Fill an empty journal from a file, and refuse one that was altered."""
        if self.journal:
            raise ValueError("a file is read into an empty journal")
        fiche = json.loads(chemin.read_text(encoding="utf-8"))
        self.journal, self.contenus = fiche["journal"], {int(k): v for k, v in fiche["contenus"].items()}
        if fautes := self.verifier():
            raise Irregularite(f"{chemin.name} : {fautes[0]}")
        for e in self.journal:
            if (contenu := self.contenus.get(e["rang"])) is not None:
                self._appliquer(e, {k: v for k, v in contenu.items() if k != "sel"})
