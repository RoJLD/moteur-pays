"""Hold aid and trade against what they must equal, what others published, and what happened."""

import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

from modules.aide_commerce.aide import DEBUT_EQUIVALENT, bilan
from modules.aide_commerce.aide import annees as annees_aide
from modules.aide_commerce.episodes import EUROPEENS, SENS, constater, episodes
from modules.aide_commerce.mesures import HYPOTHESES, Mesure, Suites, etendre, lire_mesure, suites, ventes
from packs.aide_commerce.donnees import DECLARANTS, DONATEURS, MONDE, annees_par_produit, par_branche, secteurs, vendu

RACINE = Path(__file__).parents[2]
ESSAIS = RACINE / "scenarios" / "commerce"
PUBLIES = HYPOTHESES.with_name("aide_commerce_publies.toml")
BIENS_CLASSES = 0.95  # share of trade that customs manage to place in a branch


@dataclass(frozen=True)
class Controle:
    nature: str  # "source": figures against others; "calcul": the machine against a published estimate; "fait": what happened
    nom: str
    attendu: str
    obtenu: float
    tenu: bool
    source: str = ""


def _pourcent(s: Suites, mesure: str, m: Mesure) -> float:
    if mesure == "ventes":
        return 100 * ventes(m).variation
    if mesure == "activite":
        return 100 * s.activite
    if mesure == "pib":
        return 100 * (s.ensuite.pib - 1)
    if mesure == "consommation":
        e = s.ensuite.economie
        foyers = e.usages["menages"]
        return 100 * (s.ensuite.consommation - 1) * sum(foyers.total) * (1 + foyers.taxe) / e.pib
    return 100 * s.par_branche[mesure]


def publies() -> list[Controle]:
    """Each study replayed with its own tariffs and reactions."""
    lus = []
    for x in tomllib.loads(PUBLIES.read_text(encoding="utf-8")).values():
        m = lire_mesure(ESSAIS / f"{x['essai']}.toml")
        droits = {b: (0.0, float(t)) for b, t in etendre(x.get("droits_chez_eux", {})).items()}
        m = replace(m, pays=x.get("pays", m.pays), droits_chez_eux=m.droits_chez_eux | droits, reactions=x.get("reactions", {}))
        obtenu = _pourcent(suites(m), x["mesure"], m)
        attendu = f"{x['bas']:g} à {x['haut']:g} %".replace(".", ",").replace("-", "−")
        lus.append(Controle("calcul", x["nom"], attendu, obtenu, x["bas"] <= obtenu <= x["haut"], x["source"]))
    return lus


def sources() -> list[Controle]:
    """The largest gap found, in % or in points, among everything the frozen tables let us recompute."""
    ecarts_part, ecarts_total, ecarts_secteurs = [], [], []
    for pays in DONATEURS:
        for annee in annees_aide(pays):
            b = bilan(pays, annee)
            ecarts_total.append(100 * abs((b.depenses["1015"] + b.depenses["2000"]) / b.total - 1))
            if annee >= DEBUT_EQUIVALENT:
                ecarts_part.append(abs(b.part_calculee - b.part_revenu))
        for annee in (2019, 2021, 2024):
            s = secteurs(pays, annee)
            ecarts_secteurs.append(100 * abs(sum(v for c, v in s.items() if c != "1000") / s["1000"] - 1))
    classes = []
    for iso in DECLARANTS.values():
        for annee in annees_par_produit():
            for a, b in ((iso, MONDE), (MONDE, iso)):
                classes.append(100 * sum(par_branche(a, b, annee).values()) / vendu(a, b, annee))
    return [
        Controle("source", "Aide rapportée au revenu national, contre le taux publié", "0,01 point", max(ecarts_part),
                 max(ecarts_part) <= 0.01, "OCDE, DF_DAC1"),
        Controle("source", "Aide directe et par les organisations, contre le total", "0,1 %", max(ecarts_total),
                 max(ecarts_total) <= 0.1, "OCDE, DF_DAC1"),
        Controle("source", "Aide par secteur, contre le total", "0,1 %", max(ecarts_secteurs), max(ecarts_secteurs) <= 0.1,
                 "OCDE, DF_DAC5"),
        Controle("source", "Part des échanges de biens rangée dans une branche, au moins", f"{100 * BIENS_CLASSES:.0f} %",
                 min(classes), min(classes) >= 100 * BIENS_CLASSES, "OCDE, DF_BIMTS"),
    ]  # fmt: skip


def faits() -> list[Controle]:
    """Did sales to the partner move, against sales elsewhere, the way the text was meant to push them?"""
    lus = []
    for e in episodes().values():
        for pays in EUROPEENS:
            c = constater(e, pays)
            nom = f"{e.nom}, {pays}, {e.avant} à {e.apres}"
            lus.append(Controle("fait", nom, e.attendu, 100 * c.ecart, SENS[e.attendu] * c.ecart > 0, e.source))
    return lus


def controler() -> list[Controle]:
    return sources() + publies() + faits()
