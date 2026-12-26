"""Shocks read from files or named, and results held against published ones."""

import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

from modules.branches.modele import Modele
from modules.branches.prix import Carbone
from modules.branches.scenarios import lire_scenario
from modules.equilibre.modele import HYPOTHESES, Choc, Choix, Equilibre, lire_choix, lire_economie, lire_reactions, resoudre
from packs.ocde_branches import charger, emissions

TOLERANCE = 0.25  # of the published figure


def essayer(pays: str, c: Choix, choc: Choc, annee: int | None = None, aversion: float | None = None) -> Equilibre:
    return resoudre(lire_economie(pays, c.combustion, annee), c, choc, aversion)


def deplaces(q: Equilibre) -> float:
    """Share of jobs that change branch, in %, each job weighing its pay in the starting year."""
    depart = q.economie.travail
    arrivee = [n * x for n, x in zip(depart, q.emplois, strict=True)]
    k = sum(arrivee) / sum(depart)
    return 50 * sum(abs(a / k - b) for a, b in zip(arrivee, depart, strict=True)) / sum(depart)


def depuis_scenario(chemin: Path, pays: str, annee: int | None = None) -> tuple[Choc, str, int | None]:
    """A file of scenarios/branches, read with buyers who react."""
    s = lire_scenario(chemin)
    if s.demande:
        raise ValueError(f"{chemin.name}: a demand is read by `branches`; here, use depense= or investissement=")
    annee = annee or s.annee
    choc, t = Choc(prix_mondiaux=s.prix_importations), s.taxe_carbone
    if t:
        if t.gaz != "GHG" and "GHG" in emissions(pays, annee or lire_economie(pays, lire_choix().combustion).annee):
            raise ValueError(f"{chemin.name}: here a carbon tax bears on every greenhouse gas that the country publishes")
        choc = replace(choc, carbone=t.prix, menages=t.menages, exonerees=t.exonerees)
        if t.frontieres:
            annee = annee or lire_economie(pays, lire_choix().combustion).annee
            contenu = Carbone(Modele(charger(pays, annee)), emissions(pays, annee)).chaine(t.gaz)
            choc = replace(choc, droits={b: t.prix * x / 1e6 for b, x in contenu.items() if x})
    return choc, s.nom, annee


def depuis_reforme(chemin: Path) -> tuple[Choc, str, bool]:
    """(what the reform buys once in full force, its name, whether it also has measures that move nothing here)."""
    from modules.dette_publique.scenarios import base
    from modules.reformes.reforme import chiffree, lire_reforme

    r = chiffree(lire_reforme(chemin))[0]
    montants = {"fonctionnement": 0.0, "investissement": 0.0}
    autres = False
    for p in r.montants(base(r.plan.pays)[1].annees[-1]):
        if p.mesure in montants:
            montants[p.mesure] += p.montant
        else:
            autres = autres or bool(p.montant)
    return Choc(depense=montants["fonctionnement"], investissement=montants["investissement"]), r.plan.nom, autres


def sensibilites(pays: str, choc: Choc, annee: int | None = None) -> list[tuple[str, float, float]]:
    """(name, share of jobs that change branch at each end of the range), the widest first."""
    sortie = [
        (r.nom, *(deplaces(essayer(pays, lire_choix({r.cle: x}), choc, annee)) for x in r.plage))
        for r in lire_reactions().values()
    ]
    return sorted(sortie, key=lambda x: -abs(x[2] - x[1]))


@dataclass(frozen=True)
class Comparaison:
    essai: str
    nom: str
    publie: float
    obtenu: float
    source: str

    @property
    def tenu(self) -> bool:
        return abs(self.obtenu - self.publie) <= TOLERANCE * abs(self.publie)


def comparaisons(pays: str = "fr") -> list[Comparaison]:
    brut = tomllib.loads((HYPOTHESES / "equilibre_publies.toml").read_text(encoding="utf-8"))
    sortie = []
    for x in brut["essais"]:
        reglages = dict(brut["reglages"][x["reglages"]])
        aversion = reglages.pop("aversion", None)
        q = essayer(pays, lire_choix(reglages), Choc(**x["choc"]), aversion=aversion)
        for k in x["chiffres"]:
            if k["mesure"] == "emissions":
                rapport = q.emissions / q.emissions_depart
            else:
                rapport = getattr(q, k["mesure"])
                if "branche" in k:
                    rapport = rapport[q.economie.branches.index(k["branche"])]
            sortie.append(Comparaison(x["nom"], k["nom"], k["publie"], 100 * (rapport - 1), x["source"]))
    return sortie
