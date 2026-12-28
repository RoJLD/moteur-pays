"""Who belongs to the federation, at which address and with which key: a list that every member keeps, and nobody owns.

It is a chain of events, each signed by those the rules ask for. Whoever receives the list checks it from its first line, so it can
come from any member, even a dishonest one. It holds nothing about people.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from fractions import Fraction
from pathlib import Path

from modules.deliberation.textes import empreinte
from modules.federation.signature import valable
from modules.registres.chaine import ORIGINE
from modules.reglement import Irregularite, atteint, construire, lire_fiche, lire_part

FONDATION, ADMISSION, ADRESSE, CLE, SECOURS, DEPART, EXCLUSION = (
    "fondation", "admission", "adresse", "clé", "clé de secours", "départ", "exclusion",
)  # fmt: skip
CONTENUS = {
    FONDATION: {"nom", "accord", "membres"},
    ADMISSION: {"code", "nom", "adresse", "cle"},
    ADRESSE: {"code", "adresse"},
    CLE: {"code", "cle"},
    SECOURS: {"code", "cle", "motif"},
    DEPART: {"code"},
    EXCLUSION: {"code", "motif"},
}


@dataclass(frozen=True)
class ReglesFederation:
    nom: str
    source: str
    accord: Fraction  # more than this share of the members must sign to let one in, out, or give it a new key
    validite: int  # seconds during which a message can be used
    taille_max: int  # bytes of a message

    def __post_init__(self):
        object.__setattr__(self, "accord", lire_part(self.accord))
        if self.accord == 1 or min(self.validite, self.taille_max) < 1:
            raise ValueError("`accord` is below 1, `validite` and `taille_max` are above 0")


def lire_federation(chemin: Path) -> ReglesFederation:
    return construire(ReglesFederation, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Membre:
    code: str
    nom: str
    adresse: str
    cle: str  # public, in hexadecimal

    def __post_init__(self):
        if not all(isinstance(x, str) and x.strip() for x in (self.code, self.nom, self.adresse, self.cle)):
            raise ValueError("a member has a code, a name, an address and a key")
        if len(self.cle) != 64 or set(self.cle) - set("0123456789abcdef"):
            raise ValueError("a key is 64 characters, from 0 to f")


def octets(contenu: Mapping) -> bytes:
    """The same content always gives the same bytes: that is what gets signed."""
    return json.dumps(contenu, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def a_signer(evenement: Mapping) -> bytes:
    """What each signature covers: everything but the signatures. The prefix keeps it from passing for another kind of message."""
    return b"annuaire\n" + octets({k: v for k, v in evenement.items() if k != "signatures"})


@dataclass
class Annuaire:
    evenements: list[dict] = field(default_factory=list)
    nom: str = ""
    accord: Fraction = Fraction(1, 2)
    membres: dict[str, Membre] = field(default_factory=dict)  # those of today
    anciens: set[str] = field(default_factory=set)  # a code is never given again

    @classmethod
    def relire(cls, evenements: Iterable[Mapping]) -> "Annuaire":
        a = cls()
        for e in evenements:
            a.ajouter(e)
        return a

    @property
    def tete(self) -> str:
        """Two members with the same fingerprint hold the same list."""
        return empreinte(self.evenements[-1]) if self.evenements else ORIGINE

    def membre(self, code: str) -> Membre:
        if code not in self.membres:
            raise Irregularite(f"Cette institution n'est pas membre : {code}")
        return self.membres[code]

    def proposer(self, jour: date, genre: str, **contenu) -> dict:
        """An event still to be signed. Pass it around, then `ajouter`."""
        e = {
            "rang": len(self.evenements) + 1,
            "jour": jour.isoformat(),
            "genre": genre,
            "contenu": contenu,
            "precedent": self.tete,
            "signatures": {},
        }
        self._essayer(e)
        return e

    def manquantes(self, e: Mapping) -> str:
        """What the event still needs before anyone accepts it, in words. Empty when it is ready."""
        c, message, signatures = e["contenu"], a_signer(e), e["signatures"]

        def signe(qui: str, cle: str) -> bool:
            try:
                return valable(bytes.fromhex(cle), message, bytes.fromhex(signatures.get(qui, "")))
            except ValueError:
                return False

        if e["genre"] == FONDATION:
            absents = [m["code"] for m in c["membres"] if not signe(m["code"], m["cle"])]
            return f"Il manque la signature de {', '.join(absents)}" if absents else ""
        if e["genre"] in (ADMISSION, CLE, SECOURS) and not signe("nouvelle", c["cle"]):
            return "Il manque la signature de la nouvelle clé"
        if e["genre"] in (ADRESSE, CLE, DEPART):
            return "" if signe(c["code"], self.membres[c["code"]].cle) else f"Il manque la signature de {c['code']}"
        votants = [m for m in self.membres.values() if m.code != c["code"]]
        pour = sum(signe(m.code, m.cle) for m in votants)
        if atteint(pour, self.accord, len(votants), strict=True):
            return ""
        return f"{pour} accord{'s' if pour > 1 else ''} sur {len(votants)} : il en faut plus de {self.accord}"

    def ajouter(self, evenement: Mapping) -> None:
        self._essayer(evenement)
        if manque := self.manquantes(evenement):
            raise Irregularite(manque)
        self.__dict__.update(self._apres(evenement))
        self.evenements.append(json.loads(json.dumps(evenement)))

    def suivre(self, suite: Iterable[Mapping]) -> int:
        """Take what another member's list holds on top of this one. Returns how many events were new."""
        n = 0
        for e in suite:
            if isinstance(e, Mapping) and isinstance(e.get("rang"), int) and 0 < e["rang"] <= len(self.evenements):
                if empreinte(e) != empreinte(self.evenements[e["rang"] - 1]):
                    raise Irregularite(
                        f"Deux listes différentes circulent depuis la ligne {e['rang']} : en parler avant d'aller plus loin"
                    )
                continue
            self.ajouter(e)
            n += 1
        return n

    # --- Reading one event

    def _essayer(self, e: Mapping) -> None:
        try:
            forme = set(e) == {"rang", "jour", "genre", "contenu", "precedent", "signatures"}
            forme = forme and set(e["contenu"]) == CONTENUS[e["genre"]] and isinstance(e["signatures"], dict)
            jour = date.fromisoformat(e["jour"])
        except (KeyError, TypeError, ValueError):
            forme = False
        if not forme:
            raise Irregularite("Cette ligne de la liste des membres est illisible")
        if e["rang"] != len(self.evenements) + 1 or e["precedent"] != self.tete:
            raise Irregularite("Cette ligne ne suit pas la dernière de la liste")
        if self.evenements and jour < date.fromisoformat(self.evenements[-1]["jour"]):
            raise Irregularite("Une ligne ne peut pas être datée avant la précédente")
        try:
            self._apres(e)
        except (KeyError, TypeError, ValueError) as x:
            raise Irregularite(str(x)) from x

    def _apres(self, e: Mapping) -> dict:
        """The list once this event holds."""
        c, genre, membres = e["contenu"], e["genre"], dict(self.membres)
        if (genre == FONDATION) != (e["rang"] == 1):
            raise Irregularite("La liste commence par une fondation, et une seule")
        if genre == FONDATION:
            membres = {m["code"]: Membre(**m) for m in c["membres"]}
            accord = lire_part(c["accord"])
            if len(membres) != len(c["membres"]) or len(membres) < 2 or accord == 1 or not c["nom"].strip():
                raise Irregularite("Une fédération a un nom, et au moins deux fondateurs différents")
            self._cles_uniques(membres)
            return {"nom": c["nom"], "accord": accord, "membres": membres}
        if "motif" in c and not c["motif"].strip():
            raise Irregularite("Une exclusion ou une clé de secours dit pourquoi")
        code = c["code"]
        if genre == ADMISSION:
            if code in membres or code in self.anciens:
                raise Irregularite(f"Ce code a déjà servi : {code}")
            membres[code] = Membre(**c)
        elif genre in (DEPART, EXCLUSION):
            self.membre(code)
            del membres[code]
            return {"membres": membres, "anciens": self.anciens | {code}}
        else:
            membres[code] = replace(self.membre(code), **{k: v for k, v in c.items() if k in ("adresse", "cle")})
        self._cles_uniques(membres)
        return {"membres": membres}

    @staticmethod
    def _cles_uniques(membres: Mapping[str, Membre]) -> None:
        if len({m.cle for m in membres.values()}) != len(membres):
            raise Irregularite("Deux membres ne partagent pas une clé")


def approuver(evenement: dict, qui: str, signer: Callable[[bytes], bytes]) -> None:
    """Add one's signature: under the member's code, or `nouvelle` to show that one holds a new key."""
    evenement["signatures"][qui] = signer(a_signer(evenement)).hex()
