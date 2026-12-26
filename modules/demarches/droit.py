"""What the answers to a form entitle to, by the dated rules of a country. Nothing here names one, or a benefit.

A procedure says which rule files to read, which result is the entitlement, and which answer gives which piece of data. The
examination then says how much, why, and also what it does not know: the data it had to assume, and what only a person can check.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from functools import cache

from modules.dette_publique.scenarios import RACINE
from modules.registres.champs import DATE, LISTE, NOMBRE, OUI_NON, Champ
from modules.reglement import Irregularite
from modules.regles.calcul import Calcul, lire_situation
from modules.regles.commande import expliquer, montant
from modules.regles.legislation import Legislation, lire_legislation

DEMANDEUR = "demande"


class HorsRegles(Irregularite):
    """The rules known here do not reach that day or that case. The request stands: only the calculation is missing."""


@cache
def _loi(regles: tuple[str, ...]) -> Legislation:
    return lire_legislation(*(RACINE / r for r in regles))


def _age_en_mois(naissance: date, jour: date) -> int:
    return 12 * (jour.year - naissance.year) + jour.month - naissance.month - (jour.day < naissance.day)


# What a rule can take from a date, which it cannot read: written `{ champ = "naissance", en = "age_en_mois" }`
LECTURES = {
    "age": lambda d, jour: _age_en_mois(d, jour) // 12,
    "age_en_mois": _age_en_mois,
    "aaaamm": lambda d, jour: 100 * d.year + d.month,
}


def _source(lien: str | dict) -> tuple[str, str]:
    """The field a piece of data comes from, and how to read it when it is a date."""
    if isinstance(lien, str):
        return lien, "age"
    if set(lien) != {"champ", "en"} or lien["en"] not in LECTURES:
        raise ValueError(f"droit: write a date as {{ champ, en }}, `en` being one of {', '.join(LECTURES)}")
    return lien["champ"], lien["en"]


@dataclass(frozen=True)
class Droit:
    regles: tuple[str, ...]  # rule files, from the root of the repository, in the order they apply
    resultat: str  # the rule that gives the amount
    lu_le: date  # the day these files were last checked against the law
    unite: str = "€"
    au: str | None = None  # the field that gives the day whose law and ages count; the day of the request without it
    rang: str | None = None  # the data that takes the rank of the month paid, when the amount changes with time
    donnees: dict[str, str | dict] = field(default_factory=dict)  # data to the field that gives it; a date gives an age
    membres: str | None = None  # the field of type liste that describes each member of the group
    donnees_membres: dict[str, str | dict] = field(default_factory=dict)
    conditions: tuple[str, ...] = ()  # rules that must hold, or nothing is due
    coherence: tuple[str, ...] = ()  # rules that must hold, or the answers contradict each other
    a_verifier: tuple[str, ...] = ()  # what no rule here covers, left to whoever decides

    def __post_init__(self):
        for x in ("regles", "conditions", "coherence", "a_verifier"):
            object.__setattr__(self, x, tuple(getattr(self, x)))

    @property
    def loi(self) -> Legislation:
        return _loi(self.regles)

    @property
    def entite(self) -> str:
        return self.loi.regles[self.resultat].entite

    def verifier(self, champs: tuple[Champ, ...]) -> None:
        """A field or a rule that does not exist must show when the file is read, not on someone's request."""
        loi = self.loi
        if inconnues := {self.resultat, *self.conditions, *self.coherence} - set(loi.regles):
            raise ValueError(f"droit: unknown rule {', '.join(sorted(inconnues))}")
        if autres := [r for r in (*self.conditions, *self.coherence) if loi.regles[r].entite != self.entite]:
            raise ValueError(f"droit: these rules are not about {self.entite}: {', '.join(autres)}")
        membre = loi.entites[self.entite].membres
        if bool(membre) != bool(self.membres):
            raise ValueError(f"droit: `membres` is the list of those who make up {self.entite}, if it groups anyone")
        connus = {c.code: c for c in champs}
        if self.au and (self.au not in connus or connus[self.au].type != DATE or not connus[self.au].obligatoire):
            raise ValueError(f"droit: `{self.au}` is not a date that the form requires")
        if self.rang and (self.rang not in loi.donnees or loi.donnees[self.rang].defaut is None):
            raise ValueError(f"droit: `{self.rang}` is not a piece of data with a default")
        self._verifier_donnees(self.donnees, connus, self.entite)
        if self.membres:
            if self.membres not in connus or connus[self.membres].type != LISTE:
                raise ValueError(f"droit: `{self.membres}` is not a field of type liste")
            self._verifier_donnees(self.donnees_membres, {c.code: c for c in connus[self.membres].champs}, membre)

    def _verifier_donnees(self, donnees: dict[str, str | dict], champs: dict[str, Champ], entite: str) -> None:
        for donnee, lien in donnees.items():
            code, _ = _source(lien)
            if donnee not in self.loi.donnees or self.loi.donnees[donnee].entite != entite:
                raise ValueError(f"droit: `{donnee}` is not a piece of data of {entite}")
            if code not in champs or champs[code].type not in (NOMBRE, OUI_NON, DATE):
                raise ValueError(f"droit: `{code}` is not a number, a date or a yes or no of the form")
        for code, d in self.loi.donnees.items():
            if d.entite == entite and d.defaut is None and code not in donnees:
                raise ValueError(f"droit: the rules need `{code}`, which the form does not ask")


@dataclass(frozen=True)
class Examen:
    jour: date  # the law applied is the law of that day
    ouvert: bool
    montant: float
    unite: str
    manque: tuple[str, ...]  # conditions that are not met
    supposees: tuple[str, ...]  # data the calculation used without anyone giving it
    a_verifier: tuple[str, ...]
    explication: tuple[str, ...]  # every step down to the article

    def resume(self) -> str:
        lignes = [
            f"Droit calculé au {self.jour:%d/%m/%Y} : {montant(self.montant)} {self.unite}" if self.ouvert else "Aucun droit"
        ]
        for titre, contenu in (
            ("Conditions non remplies", self.manque),
            ("Supposé, faute de réponse", self.supposees),
            ("À vérifier par une personne", self.a_verifier),
        ):
            lignes += [f"\n{titre} :", *(f"  {x}" for x in contenu)] if contenu else []
        return "\n".join(lignes)


def _valeurs(donnees: dict[str, str | dict], reponses: Mapping[str, object], jour: date) -> dict[str, float]:
    sortie = {}
    for donnee, lien in donnees.items():
        code, lecture = _source(lien)
        v = reponses.get(code)
        if isinstance(v, date):
            if v > jour:
                raise Irregularite(f"Une date de naissance ne suit pas le jour du droit : {v:%d/%m/%Y}")
            v = LECTURES[lecture](v, jour)
        if v is not None and v != "":
            sortie[donnee] = v
    return sortie


def examiner(droit: Droit, reponses: Mapping[str, object], jour: date, rang: int = 1) -> Examen:
    """Apply the rules in force on `jour`, or on the day asked for, to answers already checked against the form."""
    if droit.au:
        jour = reponses[droit.au]
    loi, entite = droit.loi, droit.entite
    fiche: dict[str, dict] = {entite: {DEMANDEUR: _valeurs(droit.donnees, reponses, jour)}}
    if droit.rang:
        fiche[entite][DEMANDEUR][droit.rang] = rang
    if droit.membres:
        lignes = reponses.get(droit.membres) or []
        personnes = {f"personne {i}": _valeurs(droit.donnees_membres, x, jour) for i, x in enumerate(lignes, 1)}
        fiche[loi.entites[entite].membres] = personnes
        fiche[entite][DEMANDEUR]["membres"] = list(personnes)
    calcul = Calcul(loi, lire_situation(loi, fiche), jour)
    regles = (droit.resultat, *droit.conditions, *droit.coherence)
    # A rule not in force that day gives 0, which would read as a refusal.
    if absentes := [loi.regles[r].nom for r in regles if loi.regles[r].au(jour) is None]:
        raise HorsRegles(f"Aucune règle connue au {jour:%d/%m/%Y} : {', '.join(absentes)}")
    try:
        trouve = {r: calcul.valeur(r, DEMANDEUR) for r in regles}
    except ValueError as e:
        raise HorsRegles(f"Ce droit ne se calcule pas au {jour:%d/%m/%Y} ({e})") from e
    if fautes := [loi.regles[r].nom for r in droit.coherence if not trouve[r]]:
        raise Irregularite("Les réponses se contredisent, car " + ", et ".join(fautes))
    manque = tuple(f"{loi.regles[r].nom} [{loi.regles[r].au(jour).source}]" for r in droit.conditions if not trouve[r])
    du = round(float(trouve[droit.resultat]), 2)
    explication = tuple(ligne for r in (droit.resultat, *droit.conditions) for ligne in expliquer(calcul, r, DEMANDEUR))
    absents: dict[str, list[str]] = {}
    for (nom, qui), e in calcul.etapes.items():
        if nom in loi.donnees and nom not in calcul.situation.valeurs[qui]:
            absents.setdefault(f"{loi.donnees[nom].nom} : {montant(e.valeur)}", []).append(qui)
    supposees = tuple(x + (f" ({', '.join(qui)})" if qui != [DEMANDEUR] else "") for x, qui in absents.items())
    a_verifier = droit.a_verifier
    if jour > droit.lu_le:
        a_verifier += (f"Règles lues le {droit.lu_le:%d/%m/%Y} : voir si elles ont changé avant le {jour:%d/%m/%Y}",)
    ouvert = not manque and du > 0
    return Examen(jour, ouvert, du if ouvert else 0.0, droit.unite, manque, supposees, a_verifier, explication)
