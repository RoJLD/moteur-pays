"""How one kind of body keeps its books, as data: its chart of accounts, its budget and who checks what.

Accounts are found by their longest known prefix, so a chart lists only what it needs: 6063 is a 606 unless it says otherwise.
"""

import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path

from modules.reglement import Delai, construire, lire_delai, lire_fiche, lire_part

DOSSIER = Path(__file__).parent / "regles"
DEPENSE, RECETTE, DEUX = "depense", "recette", "deux"
ACTIF, PASSIF, TIERS, CHARGE, PRODUIT, PIED = "actif", "passif", "tiers", "charge", "produit", "pied"
NATURES = {
    ACTIF: "what the body owns",
    PASSIF: "where its money comes from",
    TIERS: "owed to it or by it, depending on the side of the balance",
    CHARGE: "expense of the year",
    PRODUIT: "income of the year",
    PIED: "shown below the accounts, such as volunteer work: it never moves the result",
}
INTERDIT, REPORT, LIBRE = "interdit", "report", "libre"


def prefixe(code: str, table: Iterable[str]) -> str | None:
    """The longest entry of the table that starts the code."""
    return max((p for p in table if code.startswith(p)), key=len, default=None)


@dataclass(frozen=True)
class Section:
    """A part of the budget that must balance by itself."""

    nom: str
    deficit: bool = False  # whether it may be voted with more expenses than income
    excedent: str = INTERDIT  # more income than expenses: never, only up to the surplus carried over, or freely
    report: str | None = None  # chapter that carries over the result of past years

    def __post_init__(self):
        if self.excedent not in (INTERDIT, REPORT, LIBRE):
            raise ValueError(f"unknown rule for a surplus: {self.excedent}")
        if self.excedent == REPORT and not self.report:
            raise ValueError("a surplus limited to the one carried over needs the chapter that carries it")


@dataclass(frozen=True)
class Chapitre:
    nom: str
    section: str
    sens: str = DEUX
    comptes: tuple[str, ...] = ()  # prefixes of the accounts it holds
    ordre: bool = False  # moves amounts inside the books, without any payment; entries must name it
    execute: bool = True  # False for lines that are voted but never paid, such as a transfer between sections

    def __post_init__(self):
        object.__setattr__(self, "comptes", tuple(self.comptes))
        if self.sens not in (DEPENSE, RECETTE, DEUX):
            raise ValueError(f"unknown side: {self.sens}")


@dataclass(frozen=True)
class Couverture:
    """Expenses that some kinds of income must cover by themselves, such as loans repaid without borrowing again."""

    nom: str
    source: str
    section: str  # commitments carried over in this section count too
    depenses: tuple[str, ...]
    ressources: tuple[str, ...]
    diminutions: tuple[str, ...] = ()  # expenses taken off these resources

    def __post_init__(self):
        for champ in ("depenses", "ressources", "diminutions"):
            object.__setattr__(self, champ, tuple(getattr(self, champ)))


@dataclass(frozen=True)
class AvantVote:
    """What may be spent before the budget is voted, as a share of last year's credits."""

    part: Fraction
    autorisation: bool = False  # the assembly must allow it first, and only until the last day to vote

    def __post_init__(self):
        object.__setattr__(self, "part", lire_part(self.part))


@dataclass(frozen=True)
class Virements:
    """Credits the executive may move between chapters without a new vote, once the assembly agrees."""

    part: Fraction  # at most, of the section's real expenses
    exclus: tuple[str, ...] = ()  # chapters it may not touch

    def __post_init__(self):
        object.__setattr__(self, "part", lire_part(self.part))
        object.__setattr__(self, "exclus", tuple(self.exclus))


@dataclass(frozen=True)
class Affectation:
    """Where a surplus must go first: the need of another section."""

    origine: str
    couvre: str
    compte: str


@dataclass(frozen=True)
class Dedie:
    """Income given for one project: what is left at the end of the year is set aside for it."""

    ressources: tuple[str, ...]
    mise_de_cote: str  # expense account
    bilan: str  # where it waits
    reprise: str  # income account, once the project is carried out

    def __post_init__(self):
        object.__setattr__(self, "ressources", tuple(self.ressources))


@dataclass(frozen=True)
class ReglesComptables:
    nom: str
    source: str
    natures: dict[str, str]
    comptes: dict[str, str]
    tresorerie: tuple[str, ...]
    resultat: dict[str, str]  # account for a surplus, `excedent`, and for a deficit, `deficit`
    sections: dict[str, Section]
    chapitres: dict[str, Chapitre]
    contreparties: dict[str, dict[str, str]]  # for each side, budget account to the account of the other party
    monnaie: str = "€"
    decimales: int = 2
    limitatif: bool = False  # whether an expense beyond its chapter is refused, or only reported
    paires: tuple[tuple[str, str], ...] = ()  # chapters that must mirror each other: expense, income
    couvertures: tuple[Couverture, ...] = ()
    avant_vote: dict[str, AvantVote] = field(default_factory=dict)
    hors_avant_vote: tuple[str, ...] = ()  # chapters paid whatever happens, such as loan instalments
    virements: Virements | None = None
    affectation: Affectation | None = None
    dedies: tuple[Dedie, ...] = ()
    delai_paiement: Delai | None = None
    separation: bool = False  # whoever orders an expense cannot pay it
    decouvert: bool = True
    limite_vote: tuple[int, int] | None = None  # month and day, the year of the budget
    limite_comptes: tuple[int, int] | None = None  # month and day, the year after
    flux: str | None = None  # table that turns accounts into flows of the shared ledger, from the root of the repository

    def __post_init__(self):
        def objets(champ, classe):
            lus = {
                k: v if isinstance(v, classe) else construire(classe, v, f"{champ} {k}") for k, v in getattr(self, champ).items()
            }
            object.__setattr__(self, champ, lus)

        def liste(champ, classe):
            lus = tuple(x if isinstance(x, classe) else construire(classe, x, champ) for x in getattr(self, champ))
            object.__setattr__(self, champ, lus)

        objets("sections", Section)
        objets("chapitres", Chapitre)
        objets("avant_vote", AvantVote)
        liste("couvertures", Couverture)
        liste("dedies", Dedie)
        for champ, classe in (("virements", Virements), ("affectation", Affectation)):
            if isinstance(valeur := getattr(self, champ), dict):
                object.__setattr__(self, champ, construire(classe, valeur, champ))
        if isinstance(self.delai_paiement, dict):
            object.__setattr__(self, "delai_paiement", lire_delai(self.delai_paiement, "delai_paiement"))
        for champ in ("tresorerie", "hors_avant_vote"):
            object.__setattr__(self, champ, tuple(getattr(self, champ)))
        object.__setattr__(self, "paires", tuple(tuple(p) for p in self.paires))
        for champ in ("limite_vote", "limite_comptes"):
            if (valeur := getattr(self, champ)) is not None:
                object.__setattr__(self, champ, tuple(valeur))
                date(2001, *valeur)
        self._verifier()

    def _verifier(self) -> None:
        if type(self.decimales) is not int or self.decimales < 0:
            raise ValueError("`decimales` is a whole number")
        if inconnues := set(self.natures.values()) - set(NATURES):
            raise ValueError(f"unknown kinds of account: {', '.join(sorted(inconnues))}")
        if set(self.resultat) != {"excedent", "deficit"}:
            raise ValueError("`resultat` needs `excedent` and `deficit`")
        if not set(self.contreparties) <= {DEPENSE, RECETTE}:
            raise ValueError(f"`contreparties` holds `{DEPENSE}` and `{RECETTE}`")
        cites = [*self.comptes, *self.resultat.values()]
        cites += [c for t in self.contreparties.values() for c in t.values()]
        cites += [c for d in self.dedies for c in (d.mise_de_cote, d.bilan, d.reprise)]
        cites += [self.affectation.compte] if self.affectation else []
        for c in cites:
            self.nature(c)
            self.nom_compte(c)
        for t in self.tresorerie:
            if not any(c.startswith(t) for c in self.comptes):
                raise ValueError(f"`tresorerie`: no account of the chart starts with {t}")
        for code, c in self.chapitres.items():
            if c.section not in self.sections:
                raise ValueError(f"chapter {code}: unknown section {c.section}")
        chapitres = [c for p in self.paires for c in p] + [*self.hors_avant_vote]
        chapitres += self.virements.exclus if self.virements else ()
        chapitres += [s.report for s in self.sections.values() if s.report]
        if inconnus := set(chapitres) - set(self.chapitres):
            raise ValueError(f"unknown chapters: {', '.join(sorted(inconnus))}")
        sections = [c.section for c in self.couvertures] + [*self.avant_vote]
        sections += [self.affectation.origine, self.affectation.couvre] if self.affectation else []
        if inconnues := set(sections) - set(self.sections):
            raise ValueError(f"unknown sections: {', '.join(sorted(inconnues))}")

    # --- Accounts

    def nature(self, compte: str) -> str:
        if (p := prefixe(compte, self.natures)) is None:
            raise ValueError(f"account {compte}: no kind given for it")
        return self.natures[p]

    def nom_compte(self, compte: str) -> str:
        if (p := prefixe(compte, self.comptes)) is None:
            raise ValueError(f"account {compte} is not in the chart")
        return self.comptes[p]

    def connait(self, compte: str) -> bool:
        return prefixe(compte, self.comptes) is not None and prefixe(compte, self.natures) is not None

    def groupe(self, compte: str) -> str:
        """The account of the chart that holds this one: the line where it is shown."""
        return prefixe(compte, self.comptes)

    def de_tresorerie(self, compte: str) -> bool:
        return compte.startswith(self.tresorerie)

    def chapitre(self, compte: str) -> str | None:
        """The chapter of an account, leaving out those an entry must name."""
        table = {p: code for code, c in self.chapitres.items() if not c.ordre for p in c.comptes}
        p = prefixe(compte, table)
        return table[p] if p else None

    def contrepartie(self, sens: str, compte: str) -> str:
        table = self.contreparties.get(sens, {})
        if (p := prefixe(compte, table)) is None:
            raise ValueError(f"account {compte}: no account given for the other party")
        return table[p]

    # --- Amounts, whole numbers of the smallest unit: cents, or yen

    def lire_montant(self, valeur: int | str | Decimal) -> int:
        """An exact amount. A binary number is refused, because 0.1 is not one tenth there."""
        if isinstance(valeur, bool) or not isinstance(valeur, int | str | Decimal):
            raise TypeError(f"write the amount {valeur!r} as a whole number, a decimal or a text")
        try:
            unites = Decimal(valeur).scaleb(self.decimales)
        except InvalidOperation:
            raise ValueError(f"{valeur!r} is not an amount") from None
        if not unites.is_finite() or unites != unites.to_integral_value():
            raise ValueError(f"{valeur} has more than {self.decimales} decimals")
        return int(unites)

    def ecrire_montant(self, unites: int) -> str:
        texte = f"{Decimal(abs(unites)).scaleb(-self.decimales):,.{self.decimales}f}"
        return ("−" if unites < 0 else "") + texte.replace(",", " ").replace(".", ",") + f" {self.monnaie}"


def lire_regles(chemin: Path | str) -> ReglesComptables:
    """Rules from a file, or from the name of one of `modules/comptabilite/regles`."""
    chemin = Path(chemin) if str(chemin).endswith(".toml") else DOSSIER / f"{chemin}.toml"
    return construire(ReglesComptables, lire_fiche(chemin), chemin.name)


def lire_exact(chemin: Path) -> Mapping:
    """A TOML file whose decimal numbers stay exact."""
    return tomllib.loads(chemin.read_text(encoding="utf-8"), parse_float=Decimal)
