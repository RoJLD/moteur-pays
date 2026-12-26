"""`python lancer.py cout`: what a change of rules costs the public purse, who gains and who loses.

python lancer.py cout                                      # official costings beside what this model finds
python lancer.py cout reformes/regles/prime-doublee.toml   # one change, or several files together

Nobody reacts here: same jobs, same gross wages, same share of people claiming what they are owed.
"""

from dataclasses import dataclass
from functools import cache
from pathlib import Path

from modules.branches.nombres import nombre
from modules.dette_publique.dynamique import projeter
from modules.dette_publique.scenarios import base
from modules.foyers.echantillon import PRESTATIONS, Menage, Resultat, hypotheses, lire_echantillon, recours, resultats, verse
from modules.foyers.epreuves import epreuves
from modules.regles.cas_types import JOUR
from packs.menages import QUINTILES, TYPES

SEUIL = 12.0  # EUR a year under which nobody is counted as gaining or losing
NOMS = {
    "allocations_familiales": "Allocations familiales",
    "complement_familial": "Complément familial",
    "allocation_jeune_enfant": "Allocation de base du jeune enfant",
    "rentree_scolaire": "Allocation de rentrée scolaire",
    "minimum_vieillesse": "Minimum vieillesse",
    "rsa": "RSA",
    "prime_activite": "Prime d'activité",
    "impot": "Impôt sur le revenu",
    "salaries": "Cotisations des salariés, CSG et CRDS",
    "employeurs": "Cotisations des employeurs",
}


@dataclass(frozen=True)
class Cout:
    """A change of rules over a full year. Amounts in millions, positive when they cost the public purse."""

    postes: dict[str, float]
    gagnants: float  # thousands of tax households
    perdants: float
    # {(fifth, kind of family): (thousands of consumption units, benefits gained, tax and contributions saved)}
    groupes: dict[tuple[str, str], tuple[float, float, float]]
    pays: str = "fr"

    @property
    def total(self) -> float:
        return sum(self.postes.values())

    @property
    def points(self) -> float:
        return 100 * self.total / pib(self.pays)

    def par_unite(self, q: str) -> float:
        """EUR a year per consumption unit gained by one fifth of households."""
        siens = [x for (c, _), x in self.groupes.items() if c == q]
        return 1000 * sum(p + i for _, p, i in siens) / sum(u for u, _, _ in siens)

    def mesures(self) -> list[tuple[str, float, tuple[float, ...] | None]]:
        """(measure of the circuit, points of GDP it costs, EUR per unit in each fifth and kind of family).

        Groups that gain and groups that lose come apart, so that a change which balances out still moves money.
        """
        sortie = []
        for i, mesure in enumerate(("prestations", "impot_menages"), 1):
            for signe in (1, -1):
                argent = {k: max(0.0, signe * x[i]) for k, x in self.groupes.items()}
                if sum(argent.values()) > 0.5:
                    points = signe * 100 * sum(argent.values()) / pib(self.pays)
                    sortie.append((mesure, points, tuple(self._cle(argent, q, t) for q in QUINTILES for t in TYPES)))
        if abs(self.postes["employeurs"]) > 0.5:
            sortie.append(("cotisations_employeurs", 100 * self.postes["employeurs"] / pib(self.pays), None))
        return sortie

    def _cle(self, argent: dict[tuple[str, str], float], q: str, t: str) -> float:
        """EUR per unit. A kind of family that the sample does not hold gets the average of its fifth."""
        cases = [(q, t)] if (q, t) in self.groupes else [k for k in self.groupes if k[0] == q]
        return 1000 * sum(argent[k] for k in cases) / sum(self.groupes[k][0] for k in cases)


@cache
def pib(pays: str) -> float:
    """GDP of the year whose rules are read, in millions."""
    return next(a.pib for a in projeter(*base(pays)) if a.annee == JOUR.year)


def disponible(m: Menage, r: Resultat) -> float:
    """Income of a year once benefits are claimed or not, and tax paid."""
    revenus = 12 * (sum(m.salaires) + sum(m.pensions)) + sum(m.autres) + m.capital
    return revenus - r.prelevements_salaries + sum(verse(m, r).values()) - r.impot - r.impot_capital


@cache
def cinquiemes(pays: str = "fr") -> tuple[str | None, ...]:
    """The fifth of each household by income per unit. Adults hosted by others are left out: their hosts' income is unknown."""
    vus = [(disponible(m, r) / m.unites, i) for i, (m, r) in enumerate(zip(lire_echantillon(pays), resultats(pays), strict=True))]
    menages = lire_echantillon(pays)
    vus = sorted(x for x in vus if menages[x[1]].genre != "heberge")
    total, cumul = sum(menages[i].poids for _, i in vus), 0.0
    sortie: list[str | None] = [None] * len(menages)
    codes = list(QUINTILES)
    for _, i in vus:
        sortie[i] = codes[min(4, int(5 * (cumul + menages[i].poids / 2) / total))]
        cumul += menages[i].poids
    return tuple(sortie)


def ecart(m: Menage, a: Resultat, b: Resultat) -> dict[str, float]:
    """What the change costs for one household, by item, in EUR a year."""
    avant, apres = verse(m, a), verse(m, b)
    employeur = (b.cout_employeur - a.cout_employeur) * hypotheses()["part_privee"]["central"]
    return {p: apres[p] - avant[p] for p in PRESTATIONS} | {
        "impot": a.impot + a.impot_capital - b.impot - b.impot_capital,
        "salaries": a.prelevements_salaries - b.prelevements_salaries,
        "employeurs": -employeur,
    }


def cas(m: Menage, a: Resultat, b: Resultat) -> list[tuple[float, float]]:
    """[(share of such households, EUR a year they gain)]. Those who do not claim a benefit are not touched by its change."""
    e = ecart(m, a, b)
    commun = e["impot"] + e["salaries"]
    demandes = {p: max(recours(m, p, a.prestations[p]), recours(m, p, b.prestations[p])) for p in PRESTATIONS if e[p]}
    part = max(demandes.values(), default=0.0)
    return [(1 - part, commun)] + ([(part, commun + sum(e[p] for p in demandes) / part)] if part else [])


def gagne_ou_perd(m: Menage, a: Resultat, b: Resultat) -> tuple[float, float]:
    """Shares of such households that gain, then lose."""
    vus = cas(m, a, b)
    return sum(p for p, x in vus if x > SEUIL), sum(p for p, x in vus if x < -SEUIL)


def chiffrer(pays: str, *reformes: Path, depuis: tuple[Path, ...] = ()) -> Cout:
    """`depuis`: changes already in force before, to compare two of them."""
    menages, avant, apres = lire_echantillon(pays), resultats(pays, *depuis), resultats(pays, *reformes)
    postes = dict.fromkeys(NOMS, 0.0)
    gagnants = perdants = 0.0
    groupes: dict[tuple[str, str], list[float]] = {}
    heberges = [0.0, 0.0]
    for m, a, b, q in zip(menages, avant, apres, cinquiemes(pays), strict=True):
        groupe = groupes.setdefault((q, m.type), [0.0, 0.0, 0.0]) if q else None
        if groupe:
            groupe[0] += m.poids * m.unites
        if a == b:
            continue
        e = ecart(m, a, b)
        for k, x in e.items():
            postes[k] += m.poids * x / 1000
        ou, i = (groupe, 1) if groupe else (heberges, 0)
        ou[i] += m.poids * sum(e[p] for p in PRESTATIONS) / 1000
        ou[i + 1] += m.poids * (e["impot"] + e["salaries"]) / 1000
        plus, moins = gagne_ou_perd(m, a, b)
        gagnants, perdants = gagnants + m.poids * plus, perdants + m.poids * moins
    # Adults hosted by others are spread evenly: each household is as likely as another to host one.
    unites = sum(u for u, _, _ in groupes.values())
    repartis = {k: (u, p + heberges[0] * u / unites, i + heberges[1] * u / unites) for k, (u, p, i) in groupes.items()}
    return Cout(postes, gagnants, perdants, repartis, pays)


def milliards(x: float) -> str:
    return f"{nombre(abs(x) / 1000, 2)} Md€"


def afficher_cout(c: Cout) -> None:
    if not any(abs(x) > 0.5 for x in c.postes.values()):
        print("Ces règles ne changent rien pour les foyers de l'échantillon")
        return
    print(f"Coût pour les finances publiques, sur une année pleine, en euros de {JOUR.year}, si personne ne change de conduite")
    for k, x in c.postes.items():
        if abs(x) > 0.5:
            print(f"  {NOMS[k]:42}{'coûte' if x > 0 else 'rapporte':>9} {milliards(x):>11}")
    print(
        f"  {'Ensemble':42}{'coûte' if c.total > 0 else 'rapporte':>9} {milliards(c.total):>11}"
        f", soit {nombre(abs(c.points), 2)} point de PIB"
    )
    print(f"\nFoyers gagnants : {nombre(c.gagnants / 1000, 1)} millions. Perdants : {nombre(c.perdants / 1000, 1)} millions")
    print("\nMénages, du cinquième le plus modeste au plus aisé, euros par an et par unité de consommation")
    for q, nom in QUINTILES.items():
        print(f"  {nom:42}{nombre(c.par_unite(q)):>9}")


def afficher_epreuves(pays: str) -> None:
    print("Chiffrages officiels, et ce que ce modèle trouve. Aucun n'entre dans le calage de l'échantillon\n")
    for e in epreuves(pays):
        c = chiffrer(pays, *e.reformes, depuis=e.depuis)
        trouve = c.total if e.quoi == "total" else c.gagnants if e.quoi == "gagnants" else c.perdants
        unite = "M€" if e.quoi == "total" else "milliers de foyers"
        signe = "passe" if abs(trouve / e.publie - 1) <= e.tolerance else "ÉCHOUE"
        print(f"[{signe}] {e.nom}\n    publié {nombre(e.publie)} {unite}, trouvé {nombre(trouve)}. {e.source}")
        if e.note:
            print(f"    {e.note}")


def lancer_cout(options: list[str], pays: str = "fr") -> int:
    try:
        if options:
            afficher_cout(chiffrer(pays, *map(Path, options)))
        else:
            afficher_epreuves(pays)
    except (ValueError, OSError) as e:
        print(e)
        return 2
    return 0
