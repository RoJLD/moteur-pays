"""A journal that can prove it was not altered, and yet can forget.

What happened is a chain of events that hold no information, only a sealed fingerprint of it. The information sits apart:
erasing it leaves the chain whole. The seal is salted, or one could find a name by trying them all.
"""

import json
import secrets
from datetime import date
from pathlib import Path

from modules.deliberation.textes import empreinte
from modules.reglement import Irregularite

ORIGINE = "0" * 64
EFFACEMENT = "effacement"


class Chaine:
    """For a class that has `journal`, the events, and `contenus`, their rank to what they say, missing once erased."""

    journal: list[dict]
    contenus: dict[int, dict]

    def _classer(self) -> None:
        self._par_code: dict[str, list[dict]] = {}
        for e in self.journal:
            self._par_code.setdefault(e["code"], []).append(e)

    def _noter(self, jour: date, genre: str, code: str, auteur: str, **contenu) -> None:
        if self.journal and jour < date.fromisoformat(self.journal[-1]["jour"]):
            raise Irregularite("Une écriture ne peut pas être datée avant la précédente")
        if not auteur.strip():
            raise Irregularite("Une écriture dit qui l'a faite")
        rang = len(self.journal) + 1
        contenu = json.loads(json.dumps(contenu, ensure_ascii=False, allow_nan=False)) | {"sel": secrets.token_hex(16)}
        corps = {
            "rang": rang,
            "jour": jour.isoformat(),
            "genre": genre,
            "code": code,
            "auteur": auteur,
            "scelle": empreinte(contenu),
            "precedente": self.tete,
        }
        e = corps | {"empreinte": empreinte(corps)}
        self.journal.append(e)
        self.contenus[rang] = contenu
        self._par_code.setdefault(code, []).append(e)

    def _oublier(self, codes: list[str]) -> None:
        for code in codes:
            for e in self._par_code[code]:
                if e["genre"] != EFFACEMENT:
                    self.contenus.pop(e["rang"], None)

    @property
    def tete(self) -> str:
        """The fingerprint to publish elsewhere: it vouches for the whole register."""
        return self.journal[-1]["empreinte"] if self.journal else ORIGINE

    def verifier(self, tete: str | None = None) -> list[str]:
        """What shows that the registers were altered. `tete` is the last fingerprint published elsewhere."""
        fautes, precedente = [], ORIGINE
        effaces = {c for e in self.journal if e["genre"] == EFFACEMENT for c in self.contenus.get(e["rang"], {}).get("codes", ())}
        for rang, e in enumerate(self.journal, 1):
            corps = {k: v for k, v in e.items() if k != "empreinte"}
            if e.get("rang") != rang or e.get("precedente") != precedente or e.get("empreinte") != empreinte(corps):
                fautes.append(f"Écriture {rang} : elle a été modifiée, ou ne suit pas la précédente")
            contenu, oubliee = self.contenus.get(rang), e["genre"] != EFFACEMENT and e["code"] in effaces
            if contenu is None and not oubliee:
                fautes.append(f"Écriture {rang} : son contenu a disparu sans avoir été effacé dans les règles")
            elif contenu is not None and oubliee:
                fautes.append(f"Écriture {rang} : son contenu devait être effacé")
            elif contenu is not None and empreinte(contenu) != e["scelle"]:
                fautes.append(f"Écriture {rang} : son contenu a été modifié")
            precedente = e.get("empreinte")
        if self.contenus.keys() - {e["rang"] for e in self.journal}:
            fautes.append("Des contenus ne correspondent à aucune écriture")
        if tete is not None and tete != ORIGINE and tete not in {e.get("empreinte") for e in self.journal}:
            fautes.append("L'empreinte publiée ne figure plus dans le journal : la fin a été coupée ou réécrite")
        return fautes

    def ecrire(self, chemin: Path) -> None:
        """Written beside, then swapped in, so that a power cut leaves the old file or the new one."""
        tout = {"journal": self.journal, "contenus": self.contenus}
        provisoire = chemin.with_name(chemin.name + ".nouveau")
        provisoire.write_text(json.dumps(tout, ensure_ascii=False, indent=1), encoding="utf-8")
        provisoire.replace(chemin)
