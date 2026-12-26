"""What the body owns: its value as years go by, the checks it needs, and whether it is still there."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import ClassVar

from modules.agents.journal import Autorise, Journal
from modules.comptabilite.livre import Comptes, Ligne
from modules.reglement import CALENDRIER_ORDINAIRE, Calendrier, Irregularite, construire, lire_delai, lire_fiche

REGLES = Path(__file__).parent.parent.parent / "regles" / "patrimoine"


@dataclass(frozen=True)
class Categorie:
    nom: str
    compte: str
    amortissement: str | None = None  # account that carries the loss of value; none for land
    duree: int | None = None  # usual number of years
    controles: tuple[dict, ...] = ()  # {nom, tous = {mois = 12}, source}

    def __post_init__(self):
        if bool(self.amortissement) != bool(self.duree):
            raise ValueError("`amortissement` and `duree` go together")
        lus = tuple({**c, "tous": lire_delai(c["tous"], "tous")} for c in self.controles)
        object.__setattr__(self, "controles", lus)


@dataclass(frozen=True)
class ReglesPatrimoine:
    nom: str
    source: str
    categories: dict[str, Categorie]
    dotation: str  # expense account of the yearly loss of value
    chapitres: dict[str, str] = field(default_factory=dict)  # `depense` and `recette`, when the budget has chapters for it
    sortie: str | None = None  # expense account of what a lost or sold good was still worth; none, not covered here
    inventaire: dict | None = None  # how often everything is looked for

    def __post_init__(self):
        lues = {k: construire(Categorie, v, f"categories.{k}") for k, v in self.categories.items()}
        object.__setattr__(self, "categories", lues)
        object.__setattr__(self, "inventaire", lire_delai(self.inventaire, "inventaire"))
        if self.chapitres and set(self.chapitres) != {"depense", "recette"}:
            raise ValueError("chapitres: give `depense` and `recette`")


def lire_regles_patrimoine(chemin: Path | str) -> ReglesPatrimoine:
    chemin = Path(chemin) if str(chemin).endswith(".toml") else REGLES / f"{chemin}.toml"
    return construire(ReglesPatrimoine, lire_fiche(chemin), chemin.name)


def _exact(comptes: Comptes, unites: int) -> Decimal:
    """An amount as `Comptes` reads it."""
    return Decimal(unites).scaleb(-comptes.regles.decimales)


@dataclass(frozen=True)
class Bien:
    code: str
    nom: str
    categorie: str
    lieu: str
    valeur: int  # smallest unit
    depuis: date  # in service
    duree: int | None
    sorti: date | None = None
    vu: date | None = None
    controles: tuple[tuple[str, date], ...] = ()

    def perdu(self, jour: date) -> int:
        """Loss of value from the first day to the end of `jour`, in equal parts by day. It adds up to the price, exactly."""
        if not self.duree or jour < self.depuis:
            return 0
        fin = date(self.depuis.year + self.duree, self.depuis.month, min(self.depuis.day, 28))
        jour = min(jour, self.sorti or jour)
        return min(self.valeur, self.valeur * ((jour - self.depuis).days + 1) // (fin - self.depuis).days)


class Patrimoine(Journal):
    GESTES: ClassVar[dict[str, str]] = {"inventorier": "tenir l'inventaire", "ecrire": "passer les amortissements"}

    def __init__(self, regles: ReglesPatrimoine, autorise: Autorise | None = None, calendrier: Calendrier = CALENDRIER_ORDINAIRE):
        super().__init__(autorise)
        self.regles, self.calendrier = regles, calendrier
        self.biens: dict[str, Bien] = {}
        self.amortis: dict[str, int] = {}  # already in the books
        self.inventaires: list[date] = []

    def _bien(self, code: str) -> Bien:
        if code not in self.biens:
            raise Irregularite(f"Bien introuvable : {code}")
        return self.biens[code]

    def entrer(
        self, jour: date, comptes: Comptes, nom: str, categorie: str, lieu: str, valeur, auteur: str, depuis: date | None = None,
        duree: int | None = None,
    ) -> str:  # fmt: skip
        """Number a good. Its purchase is a bill like any other: here one only follows the good itself."""
        if (k := self.regles.categories.get(categorie)) is None:
            raise Irregularite(f"Catégorie inconnue : {categorie}. Choix : {', '.join(self.regles.categories)}")
        if (m := comptes.regles.lire_montant(valeur)) < 0 or not nom.strip():
            raise Irregularite("Un bien a un nom et une valeur")
        if duree is not None and (not k.duree or duree < 1):
            raise Irregularite("Cette catégorie ne perd pas de valeur, ou la durée est nulle")
        code = f"bien-{1 + sum(e['genre'] == 'entree' for e in self.journal):04}"
        self._noter(
            "inventorier", "entree", code, jour, auteur, nom=nom, categorie=categorie, lieu=lieu, valeur=m,
            depuis=(depuis or jour).isoformat(), duree=duree or k.duree,
        )  # fmt: skip
        return code

    def _a_entree(self, code: str, c: dict, jour: date) -> None:
        depuis = date.fromisoformat(c["depuis"])
        self.biens[code] = Bien(code, c["nom"], c["categorie"], c["lieu"], c["valeur"], depuis, c["duree"], vu=jour)

    def deplacer(self, jour: date, code: str, lieu: str, auteur: str) -> None:
        if self._bien(code).sorti or not lieu.strip():
            raise Irregularite("Ce bien est sorti, ou le lieu manque")
        self._noter("inventorier", "lieu", code, jour, auteur, lieu=lieu)

    def _a_lieu(self, code: str, c: dict, jour: date) -> None:
        self.biens[code] = replace(self.biens[code], lieu=c["lieu"], vu=jour)

    def controler(self, jour: date, code: str, controle: str, resultat: str, auteur: str) -> None:
        """A check was made: a boiler, extinguishers, playground equipment."""
        b = self._bien(code)
        connus = [c["nom"] for c in self.regles.categories[b.categorie].controles]
        if controle not in connus or not resultat.strip():
            raise Irregularite(f"Contrôle inconnu, ou sans résultat. Prévus : {', '.join(connus) or 'aucun'}")
        self._noter("inventorier", "controle", code, jour, auteur, controle=controle, resultat=resultat)

    def _a_controle(self, code: str, c: dict, jour: date) -> None:
        b = self.biens[code]
        self.biens[code] = replace(b, controles=(*b.controles, (c["controle"], jour)), vu=jour)

    def inventorier(self, jour: date, vus: Iterable[str], auteur: str) -> list[str]:
        """What was found when everything was looked for. Returns the codes that are missing."""
        vus = sorted(set(vus))
        for code in vus:
            self._bien(code)
        self._noter("inventorier", "inventaire", "inventaire", jour, auteur, vus=vus)
        return [b.code for b in self.presents(jour) if b.vu != jour]

    def _a_inventaire(self, code: str, c: dict, jour: date) -> None:
        self.inventaires.append(jour)
        for x in c["vus"]:
            self.biens[x] = replace(self.biens[x], vu=jour)

    def presents(self, jour: date) -> list[Bien]:
        return [b for b in self.biens.values() if b.depuis <= jour and (b.sorti is None or jour < b.sorti)]

    # --- In the books

    def amortir(self, comptes: Comptes, jour: date, auteur: str) -> str | None:
        """Enter the loss of value up to the end of the year that holds `jour`. Doing it twice enters nothing more."""
        fin = comptes.exercice(comptes.annee(jour)).fin
        pertes = {b.code: b.perdu(fin) - self.amortis.get(b.code, 0) for b in self.biens.values()}
        pertes = {k: m for k, m in pertes.items() if m > 0}
        if not pertes:
            return None
        par_compte: dict[str, int] = {}
        for code, m in pertes.items():
            compte = self.regles.categories[self.biens[code].categorie].amortissement
            par_compte[compte] = par_compte.get(compte, 0) + m
        return self._passer(comptes, fin, jour, auteur, pertes, self.regles.dotation, par_compte, "Amortissement de l'année")

    def _passer(
        self, comptes: Comptes, jour: date, inscrit_le: date, auteur: str, pertes: Mapping[str, int], charge: str,
        par_compte: Mapping[str, int], libelle: str,
    ) -> str:  # fmt: skip
        ch = self.regles.chapitres
        lignes = [Ligne(charge, debit=_exact(comptes, sum(par_compte.values())), chapitre=ch.get("depense"))]
        lignes += [Ligne(c, credit=_exact(comptes, m), chapitre=ch.get("recette")) for c, m in par_compte.items()]
        jour = min(jour, inscrit_le)
        numero = comptes.ecrire(jour, libelle, lignes, "Inventaire", auteur, inscrit_le=inscrit_le)
        self._noter("ecrire", "amortissement", "comptes", inscrit_le, auteur, pertes=dict(pertes), piece=numero)
        return numero

    def _a_amortissement(self, code: str, c: dict, jour: date) -> None:
        for k, m in c["pertes"].items():
            self.amortis[k] = self.amortis.get(k, 0) + m

    def sortir(self, jour: date, comptes: Comptes, code: str, motif: str, auteur: str) -> None:
        """Sold, stolen, broken: what it was still worth becomes an expense. A sale price is income like any other."""
        b = self._bien(code)
        if b.sorti or not motif.strip():
            raise Irregularite("Ce bien est déjà sorti, ou le motif manque")
        if self.regles.sortie is None:
            raise Irregularite("La sortie d'un bien suit ici des écritures propres au comptable : elle n'est pas couverte")
        k = self.regles.categories[b.categorie]
        nouveau = max(0, b.perdu(jour) - self.amortis.get(code, 0))
        amorti = self.amortis.get(code, 0) + nouveau
        lignes = [Ligne(k.compte, credit=_exact(comptes, b.valeur))]
        if nouveau:
            lignes.append(Ligne(self.regles.dotation, debit=_exact(comptes, nouveau)))
        if amorti - nouveau:
            lignes.append(Ligne(k.amortissement, debit=_exact(comptes, amorti - nouveau)))
        if b.valeur - amorti:
            lignes.append(Ligne(self.regles.sortie, debit=_exact(comptes, b.valeur - amorti)))
        if b.valeur:
            comptes.ecrire(jour, f"Sortie de {code}", lignes, "Inventaire", auteur)
        self._noter("inventorier", "sortie", code, jour, auteur, motif=motif)

    def _a_sortie(self, code: str, c: dict, jour: date) -> None:
        self.biens[code] = replace(self.biens[code], sorti=jour)
        self.amortis[code] = self.biens[code].valeur

    # --- What waits

    def a_faire(self, jour: date) -> list[tuple[date, str]]:
        """Checks and inventories that fall due within 60 days, or are late."""
        horizon, taches = jour + timedelta(days=60), []
        for b in self.presents(jour):
            for c in self.regles.categories[b.categorie].controles:
                dernier = max((j for n, j in b.controles if n == c["nom"]), default=b.depuis)
                if (limite := c["tous"].fin(dernier, self.calendrier)) <= horizon:
                    taches.append((limite, f"{c['nom']} : {b.nom}, {b.lieu}"))
        if self.regles.inventaire and self.biens:
            dernier = max(self.inventaires, default=min(b.depuis for b in self.biens.values()))
            if (limite := self.regles.inventaire.fin(dernier, self.calendrier)) <= horizon:
                taches.append((limite, "Faire l'inventaire"))
        return sorted(taches)
