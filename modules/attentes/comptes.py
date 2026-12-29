"""The yearly public accounts of France: what the engine expected, frozen beforehand, against what Insee publishes.

The gap on the debt ratio splits exactly. The frozen figures are replaced one by one by the published ones, always in this
order: the year before as revised since, growth, interest, the rest of the deficit, then what the debt gained outside the
deficit, which the engine supposes to be zero. The order matters a little: another one would move some hundredths of a point.
The engine is judged apart, on interest: it is given everything that was published, rates included, and what is still
missing is its own error.
"""

import tomllib
from dataclasses import astuple, dataclass, replace
from datetime import UTC, date, datetime
from pathlib import Path
from statistics import mean

from modules.attentes.mesures import DOSSIER, ecrire_nouveau, marge, nombre, verdict
from modules.dette_publique.dynamique import Depart, Trajectoire, projeter
from modules.dette_publique.recul import hors_deficit
from modules.dette_publique.scenarios import base
from packs.fr import insee, pack, prix

HORIZON = 2030


@dataclass(frozen=True)
class Attendu:
    """M EUR, as computed on the day: an engine that changes later does not move them."""

    pib: float
    dette: float
    deficit: float
    interets: float
    dette_horizon: float  # % of GDP in HORIZON

    @property
    def ratio(self) -> float:
        return self.dette / self.pib


@dataclass(frozen=True)
class Attente:
    annee: int
    fige_le: date
    attendu: Attendu
    depart: Depart
    trajectoire: Trajectoire
    marge_dette: float  # points of GDP
    marge_deficit: float
    auteurs: dict[str, str]  # who made each assumption
    publication: str


@dataclass(frozen=True)
class Publie:
    """M EUR. `dette_avant`, `pib_avant` and `interets_avant` are the year before, as revised since."""

    pib: float
    dette: float
    deficit: float
    interets: float
    dette_avant: float
    pib_avant: float
    interets_avant: float
    taux_long: float
    taux_court: float
    prix: tuple[float, float]  # what indexed debt follows: the year before, then the year; the same figure twice if unknown
    provisoire: bool  # quarterly accounts: the annual ones are not out yet

    @property
    def ratio(self) -> float:
        return self.dette / self.pib

    @property
    def hors_deficit(self) -> float:
        return self.dette - self.dette_avant - self.deficit


def chemin(annee: int) -> Path:
    return DOSSIER / f"comptes-{annee}.toml"


# Freezing


def marges() -> tuple[float, float]:
    """In points of GDP: the debt when it rises by the deficit alone, and a year's deficit judged on its first three quarters."""
    dette = marge(100 * x for x in hors_deficit(pack.charger().apu).values())
    solde, apu = insee.comptes_trimestriels(insee.SOLDE), pack.charger().apu
    ecarts = []
    for a, x in apu.items():
        trimestres = [solde.get(f"{a}-Q{t}") for t in range(1, 5)]
        if None not in trimestres:
            ecarts.append(100 * (sum(trimestres[:3]) * 4 / 3 - sum(trimestres)) / x.pib)
    return dette, marge(ecarts)


def texte(annee: int, jour: date, auteurs: dict[str, str], publication: str) -> str:
    """The file that freezes the engine's expectation for the first projected year, with all it takes to compute it again."""
    depart, t = base("fr", HORIZON)
    if t.annees[0] != annee:
        raise ValueError(f"the projection starts in {t.annees[0]}, not in {annee}")
    projection, n = projeter(depart, t), HORIZON - annee + 1
    a, fin = projection[0], next(x for x in projection if x.annee == HORIZON)
    m_dette, m_deficit = marges()
    champs = ("croissance", "taux_long", "taux_court", "deficit_vise", "indexation")
    lignes = [
        "# Frozen before the publication and never changed since: see modules/attentes/README.md.",
        "",
        f"annee = {annee}",
        f"fige_le = {jour.isoformat()}",
        f'publication = "{publication}"',
        "",
        f"[attendu]  # M€: debt {100 * a.ratio:.1f} % of GDP, deficit {100 * a.deficit:.1f} %; then the debt in {HORIZON}, % of GDP",
        f"pib = {a.pib:.0f}",
        f"dette = {a.dette:.0f}",
        f"deficit = {a.deficit * a.pib:.0f}",
        f"interets = {a.interets:.0f}",
        f"dette_horizon = {100 * fin.ratio:.2f}",
        "",
        "[marges]  # points of GDP that eight past years out of ten did not exceed",
        f"dette = {m_dette:.1f}  # when the debt is supposed to rise by the deficit alone",
        f"deficit = {m_deficit:.1f}  # when a year is judged on its first three quarters",
        "",
        "[auteurs]  # who made each assumption",
        *(f'{k} = "{v}"' for k, v in auteurs.items()),
        "",
        "[depart]  # M€ and fractions",
        *(f"{k} = {v!r}" for k, v in vars(depart).items()),
        "",
        f"[trajectoire]  # {annee} to {HORIZON}; a year without a targeted deficit keeps the primary balance of the last one",
        *(f"{k} = {[x for x in getattr(t, k)[:n] if x is not None]!r}" for k in champs),
    ]
    return "\n".join(lignes) + "\n"


def lire(source: Path | str) -> Attente:
    x = tomllib.loads(source if isinstance(source, str) else source.read_text(encoding="utf-8"))
    t, annees = x["trajectoire"], tuple(range(x["annee"], HORIZON + 1))
    vise = tuple(t["deficit_vise"]) + (None,) * (len(annees) - len(t["deficit_vise"]))
    trajectoire = Trajectoire(
        annees, tuple(t["croissance"]), tuple(t["taux_long"]), tuple(t["taux_court"]), vise, (), tuple(t.get("indexation", ()))
    )
    return Attente(
        x["annee"], x["fige_le"], Attendu(**x["attendu"]), Depart(**x["depart"]), trajectoire,
        x["marges"]["dette"], x["marges"]["deficit"], x["auteurs"], x["publication"],
    )  # fmt: skip


def figer(annee: int, auteurs: dict[str, str], publication: str) -> Path:
    ecrire_nouveau(chemin(annee), texte(annee, datetime.now(UTC).date(), auteurs, publication))
    return chemin(annee)


# Reading what is published


def _annuel(annee: int) -> dict[str, float]:
    """The year in the annual accounts, once the ECB has them: GDP, balance and interest."""
    voulus = {("S1", "B1GQ"): "pib", ("S13", "B9"): "solde", ("S13", "D41"): "interets"}
    return {
        voulus[x["secteur"], x["operation"]]: x["valeur"]
        for x in pack.lire("apu")
        if x["annee"] == annee
        and x["valeur"] is not None
        and (x["secteur"], x["operation"]) in voulus
        and (x["operation"] != "D41" or x["sens"] == "D")
    }


def _taux(nom: str, annee: int) -> float:
    return mean(x["valeur"] for x in pack.lire(nom) if x["annee"] == annee and x["valeur"] is not None) / 100


def _prix(annee: int) -> tuple[float, float]:
    avant, apres = prix.hausse(annee - 1), prix.hausse(annee)
    return (0.0, 0.0) if None in (avant, apres) else (avant, apres)


def _part_indexee() -> float:
    return pack.toml("calibrage.toml")["prix_indexation"]["part_indexee"] / 100


def publie(annee: int) -> Publie | None:
    """None until the debt at the end of the year and the year's balance and interest are all out."""
    fin, avant = (insee.dette_trimestrielle().get(f"{a}-Q4") for a in (annee, annee - 1))
    part = insee.comptes_trimestriels(insee.DETTE_PIB).get(f"{annee}-Q4")
    solde, interets = (insee.somme_annuelle(s, annee) for s in (insee.SOLDE, insee.INTERETS))
    an, precedent = _annuel(annee), _annuel(annee - 1)
    complet = len(an) == 3
    if complet:
        solde, interets = an["solde"], an["interets"]
    if None in (fin, avant, part, solde, interets):
        return None
    return Publie(
        an["pib"] if complet else 100 * fin / part,  # Insee gives the ratio first: GDP is read from it, within 0.05 %
        fin, -solde, interets, avant, precedent["pib"], precedent["interets"],
        _taux("taux", annee), _taux("taux_court", annee), _prix(annee), not complet,
    )  # fmt: skip


# Explaining


def causes(x: Attente, p: Publie) -> dict[str, float]:
    """The gap on the debt ratio, in points of GDP, cause by cause. The sum is the whole gap."""
    a, d = x.attendu, x.depart
    primaire = (a.deficit - a.interets) / a.pib
    etapes = [a.ratio]
    pib = p.pib_avant * a.pib / d.pib
    etapes.append(p.dette_avant / pib + a.interets / a.pib + primaire)
    etapes.append(p.dette_avant / p.pib + a.interets / a.pib + primaire)
    etapes.append((p.dette_avant + p.interets) / p.pib + primaire)
    etapes.append((p.dette_avant + p.deficit) / p.pib)
    etapes.append(p.ratio)
    noms = ("revision", "croissance", "interets", "deficit_hors_interets", "hors_deficit")
    return {nom: 100 * (etapes[i + 1] - etapes[i]) for i, nom in enumerate(noms)}


def causes_interets(x: Attente, p: Publie) -> dict[str, float]:
    """The gap on interest, in M EUR: what was borrowed, the rates, the prices indexed debt follows, the engine's own error.

    An expectation frozen before the engine followed prices supposed, without saying it, that they would add as much as the
    year before.
    """
    depart = replace(
        x.depart, pib=p.pib_avant, dette=p.dette_avant, interets=p.interets_avant,
    )  # fmt: skip

    part, (avant, apres) = _part_indexee(), p.prix

    def interets(long: float, court: float, prix_publies: bool = False) -> float:
        d, indexation = depart, x.trajectoire.indexation[:1]
        if prix_publies:
            d, indexation = replace(depart, indexation=part * avant * depart.dette_precedente), (part * apres,)
        t = Trajectoire(
            (x.annee,), (p.pib / p.pib_avant - 1,), (long,), (court,), (p.deficit / p.pib,), (p.hors_deficit / p.pib,), indexation
        )
        return projeter(d, t)[0].interets

    attendus = interets(x.trajectoire.taux_long[0], x.trajectoire.taux_court[0])
    aux_taux = interets(p.taux_long, p.taux_court)
    calcules = interets(p.taux_long, p.taux_court, prix_publies=True)
    return {
        "montants": attendus - x.attendu.interets,
        "taux": aux_taux - attendus,
        "prix": calcules - aux_taux,
        "calcul": p.interets - calcules,
    }


def suite(x: Attente, p: Publie) -> tuple[float, float]:
    """The debt in HORIZON, % of GDP: as frozen, then moved by what the published year changes, every other assumption kept."""
    if x.trajectoire.deficit_vise[1] is None:
        raise ValueError("the year after the one published needs a targeted deficit")
    a, taux = x.attendu, x.trajectoire.taux_court[0]
    reste = Trajectoire(*(serie[1:] for serie in astuple(x.trajectoire)))

    # What prices added this year does not come back by itself. An expectation that did not follow them only has to forget
    # what they added beyond the year before.
    suivis = x.trajectoire.indexation
    ajout = _part_indexee() * (p.prix[1] - (0.0 if suivis else p.prix[0]))

    def horizon(pib: float, dette: float, interets: float, avant: float, court: float, ajout: float) -> float:
        depart = replace(
            x.depart, annee=x.annee, pib=pib, dette=dette, interets=interets, dette_precedente=avant, taux_court=court,
            indexation=ajout * avant,
        )  # fmt: skip
        return 100 * projeter(depart, reste)[-1].ratio

    # Both start again from the published year, so that starting again does not count as a change.
    change = horizon(p.pib, p.dette, p.interets, p.dette_avant, p.taux_court, ajout)
    change -= horizon(a.pib, a.dette, a.interets, x.depart.dette, taux, suivis[0] if suivis else 0.0)
    return a.dette_horizon, a.dette_horizon + change


CAUSES = {
    "revision": "Révision des comptes de l'année d'avant",
    "croissance": "Croissance du PIB en valeur",
    "interets": "Intérêts versés",
    "deficit_hors_interets": "Déficit hors intérêts",
    "hors_deficit": "Dette prise ou rendue hors déficit, que le moteur suppose nulle",
}


def message(x: Attente, p: Publie | None) -> str:
    """What a reader gets, in Markdown: in the margin or not, why, and what it changes later."""
    a = x.attendu
    titre = f"## Comptes publics {x.annee} de la France : attendu et publié\n\n"
    if p is None:
        return (
            f"{titre}Pas encore publiés. {x.publication}.\n\n"
            f"Attendu depuis le {x.fige_le:%d/%m/%Y} : dette de {nombre(a.dette / 1e3, 0)} Md€, soit {nombre(100 * a.ratio)} % du PIB "
            f"(marge {nombre(x.marge_dette)} point), et déficit de {nombre(100 * a.deficit / a.pib)} % "
            f"(marge {nombre(x.marge_deficit)} point).\n"
        )
    e_dette, e_deficit = 100 * (p.ratio - a.ratio), 100 * (p.deficit / p.pib - a.deficit / a.pib)
    c, ci = causes(x, p), causes_interets(x, p)
    avant, apres = suite(x, p)
    principale = max(c, key=lambda k: abs(c[k]))
    t = [
        f"La dette est {verdict(e_dette, x.marge_dette)} : {nombre(e_dette, signe=True)} point de PIB.",
        f"Le déficit est {verdict(e_deficit, x.marge_deficit)} : {nombre(e_deficit, signe=True)} point.",
        "",
        "| | Attendu | Publié | Écart | Marge |",
        "|---|---:|---:|---:|---:|",
        f"| Dette, % du PIB | {nombre(100 * a.ratio)} | {nombre(100 * p.ratio)} | {nombre(e_dette, signe=True)} | {nombre(x.marge_dette)} |",
        f"| Déficit, % du PIB | {nombre(100 * a.deficit / a.pib)} | {nombre(100 * p.deficit / p.pib)} | {nombre(e_deficit, signe=True)} | {nombre(x.marge_deficit)} |",
        f"| Dette, Md€ | {nombre(a.dette / 1e3)} | {nombre(p.dette / 1e3)} | {nombre((p.dette - a.dette) / 1e3, signe=True)} | |",
        f"| Intérêts, Md€ | {nombre(a.interets / 1e3)} | {nombre(p.interets / 1e3)} | {nombre((p.interets - a.interets) / 1e3, signe=True)} | |",
        "",
        f"**D'où vient l'écart sur la dette**, en points de PIB. Première cause : {CAUSES[principale].lower().replace('pib', 'PIB')}.",
        "",
        *(
            f"- {CAUSES[k]} : {nombre(v, 2, signe=True)}" + (f" (hypothèse : {x.auteurs[k]})" if k in x.auteurs else "")
            for k, v in c.items()
        ),
        "",
        (f"**D'où vient l'écart sur les intérêts**, en Md€ : montants empruntés {nombre(ci['montants'] / 1e3, signe=True)}, "
        f"taux {nombre(ci['taux'] / 1e3, signe=True)}, prix qui relèvent la dette indexée {nombre(ci['prix'] / 1e3, signe=True)}, erreur propre au moteur {nombre(ci['calcul'] / 1e3, signe=True)}."),
        "",
        (f"**Ce que cela change pour {HORIZON}** : {nombre(avant)} % du PIB attendus, {nombre(apres)} % en repartant du chiffre publié, "
        "sans toucher aux autres hypothèses."),
    ]  # fmt: skip
    if p.provisoire:
        t += ["", "Chiffres tirés des comptes trimestriels de l'Insee : les comptes annuels peuvent encore les réviser."]
    return titre + "\n".join(t) + "\n"


def messages() -> dict[str, str]:
    """One message per frozen year."""
    return {f"comptes-{x.annee}": message(x, publie(x.annee)) for x in map(lire, sorted(DOSSIER.glob("comptes-*.toml")))}
