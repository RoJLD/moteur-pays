"""A shared health record to try out, with invented people only.

Holding real health data takes a certified host, which this app is not. So no group can turn this on: the trial does, its records stay
in memory, and they go when it stops. Who may read which document is invented too. The rules are in `modules/sante/dossier`.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from app.gestes import Geste, verifier_saisie
from modules.dette_publique.scenarios import RACINE
from modules.droits.mandats import ORGANISER
from modules.registres.champs import CHOIX, DATE, OUI_NON, Champ
from modules.reglement import Irregularite
from modules.sante.dossier import Document, DossierSante, Professionnel, ReglesDossier, lire_dossier

REGLES = RACINE / "regles" / "sante" / "exemple-dossier-de-sante.toml"
PROFESSIONS = {"medecin": "Médecin", "infirmier": "Infirmerie", "pharmacien": "Pharmacie"}
TEXTE_MAX = 2000


@dataclass
class Sante:
    regles: ReglesDossier
    professionnels: dict[str, Professionnel]  # account to who they are there
    dossiers: dict[str, DossierSante] = field(default_factory=dict)
    textes: list[str] = field(default_factory=list)  # what the documents say; their address is a rank here

    def dossier(self, compte: str) -> DossierSante:
        return self.dossiers.setdefault(compte, DossierSante(self.regles, compte))

    def texte(self, d: Document) -> str:
        return self.textes[int(d.adresse)]


@dataclass
class Chevet:
    """What a form works on: one record, seen by one person."""

    s: Sante
    noms: dict[str, str]
    patient: str
    qui: str
    jour: date

    @property
    def d(self) -> DossierSante:
        return self.s.dossier(self.patient)

    def pros(self, permis: Callable[[str], bool]) -> dict[str, str]:
        """Name to account. Nobody treats themselves here."""
        return {self.noms[c]: c for c in self.s.professionnels if c != self.patient and c in self.noms and permis(c)}

    def documents(self, masques: bool) -> dict[str, str]:
        return {self.dire(x): k for k, x in self.d.documents.items() if (k in self.d.masques) == masques}

    def dire(self, x: Document) -> str:
        rang = list(self.d.documents).index(x.code) + 1
        return f"{rang}. {self.s.regles.types[x.type]} du {x.jour:%d/%m/%Y}"


def _un(code: str, nom: str, choix: dict[str, str]) -> tuple[Champ, ...]:
    return (Champ(code, nom, CHOIX, choix=tuple(choix)),) if choix else ()


def _a_entourer(x: Chevet) -> dict[str, str]:
    return x.pros(lambda c: c not in x.d.bloques)


def _entourer(x: Chevet, v: dict, par: str) -> str:
    if v["jusqu"] < x.jour:
        raise Irregularite("Choisissez un jour à venir")
    x.d.entourer(_a_entourer(x)[v["pro"]], v["jusqu"])
    return f"{v['pro']} peut lire votre dossier jusqu'au {v['jusqu']:%d/%m/%Y}"


def _bloquer(x: Chevet, v: dict, par: str) -> str:
    x.d.bloquer(_a_entourer(x)[v["pro"]])
    return f"{v['pro']} ne lit plus votre dossier, sauf les documents de sa main"


def _debloquer(x: Chevet, v: dict, par: str) -> str:
    x.d.bloques.discard(x.pros(lambda c: c in x.d.bloques)[v["pro"]])
    return f"{v['pro']} n'est plus bloqué, et a besoin de votre accord pour lire"


def _masquer(x: Chevet, v: dict, par: str) -> str:
    x.d.masquer(x.documents(False)[v["document"]])
    return "Ce document est masqué. Les professionnels ne savent pas qu'il existe, sauf la personne qui l'a écrit"


def _demasquer(x: Chevet, v: dict, par: str) -> str:
    x.d.demasquer(x.documents(True)[v["document"]])
    return "Ce document se voit à nouveau"


def _urgence(x: Chevet, v: dict, par: str) -> str:
    x.d.urgence_permise = v["permise"]
    return "Une lecture en urgence est possible, et toujours examinée" if v["permise"] else "Personne ne lit en urgence"


def _signalables(x: Chevet) -> dict[str, str]:
    vues = x.d.lectures(x.jour)
    return {f"{n}. {x.noms.get(y['par'], 'Compte fermé')}, le {y['jour']:%d/%m/%Y}": y["code"] for n, y in enumerate(vues, 1)}


def _signaler(x: Chevet, v: dict, par: str) -> str:
    x.d.journal.signaler(x.jour, x.patient, _signalables(x)[v["lecture"]], v["texte"])
    return "Une personne qui organise le groupe doit vous répondre"


PATIENT = {
    "entourer": Geste("Laisser lire mon dossier", None, lambda x: (*_un("pro", "Professionnel", _a_entourer(x)), Champ("jusqu", "Jusqu'au", DATE)) if _a_entourer(x) else (), _entourer, "Cette personne vous soigne : elle n'a plus à demander à chaque fois.", True),
    "masquer": Geste("Masquer un document", None, lambda x: _un("document", "Document", x.documents(False)), _masquer, courante=True),
    "bloquer": Geste("Bloquer quelqu'un", None, lambda x: _un("pro", "Professionnel", _a_entourer(x)), _bloquer),
    "debloquer": Geste("Débloquer quelqu'un", None, lambda x: _un("pro", "Professionnel", x.pros(lambda c: c in x.d.bloques)), _debloquer),
    "demasquer": Geste("Montrer un document masqué", None, lambda x: _un("document", "Document", x.documents(True)), _demasquer),
    "urgence": Geste("Lecture en urgence", None, lambda x: (Champ("permise", "Permettre de lire mon dossier en urgence, si je ne peux pas répondre", OUI_NON),), _urgence, depart=lambda x: {"permise": x.d.urgence_permise}),
    "signaler": Geste("Signaler une lecture", None, lambda x: (*_un("lecture", "Lecture", _signalables(x)), Champ("texte", "Ce qui vous étonne")) if _signalables(x) else (), _signaler),
}  # fmt: skip


def _deposer(x: Chevet, v: dict, par: str) -> str:
    if len(v["texte"]) > TEXTE_MAX:
        raise Irregularite(f"{TEXTE_MAX} caractères au plus")
    types = {nom: k for k, nom in x.s.regles.types.items()}
    x.d.deposer(types[v["type"]], x.jour, x.s.professionnels[x.qui], str(len(x.s.textes)), v.get("cache", False))
    x.s.textes.append(v["texte"])
    return "Le document est dans le dossier"


DEPOSER = Geste(
    "Ajouter un document",
    None,
    lambda x: (
        Champ("type", "Genre", CHOIX, choix=tuple(x.s.regles.types.values())),
        Champ("texte", "Ce qu'il dit", raison="Inventez tout"),
        Champ("cache", "La personne est mineure et ne veut pas que ses parents le sachent", OUI_NON, obligatoire=False),
    ),
    _deposer,
)
CONSULTER = Geste(
    "Lire le dossier",
    None,
    lambda x: (
        Champ("accord", "La personne est présente et d'accord", OUI_NON, obligatoire=False),
        Champ(
            "urgence", "Sinon, pourquoi c'est urgent", obligatoire=False, raison="Toute lecture en urgence est examinée ensuite"
        ),
    ),
    lambda x, v, par: x.d.consulter(x.jour, x.s.professionnels[x.qui], v.get("accord", False), v.get("urgence", "")),
    "La personne verra que vous avez lu, quoi et pourquoi. Rien à remplir si elle vous a déjà laissé lire.",
)


class ActionsSante:
    sante: Sante | None = None  # only ever set by the trial

    def essayer_sante(self, professionnels: dict[str, str]) -> None:
        """`professionnels`: account to profession."""
        self.sante = Sante(lire_dossier(REGLES), {c: Professionnel(c, p) for c, p in professionnels.items()})

    def chevet(self, qui: str, patient: str | None = None) -> Chevet:
        """`patient` is None for one's own record. Somebody else's is for professionals, who must still be let in to read it."""
        self._exiger(qui, "lire")
        if self.sante is None:
            raise Irregularite("Le dossier de santé n'existe que dans l'essai, avec des personnes inventées")
        noms = self.m.personnes()
        if patient is not None and (qui not in self.sante.professionnels or patient == qui or patient not in noms):
            raise Irregularite("Dossier introuvable")
        if qui not in noms:
            raise Irregularite("Un dossier de santé est celui d'une personne")
        return Chevet(self.sante, noms, patient or qui, qui, self.m.aujourdhui())

    def agir_sante(self, qui: str, geste: Geste, patient: str | None, valeurs: dict):
        x = self.chevet(qui, patient)
        return geste.faire(x, verifier_saisie(geste.champs(x), valeurs) if valeurs or geste is not CONSULTER else {}, qui)

    def sante_a_examiner(self, qui: str) -> list[dict]:
        """Urgent and reported readings, without a word of what the documents say."""
        if self.sante is None or not self.peut(qui, ORGANISER):
            return []
        sortie = []
        for patient, d in self.sante.dossiers.items():
            auteurs = {e["code"]: e["auteur"] for e in d.journal.journal if e["genre"] in ("lecture", "refus")}
            sortie += [
                {"code": code, "patient": patient, "par": auteurs[code], "raison": raison}
                for code, raison in d.journal.a_examiner().items()
                if qui not in (patient, auteurs[code])
            ]
        return sortie

    def repondre_sante(self, qui: str, code: str, conclusion: str) -> None:
        x = next((x for x in self.sante_a_examiner(qui) if x["code"] == code), None)
        if x is None:
            raise Irregularite("Cette lecture n'attend pas de réponse de vous")
        self.sante.dossier(x["patient"]).journal.repondre(self.m.aujourdhui(), code, self._propos(conclusion, True), qui)

    def attentes_sante(self, personne: str) -> list[tuple[str, str, date | None]]:
        n = len(self.sante_a_examiner(personne))
        return [(f"Examiner {n} lecture{'s' if n > 1 else ''} de dossiers de santé", "/sante", None)] if n else []

    def mon_dossier_sante(self, compte: str) -> dict | None:
        if self.sante is None:
            return None
        d = self.sante.dossier(compte)
        documents = [{"genre": self.sante.regles.types[x.type], "jour": x.jour, "par": x.auteur, "texte": self.sante.texte(x)} for x in d.documents.values()]  # fmt: skip
        return {"documents": documents, "lectures": d.lectures(self.m.aujourdhui())}
