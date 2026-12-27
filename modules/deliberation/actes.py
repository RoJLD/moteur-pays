"""A register of decisions: dated, numbered, chained so that a change shows, and saying what is in force on any day.

The register only grows. Publishing, sending or cancelling an act is a new entry, never an edit. Each entry holds the
fingerprint of the one before, so changing an old one breaks every later one. Cutting off the end does not show by itself:
publish the last fingerprint somewhere else, and pass it to `verifier`.

A signatory is a name and an office here. Proving that this person signed needs accounts, which come later.
"""

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from pathlib import Path

from modules.deliberation.assemblees import verifier_proces_verbal
from modules.deliberation.textes import Texte, empreinte
from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Delai, Irregularite, construire, lire_delai, lire_fiche

ACTE, FORMALITE, ANNULATION = "acte", "formalité", "annulation"
PUBLICATION = "publication"
ORIGINE = "0" * 64
AUSSITOT = Delai()
# (institution, power, day) to whether it holds that power: `Institutions.a_competence` once the country is described
Competence = Callable[[str, str, date], bool]


@dataclass(frozen=True)
class ReglesActes:
    """How one kind of body makes its decisions binding."""

    nom: str
    source: str
    types: dict[str, str]  # code to the letters used in the number
    formalites: tuple[str, ...] = (PUBLICATION,)  # all needed before the act is in force
    entree_en_vigueur: Delai = AUSSITOT  # after the last of them
    recours: Delai | None = None  # to contest the act, after the last of them

    def __post_init__(self):
        for champ in ("entree_en_vigueur", "recours"):
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, lire_delai(valeur, champ))
        object.__setattr__(self, "formalites", tuple(self.formalites))
        if PUBLICATION not in self.formalites:
            raise ValueError("an act nobody can read binds nobody: `publication` is needed")
        if not self.types or len(set(self.types.values())) != len(self.types):
            raise ValueError("each type of act needs its own letters")


def lire_regles_actes(chemin: Path) -> ReglesActes:
    return construire(ReglesActes, lire_fiche(chemin), chemin.name)


@dataclass(frozen=True)
class Acte:
    institution: str  # "<country>/<code>"
    organe: str
    type: str
    objet: str
    decide_le: date
    signataire: str
    qualite: str  # the office held by the signatory
    texte: Texte
    competence: str | None = None  # the power it relies on, in the country's own words
    seance: str | None = None  # fingerprint of the minutes
    abroge: tuple[str, ...] = ()  # numbers of the acts it ends, from the day it is in force
    effet_differe: date | None = None  # a later start written in the act itself


@dataclass
class Registre:
    regles: ReglesActes
    institution: str
    competent: Competence | None = None
    entrees: list[dict] = field(default_factory=list)

    # --- Writing

    def _inscrire(self, jour: date, genre: str, contenu: dict) -> dict:
        if self.entrees and jour < date.fromisoformat(self.entrees[-1]["jour"]):
            raise Irregularite("Une entrée ne peut pas être datée avant la précédente")
        corps = {
            "rang": len(self.entrees) + 1,
            "jour": jour.isoformat(),
            "genre": genre,
            "contenu": contenu,
            "precedente": self.tete,
        }
        self.entrees.append(corps | {"empreinte": empreinte(corps)})
        return self.entrees[-1]

    def enregistrer(self, acte: Acte, jour: date, proces_verbal: dict | None = None, point: str | None = None) -> str:
        """Enter an act and return its number. With the minutes, check that this very text was adopted in them."""
        if acte.institution != self.institution:
            raise Irregularite(f"Ce registre est celui de {self.institution}, pas de {acte.institution}")
        if acte.type not in self.regles.types:
            raise Irregularite(f"Type d'acte inconnu : {acte.type}. Types prévus : {', '.join(self.regles.types)}")
        if jour < acte.decide_le:
            raise Irregularite("Un acte ne s'enregistre pas avant d'être décidé")
        if not acte.signataire.strip() or not acte.qualite.strip():
            raise Irregularite("Un acte porte le nom et la qualité de son signataire")
        if inconnus := set(acte.abroge) - set(self.actes()):
            raise Irregularite(f"Actes à abroger introuvables : {', '.join(sorted(inconnus))}")
        if acte.competence and self.competent:
            code = acte.institution.partition("/")[2] or acte.institution
            if not self.competent(code, acte.competence, acte.decide_le):
                raise Irregularite(f"{acte.institution} n'a pas la compétence « {acte.competence} » le {acte.decide_le:%d/%m/%Y}")
        if proces_verbal is not None:
            acte = _rattacher(acte, proces_verbal, point)
        annee, lettres = acte.decide_le.year, self.regles.types[acte.type]
        rang = 1 + sum(a["type"] == acte.type and a["decide_le"][:4] == str(annee) for a in self.actes().values())
        numero = f"{lettres}-{annee}-{rang:03}"
        contenu = asdict(acte) | {
            "numero": numero,
            "decide_le": acte.decide_le.isoformat(),
            "effet_differe": acte.effet_differe and acte.effet_differe.isoformat(),
            "abroge": list(acte.abroge),
            "texte": {"titre": acte.texte.titre, "articles": [[n, list(a)] for n, a in acte.texte.articles.items()]},
            "empreinte_texte": acte.texte.empreinte,
        }
        self._inscrire(jour, ACTE, contenu)
        return numero

    def accomplir(self, numero: str, formalite: str, jour: date) -> None:
        """Record that an act was published, sent, notified..."""
        acte = self._acte(numero)
        if formalite not in self.regles.formalites:
            raise Irregularite(f"Formalité inconnue : {formalite}. Prévues : {', '.join(self.regles.formalites)}")
        if formalite in self.formalites(numero):
            raise Irregularite(f"{numero} : la formalité « {formalite} » est déjà faite")
        if jour < date.fromisoformat(acte["decide_le"]):
            raise Irregularite(f"{numero} n'était pas encore décidé")
        self._inscrire(jour, FORMALITE, {"numero": numero, "formalite": formalite})

    def annuler(self, numero: str, jour: date, motif: str) -> None:
        """Record that an act was cancelled, by a court for instance. It is then deemed never to have been in force."""
        self._acte(numero)
        if not motif.strip():
            raise Irregularite("Une annulation dit pourquoi et par qui")
        if numero in self._annulations():
            raise Irregularite(f"{numero} est déjà annulé")
        self._inscrire(jour, ANNULATION, {"numero": numero, "motif": motif})

    # --- Reading

    @property
    def tete(self) -> str:
        """The fingerprint to publish elsewhere: it vouches for the whole register."""
        return self.entrees[-1]["empreinte"] if self.entrees else ORIGINE

    def actes(self) -> dict[str, dict]:
        return {e["contenu"]["numero"]: e["contenu"] for e in self.entrees if e["genre"] == ACTE}

    def _acte(self, numero: str) -> dict:
        if numero not in (actes := self.actes()):
            raise Irregularite(f"Acte introuvable : {numero}")
        return actes[numero]

    def formalites(self, numero: str) -> dict[str, date]:
        return {
            e["contenu"]["formalite"]: date.fromisoformat(e["jour"])
            for e in self.entrees
            if e["genre"] == FORMALITE and e["contenu"]["numero"] == numero
        }

    def _annulations(self) -> dict[str, date]:
        return {e["contenu"]["numero"]: date.fromisoformat(e["jour"]) for e in self.entrees if e["genre"] == ANNULATION}

    def executoire_le(self, numero: str) -> date | None:
        """The day the last formality was done, or None while one is missing."""
        faites = self.formalites(numero)
        return max(faites.values()) if set(faites) == set(self.regles.formalites) else None

    def en_vigueur_le(self, numero: str) -> date | None:
        """The first day in force, or None. A cancelled act has none."""
        acte, depart = self._acte(numero), self.executoire_le(numero)
        if depart is None or numero in self._annulations():
            return None
        differe = acte["effet_differe"]
        jour = self.regles.entree_en_vigueur.fin(depart)
        return max(jour, date.fromisoformat(differe)) if differe else jour

    def fin_le(self, numero: str) -> date | None:
        """The day another act in force ended this one, if any."""
        jours = [self.en_vigueur_le(n) for n, a in self.actes().items() if numero in a["abroge"]]
        return min((j for j in jours if j), default=None)

    def en_vigueur(self, jour: date) -> list[str]:
        """The acts in force that day, as the register knows it today."""
        resultat = []
        for numero in self.actes():
            debut, fin = self.en_vigueur_le(numero), self.fin_le(numero)
            if debut and debut <= jour and not (fin and fin <= jour):
                resultat.append(numero)
        return resultat

    def recours_jusquau(self, numero: str, calendrier: Calendrier = CALENDRIER_ORDINAIRE) -> date | None:
        """The last day to contest the act. None if it is not binding yet, or if the rules set no limit."""
        depart = self.executoire_le(numero)
        return self.regles.recours.fin(depart, calendrier) if depart and self.regles.recours else None

    # --- Checking and keeping

    def verifier(self, tete: str | None = None) -> list[str]:
        """What shows that the register was altered. `tete` is the last fingerprint published elsewhere."""
        erreurs, precedente = [], ORIGINE
        for rang, e in enumerate(self.entrees, 1):
            corps = {k: v for k, v in e.items() if k != "empreinte"}
            if e.get("rang") != rang or e.get("precedente") != precedente:
                erreurs.append(f"Entrée {rang} : elle ne suit pas la précédente")
            if e.get("empreinte") != empreinte(corps):
                erreurs.append(f"Entrée {rang} : son contenu a été modifié")
            precedente = e.get("empreinte")
        if tete is not None and tete not in {ORIGINE, *(e.get("empreinte") for e in self.entrees)}:
            erreurs.append("L'empreinte publiée ne figure plus dans le registre : la fin a été coupée ou réécrite")
        return erreurs

    def ecrire(self, chemin: Path) -> None:
        chemin.write_text(
            "".join(json.dumps(e, ensure_ascii=False, sort_keys=True) + "\n" for e in self.entrees), encoding="utf-8"
        )

    def journal(self, debut: date, fin: date) -> str:
        """The official journal of a period: the acts published from `debut` to `fin` included, ready to read."""
        lignes = [f"# Journal officiel, {self.institution}, du {debut:%d/%m/%Y} au {fin:%d/%m/%Y}"]
        for e in self.entrees:
            c = e["contenu"]
            if not debut.isoformat() <= e["jour"] <= fin.isoformat():
                continue
            if e["genre"] == ANNULATION:
                lignes.append(f"## {c['numero']}, annulé le {date.fromisoformat(e['jour']):%d/%m/%Y}\n\n{c['motif']}")
            elif e["genre"] == FORMALITE and c["formalite"] == PUBLICATION:
                a = self._acte(c["numero"])
                texte = [p for n, x in a["texte"]["articles"] for p in (f"**Article {n}**", *x)]
                abroge = [f"Abroge : {', '.join(a['abroge'])}."] if a["abroge"] else []
                signe = f"Décidé le {date.fromisoformat(a['decide_le']):%d/%m/%Y}, {a['organe']}. Signé : {a['signataire']}, {a['qualite']}."
                lignes += [
                    f"## {c['numero']}, {a['objet']}",
                    *texte,
                    *abroge,
                    signe,
                    f"Empreinte du texte : `{a['empreinte_texte']}`",
                ]
        if len(lignes) == 1:
            lignes.append("Aucun acte publié sur la période.")
        return "\n\n".join([*lignes, f"Empreinte du registre : `{self.tete}`"]) + "\n"


def lire_registre(chemin: Path, regles: ReglesActes, institution: str, competent: Competence | None = None) -> Registre:
    lignes = chemin.read_text(encoding="utf-8").splitlines()
    registre = Registre(regles, institution, competent, [json.loads(ligne) for ligne in lignes])
    if erreurs := registre.verifier():
        raise Irregularite(f"Registre altéré. {erreurs[0]}")
    return registre


def _rattacher(acte: Acte, pv: dict, code: str | None) -> Acte:
    """Tie an act to the sitting that adopted it, after checking that it did."""
    if not verifier_proces_verbal(pv):
        raise Irregularite("Le procès-verbal a été modifié depuis la fin de la séance")
    if (pv["institution"], pv["organe"], pv["seance"]) != (acte.institution, acte.organe, acte.decide_le.isoformat()):
        raise Irregularite("Le procès-verbal est celui d'une autre assemblée ou d'un autre jour")
    point = next((p for p in pv["points"] if p["code"] == code), None)
    if point is None or point["issue"] != "adopté":
        raise Irregularite(f"Le procès-verbal ne montre pas l'adoption du point « {code} »")
    if point["texte"] != acte.texte.empreinte:
        raise Irregularite("Le texte de l'acte n'est pas celui qui a été voté")
    return replace(acte, seance=pv["empreinte"])
