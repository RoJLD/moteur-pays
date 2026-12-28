"""Read a world scenario and run it: the countries of a file, their shocks, linked or not."""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from modules.dette_publique.dynamique import Reglages
from modules.dette_publique.parametres import ORIGINE
from modules.dette_publique.scenarios import RACINE, base, charger_pack, multiplicateurs
from modules.monde.boucle import Contagion, Emprunt, Monde, Union, relier
from modules.monde.capitaux import Creances
from modules.monde.changes import Changes
from modules.monde.commerce import Matrice
from modules.monde.pays import PaysReduit
from packs.monde import donnees

DEFAUT = RACINE / "scenarios" / "monde" / "relance-allemande.toml"
CHAMPS = {
    "nom",
    "hypothese",
    "ecrite_le",
    "pays",
    "annee_commerce",
    "choc",
    "reference",
    "hypotheses",
    "ajout",
    "canaux",
    "unions",
    "emprunt",
    "change",
}
CANAUX = {
    "commerce": "ce que chaque pays achète aux autres",
    "taux": "le taux d'intérêt commun d'une union monétaire",
    "changes": "ce qu'une monnaie qui bouge fait aux échanges et aux prix",
    "taux_change": "la monnaie d'un pays dont les taux montent gagne sur les autres",
    "contagion": "une part de la hausse des taux d'un pays passe aux taux longs des autres",
    "frein": "une hausse de taux freine l'activité du pays",
}
CAS = ("valeur", "bas", "haut")


@dataclass(frozen=True)
class Reference:
    pays: str
    annees: tuple[int, ...]
    bas: float
    haut: float
    repere: float
    source: str
    url: str


@dataclass(frozen=True)
class Essai:
    nom: str
    hypothese: str
    pays: tuple[str, ...]
    annee_commerce: int
    chocs: dict[str, dict[int, float]]  # chocs[country][year], primary balance in points of GDP
    reference: Reference | None = None
    hypotheses: dict[str, float] = field(default_factory=dict)  # values that replace those of hypotheses/monde.toml
    ajout: str | None = None  # a country outside `pays`, which one check adds to see that nothing else has to change
    canaux: tuple[str, ...] = ("commerce",)
    unions: tuple[str, ...] = ()
    emprunts: dict[str, dict[int, float]] = field(default_factory=dict)  # emprunts[union][year], points of the union's GDP
    cas: str = "valeur"  # which end of each hypothesis's range
    cours: dict[str, dict[int, float]] = field(default_factory=dict)  # cours[currency][year], % away from its path
    chocs_taux: dict[str, dict[int, float]] = field(default_factory=dict)  # chocs_taux[country][year], points of rate


def hypotheses() -> dict:
    return tomllib.loads((RACINE / "hypotheses" / "monde.toml").read_text(encoding="utf-8"))


def lire_essai(chemin: Path) -> Essai:
    x = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if inconnus := set(x) - CHAMPS:
        raise ValueError(f"{chemin.name}: unknown settings: {', '.join(sorted(inconnus))}")
    if not x.get("hypothese"):
        raise ValueError(f"{chemin.name}: write the hypothesis before running the scenario")
    if inconnus := (set(x["pays"]) | set(x.get("choc", {})) | {x.get("ajout", x["pays"][0])}) - set(donnees.registre()):
        raise ValueError(f"{chemin.name}: countries missing from packs/monde/pays.toml: {', '.join(sorted(inconnus))}")
    if inconnus := set(x.get("hypotheses", {})) - set(hypotheses()):
        raise ValueError(f"{chemin.name}: unknown hypotheses: {', '.join(sorted(inconnus))}")
    if inconnus := set(x.get("canaux", ())) - set(CANAUX):
        raise ValueError(f"{chemin.name}: unknown channels: {', '.join(sorted(inconnus))}")
    if inconnus := set(x.get("unions", ())) - set(donnees.unions()):
        raise ValueError(f"{chemin.name}: unions missing from packs/monde/unions.toml: {', '.join(sorted(inconnus))}")
    chocs, chocs_taux = {}, {}
    for code, choc in x.get("choc", {}).items():
        if not choc or set(choc) - {"solde_an", "taux_an"} or code not in x["pays"]:
            raise ValueError(f"{chemin.name}: a shock is `[choc.<country>.solde_an]` or `.taux_an`, for a country of `pays`")
        for nom, ou in (("solde_an", chocs), ("taux_an", chocs_taux)):
            if nom in choc:
                ou[code] = {int(a): v for a, v in choc[nom].items()}
    canaux = set(x.get("canaux", ()))
    if "taux_change" in canaux and "changes" not in canaux:
        raise ValueError(f"{chemin.name}: rates move a currency only with the channel `changes`")
    partagees = [donnees.registre()[c]["monnaie"] for c in x["pays"]]
    if seuls := [c for c in chocs_taux if partagees.count(donnees.registre()[c]["monnaie"]) > 1]:
        raise ValueError(f"{chemin.name}: {', '.join(seuls)} share a currency and have no rate of their own to shock")
    emprunts = {}
    for union, e in x.get("emprunt", {}).items():
        if set(e) != {"montant_an"} or union not in x.get("unions", ()):
            raise ValueError(f"{chemin.name}: a common loan is `[emprunt.<union>.montant_an]`, for a union of `unions`")
        emprunts[union] = {int(a): v for a, v in e["montant_an"].items()}
    cours = {m: {int(a): v for a, v in par_an.items()} for m, par_an in x.get("change", {}).items()}
    connues = {donnees.registre()[c]["monnaie"] for c in x["pays"]}
    if cours and "changes" not in x.get("canaux", ()):
        raise ValueError(f"{chemin.name}: a currency moves only with the channel `changes`")
    if inconnus := set(cours) - connues:
        raise ValueError(f"{chemin.name}: no country of `pays` uses {', '.join(sorted(inconnus))}")
    r = x.get("reference")
    reference = Reference(r["pays"], tuple(r["annees"]), r["bas"], r["haut"], r["repere"], r["source"], r["url"]) if r else None
    return Essai(
        x["nom"], x["hypothese"], tuple(x["pays"]), x["annee_commerce"], chocs, reference, x.get("hypotheses", {}),
        x.get("ajout"), tuple(x.get("canaux", ("commerce",))), tuple(x.get("unions", ())), emprunts, cours=cours, chocs_taux=chocs_taux,
    )  # fmt: skip


def elasticite(essai: Essai, code: str) -> float:
    """The country's own value when the study gives one, else the study's value for all."""
    if "elasticite_importations" in essai.hypotheses:
        return essai.hypotheses["elasticite_importations"]
    valeurs = hypotheses()["elasticite_importations"][essai.cas]
    return valeurs.get(code, valeurs["defaut"])


def calendrier(essai: Essai) -> tuple[int, ...]:
    """The years every country is projected over. One that starts earlier runs its first years alone."""
    communes = set.intersection(*(set(base(code)[1].annees) for code in essai.pays))
    if not communes:
        raise ValueError("the countries share no projected year")
    return tuple(sorted(communes))


def construire(essai: Essai, multiplicateur: float) -> tuple[dict[str, PaysReduit], tuple[int, ...]]:
    """One reduced country per code, and the world's calendar."""
    annees, pays = calendrier(essai), {}
    for code in essai.pays:
        depart, t = base(code)
        choc, taux = essai.chocs.get(code, {}), essai.chocs_taux.get(code, {})
        if hors := (set(choc) | set(taux)) - set(t.annees):
            raise ValueError(f"{code}: no projection for {', '.join(map(str, sorted(hors)))}")
        reglages = Reglages(
            solde_an=tuple(choc.get(a, 0.0) / 100 for a in t.annees) if choc else (),
            taux_an=tuple(taux.get(a, 0.0) / 100 for a in t.annees) if taux else (),
        )
        ouverture, achats = (donnees.ouverture(code, essai.annee_commerce, flux) for flux in ("P6", "P7"))
        court, long = frein(essai)
        pays[code] = PaysReduit(
            depart, t, reglages, multiplicateur, ouverture, elasticite(essai, code), annees, achats, court, long
        )
    return pays, annees


def frein(essai: Essai) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """What a point of the short rate, then of the long rate, takes off GDP year after year, when the channel is on."""
    if "frein" not in essai.canaux:
        return (), ()
    h = hypotheses()["frein_taux_activite"]
    echelle = essai.hypotheses.get("frein_taux_activite", h[essai.cas])
    return tuple(echelle * x for x in h["court"]), tuple(echelle * x for x in h["long"])


def unions(essai: Essai) -> tuple[Union, ...]:
    """The scenario's unions, when the interest rate channel is on."""
    if "taux" not in essai.canaux:
        return ()
    h = hypotheses()["reaction_taux_activite"]
    reaction = essai.hypotheses.get("reaction_taux_activite", h[essai.cas])
    # Activity is a fraction and the reaction is in points per %, so the two hundreds cancel out.
    return tuple(Union(donnees.unions()[u]["nom"], donnees.poids(u, essai.annee_commerce), reaction) for u in essai.unions)


def changes(essai: Essai, annees: tuple[int, ...]) -> Changes | None:
    """The scenario's currencies, when the channel is on. A year the scenario does not name is a year on the path."""
    if "changes" not in essai.canaux:
        return None
    for monnaie, par_an in essai.cours.items():
        if hors := set(par_an) - set(annees):
            raise ValueError(f"{monnaie}: no projection for {', '.join(map(str, sorted(hors)))}")
    h = hypotheses()
    monnaie_de = {c: donnees.registre()[c]["monnaie"] for c in essai.pays}
    cours = {m: [par_an.get(a, 0.0) / 100 for a in annees] for m, par_an in essai.cours.items()}
    if "taux_change" in essai.canaux:
        # Points of rate and % of currency: the hundreds cancel out. Only the scenario's own rises count.
        reaction = essai.hypotheses.get("reaction_change_taux", h["reaction_change_taux"][essai.cas])
        for code, par_an in essai.chocs_taux.items():
            serie = cours.setdefault(monnaie_de[code], [0.0] * len(annees))
            for i, a in enumerate(annees):
                serie[i] += reaction * par_an.get(a, 0.0) / 100
    elasticite_, repercussion = (
        essai.hypotheses.get(nom, h[nom][essai.cas]) for nom in ("elasticite_commerce_change", "repercussion_change_prix")
    )
    ventes, achats = donnees.reste_par_monnaie(list(essai.pays), essai.annee_commerce)
    return Changes(
        monnaie_de,
        {m: tuple(serie) for m, serie in cours.items()},
        ventes,
        achats,
        elasticite_,
        repercussion,
    )


def contagions(essai: Essai, annees: tuple[int, ...]) -> tuple[Contagion, ...]:
    """The countries whose rates the others catch, when the channel is on: those the hypothesis names, if the scenario
    raises their rates. A country that shares the source's currency is spared."""
    if "contagion" not in essai.canaux:
        return ()
    h = hypotheses()["contagion_taux_longs"]
    part = essai.hypotheses.get("contagion_taux_longs", h[essai.cas])
    monnaie = {c: donnees.registre()[c]["monnaie"] for c in essai.pays}
    return tuple(
        Contagion(
            code,
            tuple(par_an.get(a, 0.0) / 100 for a in annees),
            part,
            tuple(c for c in essai.pays if c != code and monnaie[c] == monnaie[code]),
        )
        for code, par_an in essai.chocs_taux.items()
        if code in h["sources"]
    )


def emprunts(essai: Essai, pays: dict[str, PaysReduit], annees: tuple[int, ...]) -> tuple[Emprunt, ...]:
    """Each union's loan. Every member receives and carries its share of the union's GDP; those without a pack do not move.

    The union pays, on each year's borrowing, the average of what its known members pay that year, weighted by their GDP.
    """
    sortie = []
    for union, montants in essai.emprunts.items():
        if hors := set(montants) - set(annees):
            raise ValueError(f"{union}: no projection for {', '.join(map(str, sorted(hors)))}")
        poids = donnees.poids(union, essai.annee_commerce)
        connus = [m for m in poids if m in pays]
        chemins = {m: {a.annee: a for a in pays[m].reference} for m in connus}
        taux = tuple(sum(poids[m] * chemins[m][a].taux_long for m in connus) / sum(poids[m] for m in connus) for a in annees)
        pib = {m: tuple(chemins[m][a].pib for a in annees) for m in connus}
        sortie.append(Emprunt(tuple(montants.get(a, 0.0) / 100 for a in annees), taux, poids, poids, poids, pib))
    return tuple(sortie)


def creances(essai: Essai) -> Creances:
    """Who holds whose public debt among the scenario's countries, the last year the survey and the packs both give."""
    annee, comptes = max(donnees.annees_des_creances()), {}
    for code in essai.pays:
        pack = charger_pack(code)
        comptes[code] = pack.charger(ORIGINE.perimetre_de(pack)).apu[annee]
    # Accounts are in millions of the country's currency, holdings in US dollars.
    dollars = {c: 1e6 / donnees.change(c, annee) for c in essai.pays}
    parts = {
        d: {e: x / (comptes[e].dette * dollars[e]) for e, x in detenu.items()}
        for d, detenu in donnees.creances(list(essai.pays), annee).items()
    }
    tailles = {c: comptes[c].pib * dollars[c] for c in essai.pays}
    return Creances(annee, parts, tailles, {c: comptes[c].dette / comptes[c].pib for c in essai.pays})


def lancer(essai: Essai, liens: bool = True, multiplicateur: float | None = None) -> tuple[Monde, tuple[int, ...], Matrice]:
    m = multiplicateurs()["central"]["valeur"] if multiplicateur is None else multiplicateur
    pays, annees = construire(essai, m)
    matrice = donnees.matrice(list(essai.pays), essai.annee_commerce)
    monde = relier(
        pays, matrice, len(annees), liens, unions(essai), emprunts(essai, pays, annees), changes(essai, annees),
        contagions(essai, annees),
    )  # fmt: skip
    return monde, annees, matrice
