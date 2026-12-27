"""The AIs a group offers its members. The group's settings say which, each person picks among them, and the rules keep the last word:
a private text never goes to a service outside, whatever the person prefers.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from modules.assistants.acces import EXTERIEUR, LIEUX, LOCAL, PUBLIC, ReglesAssistants
from modules.assistants.modeles import CLAUDE, OLLAMA, Claude, Local
from modules.reglement import Irregularite, construire


@dataclass(frozen=True)
class Offre:
    """One AI, as plain settings. No key here: Claude's stays in the environment of the machine that runs the app."""

    code: str
    nom: str
    lieu: str  # exterieur for Claude, local for a model that Ollama runs
    modele: str = ""  # left out for Claude, the usual one
    adresse: str = ""  # of a local model; left out, this machine

    def __post_init__(self):
        for champ in ("code", "nom", "lieu", "modele", "adresse"):
            if not isinstance(getattr(self, champ), str):
                raise TypeError(f"`{champ}` is a text")
        if not self.code or not self.nom.strip():
            raise ValueError("an AI needs `code` and `nom`")
        if self.lieu not in LIEUX:
            raise ValueError(f"{self.code}: unknown place {self.lieu}, choose among {', '.join(LIEUX)}")
        if self.lieu == LOCAL and not self.modele:
            raise ValueError(f"{self.code}: a local AI needs `modele`")
        if self.lieu == EXTERIEUR and self.adresse:
            raise ValueError(f"{self.code}: `adresse` is for a local AI")

    def lit(self, regles: ReglesAssistants, natures: Iterable[str]) -> bool:
        """Whether the rules let it read all of these."""
        return set(natures) <= set(getattr(regles, self.lieu))

    def ouvrir(self, regles: ReglesAssistants) -> Claude | Local:
        """The model, checked: a local one must answer, and really be local."""
        m = Local(self.modele, self.adresse or OLLAMA) if self.lieu == LOCAL else Claude(self.modele or CLAUDE)
        m.verifier(regles)
        return m


def lire_offres(valeurs: Iterable[dict]) -> tuple[Offre, ...]:
    offres = tuple(construire(Offre, x, "assistants") for x in valeurs)
    if len({x.code for x in offres}) != len(offres):
        raise ValueError("assistants: the same code is used twice")
    return offres


def proposees(regles: ReglesAssistants, offres: Sequence[Offre], natures: Iterable[str] = (PUBLIC,)) -> tuple[Offre, ...]:
    """Those a person may pick for a task that reads texts of these natures. What someone tells about themselves is `personnel`."""
    natures = set(natures)
    return tuple(x for x in offres if x.lit(regles, natures))


def retenir(
    regles: ReglesAssistants, offres: Sequence[Offre], natures: Iterable[str] = (PUBLIC,), preference: str | None = None
) -> Offre:
    """The one the person prefers if it may read these texts, else a local one. Nothing goes outside unless the person chose so."""
    permises = proposees(regles, offres, natures)
    if choisie := next((x for x in permises if x.code == preference), None):
        return choisie
    if locale := next((x for x in permises if x.lieu == LOCAL), None):
        return locale
    if permises:
        raise Irregularite("Choisissez d'abord une IA : celles de ce groupe tournent sur un service extérieur")
    if offres:
        raise Irregularite("Ces données sont privées, et ce groupe ne propose aucune IA locale pour les lire")
    raise Irregularite("Ce groupe ne propose aucune IA")
