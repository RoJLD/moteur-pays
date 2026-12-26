"""Apply the rules in force on a day to one case, and keep how each result was reached."""

from dataclasses import dataclass, field
from datetime import date

from modules.regles.formules import Formule
from modules.regles.legislation import Legislation, Version

Cle = tuple[str, str]  # (name of the data or rule, name of the person or group)


@dataclass(frozen=True)
class Situation:
    """`valeurs[who][data]`, and `membres[group]` for those who belong to it."""

    entites: dict[str, str]  # who -> its entity
    valeurs: dict[str, dict[str, float]]
    membres: dict[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class Etape:
    """One result, with the figures it was made from."""

    nom: str
    qui: str
    valeur: float
    version: Version | None  # None for data, and for a rule that did not exist that day
    lus: tuple[tuple[str, str, float], ...] = ()  # (name, who or "", value)


def lire_situation(loi: Legislation, fiche: dict[str, dict[str, dict]]) -> Situation:
    """`fiche[entity][who]` holds the data, plus `membres` for a group."""
    entites: dict[str, str] = {}
    valeurs: dict[str, dict[str, float]] = {}
    membres: dict[str, tuple[str, ...]] = {}
    for entite, cas in fiche.items():
        if entite not in loi.entites:
            raise ValueError(f"unknown entity {entite}, choose among {', '.join(loi.entites)}")
        for qui, champs in cas.items():
            if qui in entites:
                raise ValueError(f"{qui} is described twice")
            champs = dict(champs)
            if loi.entites[entite].membres:
                membres[qui] = tuple(champs.pop("membres", ()))
            for nom, v in champs.items():
                if nom not in loi.donnees or loi.donnees[nom].entite != entite:
                    raise ValueError(f"{qui}: `{nom}` is not a piece of data of {entite}")
                if type(v) not in (int, float, bool):
                    raise ValueError(f"{qui}: `{nom}` must be a number, or true or false")
            entites[qui], valeurs[qui] = entite, champs
    pris: dict[tuple[str, str], str] = {}
    for groupe, noms in membres.items():
        attendu = loi.entites[entites[groupe]].membres
        for x in noms:
            if entites.get(x) != attendu:
                raise ValueError(f"{groupe}: {x} is not a {attendu} of this case")
            if autre := pris.get((entites[groupe], x)):
                raise ValueError(f"{x} is in both {autre} and {groupe}")
            pris[entites[groupe], x] = groupe
    return Situation(entites, valeurs, membres)


class Calcul:
    def __init__(self, loi: Legislation, situation: Situation, jour: date):
        self.loi, self.situation, self.jour = loi, situation, jour
        self.etapes: dict[Cle, Etape] = {}
        self._en_cours: list[Cle] = []

    def valeur(self, nom: str, qui: str) -> float:
        if qui not in self.situation.entites:
            raise ValueError(f"{qui} is not in this case")
        entite = self.situation.entites[qui]
        if self.loi.entite_de(nom) != entite:
            raise ValueError(f"`{nom}` is not known for {entite}")
        cle = (nom, qui)
        if cle not in self.etapes:
            if cle in self._en_cours:
                chaine = " > ".join(n for n, _ in (*self._en_cours[self._en_cours.index(cle) :], cle))
                raise ValueError(f"rules that depend on each other: {chaine}")
            self._en_cours.append(cle)
            try:
                self.etapes[cle] = self._donnee(nom, qui) if nom in self.loi.donnees else self._regle(nom, qui)
            finally:
                self._en_cours.pop()
        return self.etapes[cle].valeur

    def _donnee(self, nom: str, qui: str) -> Etape:
        v = self.situation.valeurs[qui].get(nom, self.loi.donnees[nom].defaut)
        if v is None:
            raise ValueError(f"{qui}: `{nom}` is needed and has no default")
        return Etape(nom, qui, v, None)

    def _en_vigueur(self, genre: str, nom: str) -> Version:
        v = getattr(self.loi, genre)[nom].au(self.jour)
        if v is None:
            raise ValueError(f"{genre}.{nom}: nothing in force on {self.jour}")
        return v

    def _regle(self, nom: str, qui: str) -> Etape:
        version = self.loi.regles[nom].au(self.jour)
        if version is None:  # a tax or a benefit that does not exist that day pays nothing
            return Etape(nom, qui, 0.0, None)
        formule: Formule = version.contenu
        lus: dict[tuple[str, str], float] = {}

        def noter(n: str, q: str, v: float) -> float:
            lus[n, q] = v
            return v

        def lire(n: str) -> float:
            if n in self.loi.parametres:
                return noter(n, "", self._en_vigueur("parametres", n).contenu)
            return noter(n, qui, self.valeur(n, qui))

        def lire_groupe(entite: str, n: str) -> float:
            for groupe, membres in self.situation.membres.items():
                if self.situation.entites[groupe] == entite and qui in membres:
                    return noter(n, groupe, self.valeur(n, groupe))
            raise ValueError(f"{qui} belongs to no {entite} in this case")

        def speciale(fonction: str, *args) -> float:
            if fonction == "bareme":
                tranches = self._en_vigueur("baremes", args[0]).contenu
                noter(args[0], "", args[1])
                return appliquer(tranches, args[1])
            membres = self.situation.membres[qui]
            if fonction == "nombre":
                return len(membres)
            valeurs = [noter(args[0], x, self.valeur(args[0], x)) for x in membres]
            return sum(valeurs) if fonction == "somme" else sum(bool(v) for v in valeurs)

        try:
            v = formule.calculer(lire, lire_groupe, speciale)
        except ZeroDivisionError as e:
            raise ValueError(f"regles.{nom}: division by zero for {qui}: {formule.texte}") from e
        return Etape(nom, qui, v, version, tuple((n, q, x) for (n, q), x in lus.items()))


def appliquer(tranches: tuple[tuple[float, float], ...], x: float) -> float:
    """Each rate on the part of `x` between its threshold and the next."""
    hauts = [s for s, _ in tranches[1:]] + [float("inf")]
    return sum(taux * (min(x, haut) - bas) for (bas, taux), haut in zip(tranches, hauts, strict=True) if x > bas)


def comparer(avant: Calcul, apres: Calcul) -> list[tuple[str, str, float, float]]:
    """Every rule whose result differs for the same case: (rule, who, before, after)."""
    ecarts = []
    for qui, entite in avant.situation.entites.items():
        for nom in {**avant.loi.regles, **apres.loi.regles}:
            a = avant.valeur(nom, qui) if avant.loi.entite_de(nom) == entite else 0.0
            b = apres.valeur(nom, qui) if apres.loi.entite_de(nom) == entite else 0.0
            if a != b and entite in (avant.loi.entite_de(nom), apres.loi.entite_de(nom)):
                ecarts.append((nom, qui, a, b))
    return ecarts
