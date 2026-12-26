"""Bans and tariffs between a country and chosen partners: what is no longer sold, what costs more, and what follows at home.

A measure moves two things. Abroad, partners buy less of our goods. Here, buyers turn from the partner to dearer suppliers, or pay the
tariff. Both are handed to `branches`, which keeps recipes fixed, and to `equilibre`, where everyone has moved.
Only goods are concerned: customs statistics leave services out. Partners bear ISO codes, countries the code of their pack.
"""

import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from functools import cache
from pathlib import Path

from modules.branches.modele import Effet, Modele
from modules.circuit.calage import Reaction
from modules.equilibre.modele import Choc, Choix, Equilibre, lire_choix, lire_economie, resoudre
from packs.aide_commerce.donnees import BIENS, DECLARANTS, MONDE, annees_par_produit, noms, par_branche
from packs.ocde_branches import charger, pays_couverts

HYPOTHESES = Path(__file__).parents[2] / "hypotheses" / "aide_commerce.toml"
TOUS = "tous"  # in a scenario: every branch not named
Droit = tuple[float, float]  # tariff before, tariff after


@cache
def reactions() -> dict[str, Reaction]:
    brut = tomllib.loads(HYPOTHESES.read_text(encoding="utf-8"))
    return {k: Reaction(k, **{**v, "plage": tuple(v["plage"])}) for k, v in brut.items()}


@dataclass(frozen=True)
class Mesure:
    """Shares of trade banned and tariffs, by branch. Rates are shares: 0.1 for 10 %."""

    nom: str
    hypothese: str
    pays: str
    partenaires: tuple[str, ...]
    annee_commerce: int
    annee: int | None = None  # the economy's starting year; None takes the one `equilibre` prefers
    ventes_interdites: dict[str, float] = field(default_factory=dict)
    achats_interdits: dict[str, float] = field(default_factory=dict)
    droits_chez_eux: dict[str, Droit] = field(default_factory=dict)  # on what we sell them
    droits_chez_nous: dict[str, Droit] = field(default_factory=dict)  # on what we buy from them
    reactions: dict[str, float] = field(default_factory=dict)

    def __post_init__(self):
        if self.pays not in DECLARANTS:
            raise ValueError(f"{self.pays}: no trade by product, only for {', '.join(DECLARANTS)}")
        if self.annee_commerce not in annees_par_produit():
            raise ValueError(f"no trade by product in {self.annee_commerce}, only in {', '.join(map(str, annees_par_produit()))}")
        if not self.partenaires or len(set(self.partenaires)) != len(self.partenaires):
            raise ValueError("name each partner once")
        for p in self.partenaires:
            if p in (DECLARANTS[self.pays], MONDE):
                raise ValueError(f"{p} cannot be a partner of {self.pays}")
            par_branche(DECLARANTS[self.pays], p, self.annee_commerce)
        for nom in ("ventes_interdites", "achats_interdits", "droits_chez_eux", "droits_chez_nous"):
            if inconnues := set(getattr(self, nom)) - set(BIENS):
                raise ValueError(f"{nom}: unknown goods {', '.join(sorted(inconnues))}, choose among {', '.join(BIENS)}")
        if any(not 0 <= x <= 1 for t in (self.ventes_interdites, self.achats_interdits) for x in t.values()):
            raise ValueError("a ban is a share between 0 and 1")
        if any(x < 0 for t in (self.droits_chez_eux, self.droits_chez_nous) for d in t.values() for x in d):
            raise ValueError("a tariff cannot be negative")
        if inconnues := set(self.reactions) - set(reactions()):
            raise ValueError(f"unknown choices: {', '.join(sorted(inconnues))}, choose among {', '.join(reactions())}")
        if self.reaction("fournisseurs") <= 1 and self.achats_interdits:
            raise ValueError("`fournisseurs` must exceed 1: below, nothing can stand in for a banned supplier")

    def reaction(self, nom: str) -> float:
        return self.reactions.get(nom, reactions()[nom].valeur)

    def echanges(self, sens: str) -> tuple[dict[str, float], dict[str, float]]:
        """(with the partners, with the whole world), by branch, in millions of dollars. `sens`: ventes or achats."""
        nous = DECLARANTS[self.pays]

        def lire(eux: str) -> dict[str, float]:
            return par_branche(*((nous, eux) if sens == "ventes" else (eux, nous)), self.annee_commerce)

        partenaires = [lire(p) for p in self.partenaires]
        return {b: sum(x[b] for x in partenaires) for b in BIENS}, lire(MONDE)


@dataclass(frozen=True)
class Ventes:
    avant: dict[str, float]  # sold to the partners, in millions of dollars
    apres: dict[str, float]
    monde: dict[str, float]  # sold to the whole world before

    @property
    def variation(self) -> float:
        return sum(self.apres.values()) / sum(self.avant.values()) - 1

    @property
    def demande(self) -> dict[str, float]:
        """Relative change of what the whole world asks from each branch."""
        return {b: (self.apres[b] - self.avant[b]) / self.monde[b] for b in BIENS if self.monde[b] and self.avant[b]}


@dataclass(frozen=True)
class Achats:
    part: dict[str, float]  # the partners' share of what is imported
    prix: dict[str, float]  # relative change of what an import costs its buyer, tariffs included
    droits: dict[str, float]  # tariff collected, against the price paid to foreigners; negative if a tariff goes
    monde: dict[str, float]  # imports from the whole world, in millions of dollars

    @property
    def etranger(self) -> dict[str, float]:
        """Relative change of what foreigners are paid for the same goods."""
        return {b: (1 + p) / (1 + self.droits[b]) - 1 for b, p in self.prix.items()}

    @property
    def surcout(self) -> float:
        """Millions of dollars a year paid to foreigners on top, for the same goods."""
        return sum(self.monde[b] * x for b, x in self.etranger.items())


def ventes(m: Mesure) -> Ventes:
    """The partner's buyers pay the tariff and turn away; banned sales are lost. Selling elsewhere is left to `equilibre`."""
    avant, monde = m.echanges("ventes")
    e = m.reaction("ventes")
    apres = {}
    for b, x in avant.items():
        t0, t1 = m.droits_chez_eux.get(b, (0.0, 0.0))
        apres[b] = x * (1 - m.ventes_interdites.get(b, 0.0)) * ((1 + t1) / (1 + t0)) ** -e
    return Ventes(avant, apres, monde)


def achats(m: Mesure) -> Achats:
    """Price of the mix of foreign suppliers once buyers have turned from the partners to the others."""
    avant, monde = m.echanges("achats")
    s = m.reaction("fournisseurs")
    pente = 1 - s if abs(s - 1) > 1e-6 else 1e-6
    parts, prix, droits = {}, {}, {}
    for b in BIENS:
        if not monde[b]:
            continue
        part = min(1.0, avant[b] / monde[b])
        t0, t1 = m.droits_chez_nous.get(b, (0.0, 0.0))
        garde = part * (1 - m.achats_interdits.get(b, 0.0)) * ((1 + t1) / (1 + t0)) ** pente
        if not (reste := 1 - part + garde):
            raise ValueError(f"{b}: the partners sell all of it, nobody can stand in for them")
        paye = reste ** (1 / pente)
        percu = paye * garde / reste * t1 / (1 + t1) - part * t0 / (1 + t0)
        parts[b], prix[b], droits[b] = part, paye - 1, percu / (paye - percu)
    return Achats(parts, prix, droits, monde)


def choc(m: Mesure, c: Choix) -> Choc:
    """The same measure in the words of `equilibre`."""
    v, a = ventes(m).demande, achats(m)
    # There, a dearer world also helps exporters. Here only our own suppliers get dearer, so that help is taken back.
    demande = {b: (1 + v.get(b, 0.0)) * (1 + a.etranger.get(b, 0.0)) ** -c.exportations - 1 for b in BIENS}

    def utiles(x: Iterable[tuple[str, float]]) -> dict[str, float]:
        return {b: y for b, y in x if abs(y) > 1e-9}

    return Choc(
        droits=utiles(a.droits.items()), prix_mondiaux=utiles(a.etranger.items()), demande_mondiale=utiles(demande.items())
    )


@dataclass(frozen=True)
class Suites:
    """What follows in the country."""

    annee: int
    commandes: Effet  # what lost sales take away from every branch, recipes fixed, in millions of the currency
    activite: float  # the same, against the income of all branches
    tout_de_suite: Equilibre
    ensuite: Equilibre
    par_branche: dict[str, float]  # income lost by each branch against its own, recipes fixed


@cache
def _modele(pays: str, annee: int) -> Modele:
    return Modele(charger(pays, annee))


def suites(m: Mesure) -> Suites:
    if m.pays not in pays_couverts():
        raise ValueError(f"{m.pays}: its branches are not described yet, only those of {', '.join(pays_couverts())}")
    choix = [lire_choix(tout_de_suite=x) for x in (True, False)]
    departs = [lire_economie(m.pays, c.combustion, m.annee) for c in choix]
    annee = departs[0].annee
    modele = _modele(m.pays, annee)
    exporte = modele.t.demande["exportations"]
    perdu = {b: x * exporte[b] for b, x in ventes(m).demande.items() if modele.t.comptes[b].production}
    effet = modele.effet(perdu)
    essais = [resoudre(d, c, choc(m, c)) for d, c in zip(departs, choix, strict=True)]
    revenus = {b: x.valeur_ajoutee for b, x in modele.t.comptes.items()}
    return Suites(
        annee,
        effet,
        sum(effet.valeur_ajoutee.values()) / modele.t.valeur_ajoutee,
        *essais,
        {b: v / revenus[b] for b, v in effet.valeur_ajoutee.items() if revenus[b]},
    )


def variantes(m: Mesure) -> dict[str, Mesure]:
    """The measure with trade answering as little, then as much, as the studies allow."""
    return {
        nom: replace(m, reactions={k: r.plage[i] for k, r in reactions().items()} | m.reactions)
        for i, nom in enumerate(("basse", "haute"))
    }


def etendre(valeurs: dict[str, object]) -> dict:
    """`tous` stands for every branch of goods not named."""
    if TOUS not in valeurs:
        return dict(valeurs)
    reste = {k: v for k, v in valeurs.items() if k != TOUS}
    return dict.fromkeys(BIENS, valeurs[TOUS]) | reste


def _droit(chemin: Path, x: object) -> Droit:
    paire = x if isinstance(x, list) else [0.0, x]
    if len(paire) != 2 or not all(isinstance(y, int | float) for y in paire):
        raise ValueError(f"{chemin.name}: a tariff is a rate, or [before, after]")
    return float(paire[0]), float(paire[1])


def lire_mesure(chemin: Path) -> Mesure:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    simples = {"nom", "hypothese", "pays", "partenaires", "annee_commerce", "annee", "reactions"}
    droits = {"droits_chez_eux", "droits_chez_nous"}
    interdits = {"ventes_interdites", "achats_interdits"}
    if inconnues := set(fiche) - simples - droits - interdits:
        raise ValueError(f"{chemin.name}: unknown {', '.join(sorted(inconnues))}")
    if manquants := {"nom", "hypothese", "pays", "partenaires", "annee_commerce"} - set(fiche):
        raise ValueError(f"{chemin.name}: missing {', '.join(sorted(manquants))}")
    if not (droits | interdits) & set(fiche):
        raise ValueError(f"{chemin.name}: nothing to try, add one of {', '.join(sorted(droits | interdits))}")
    fiche["partenaires"] = tuple(fiche["partenaires"])
    fiche |= {k: {b: _droit(chemin, x) for b, x in etendre(fiche[k]).items()} for k in droits & set(fiche)}
    fiche |= {k: {b: float(x) for b, x in etendre(fiche[k]).items()} for k in interdits & set(fiche)}
    try:
        return Mesure(**fiche)
    except ValueError as e:
        raise ValueError(f"{chemin.name}: {e}") from e


def nommer(partenaires: Iterable[str]) -> str:
    return ", ".join(noms().get(p, p) for p in partenaires)
