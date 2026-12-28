"""The State's general operating grant to the communes of mainland France, computed by the legal formula.

The rates are in `regles/dotations/`, the criteria of each commune in `dotations/formule/`. Last year's amounts are inputs:
the law holds most parts between 90 % and 120 % of them. The value of each point is found from the envelope, not read.
"""

from bisect import bisect_right
from dataclasses import dataclass
from functools import cache
from math import log10

from modules.dotations.partage import Partage, partager
from packs.fr.dgf_criteres import DOSSIER

NOMS = {
    "forfaitaire": "Dotation forfaitaire",
    "dsu": "Solidarité urbaine",
    "bourg_centre": "Solidarité rurale, bourg-centre",
    "perequation": "Solidarité rurale, péréquation",
    "cible": "Solidarité rurale, cible",
    "nationale": "Péréquation nationale, principale",
    "majoration": "Péréquation nationale, majoration",
    "ecretement": "Écrêtement de la forfaitaire",
}
PARTS = tuple(p for p in NOMS if p != "ecretement")  # what a commune receives; the skimming is already off the flat grant


@dataclass
class Calcul:
    montants: dict[str, dict[str, float]]  # by part, then by commune; `ecretement` is what the flat grant lost
    points: dict[str, float]
    eligibles: dict[str, set[str]]


@dataclass(frozen=True)
class Commune:
    code: str
    nom: str
    chef_lieu: str
    x: dict[str, float]

    def __getitem__(self, cle: str) -> float:
        return self.x.get(cle, 0.0)

    @property
    def potentiel(self) -> float:
        return self["potentiel_financier"] / self["habitants"] if self["habitants"] else 0.0

    def avant(self, part: str) -> float:
        """What it got last year as an eligible commune. The amounts paid show that a commune born of a merger starts afresh."""
        return 0.0 if self["fusionnee"] or self[f"avant_{part}_garantie"] else self[f"avant_{part}"]

    def parts_avant(self, fraction: str) -> list[float]:
        return [0.0] * 4 if self["fusionnee"] else [self[f"avant_{fraction}_{i}"] for i in range(1, 5)]


@cache
def communes() -> dict[str, Commune]:
    textes = ("code", "nom", "chef_lieu")
    return {
        x["code"]: Commune(*(x[t] for t in textes), {k: float(v) for k, v in x.items() if v and k not in textes})
        for x in DOSSIER.lire_table("criteres")
    }


@cache
def verses() -> dict[str, dict[str, float]]:
    """What each commune was notified, by part."""
    lignes = DOSSIER.lire_table("verses")
    return {p: {x["code"]: float(x[p]) for x in lignes if x[p]} for p in lignes[0] if p != "code"}


def calculer(regles: dict, toutes: dict[str, Commune]) -> Calcul:
    c = Calcul({}, {}, {})
    _forfaitaire(regles, toutes, c)
    _solidarite_urbaine(regles, toutes, c)
    _solidarite_rurale(regles, toutes, c)
    _nationale(regles, toutes, c)
    return c


def _strate(regles: dict, habitants: float) -> int:
    return bisect_right(regles["strates"]["bornes"], habitants)


def _moyenne(regles: dict, x: Commune, quoi: str) -> float:
    return regles["strates"][quoi][_strate(regles, x["habitants"])]


def _coefficient(f: dict, habitants: float) -> float:
    return 1 + f["coefficient_log"] * log10(min(max(habitants, 500), 200000) / 500)


def _forfaitaire(regles: dict, toutes: dict[str, Commune], c: Calcul) -> None:
    f = regles["forfaitaire"]
    seuil = f["seuil"] * f["potentiel_moyen"]
    avant, poids, au_plus = {}, {}, {}
    for k, x in toutes.items():
        gagnes = x["habitants_majores"] - x["avant_habitants_majores"]
        part = gagnes * f["par_habitant"] * _coefficient(f, x["habitants_majores"])
        avant[k] = max(0.0, x["forfaitaire_avant"] + part)
        if x["avant_habitants"] and avant[k]:
            potentiel = x["avant_potentiel_fiscal"] / x["avant_habitants"] / _coefficient(f, x["avant_habitants"])
            if potentiel >= seuil:
                poids[k] = (potentiel / seuil - 1) * x["habitants"]
                au_plus[k] = min(avant[k], max(0.0, f["plafond_recettes"] * x["recettes"]))
    p = partager(regles["masses"]["ecretement"], poids, au_plus=au_plus)
    c.points["ecretement"], c.montants["ecretement"], c.eligibles["ecretement"] = p.valeur, p.montants, set(poids)
    c.montants["forfaitaire"] = {k: m - p.montants.get(k, 0.0) for k, m in avant.items()}


def _nouvelle_rurale(regles: dict, x: Commune) -> bool:
    """Merged communes past the size limit that keep the rural grant. The ministry's own list, read, not computed."""
    return x["habitants"] >= regles["dsr"]["habitants_max"] and bool(x["eligible_perequation"])


def _solidarite_urbaine(regles: dict, toutes: dict[str, Commune], c: Calcul) -> None:
    r, sortie = regles["dsu"], regles["encadrement"]["garantie_de_sortie"]
    montants: dict[str, float] = {}
    groupes, retenues = {}, {}
    fin = float("inf")
    for nom in ("grandes", "petites"):
        g = r[nom]
        groupe = [x for x in toutes.values() if g["de"] <= x["habitants"] < fin]
        fin = g["de"]
        indices = {x.code: _indice_urbain(r, g, x) for x in groupe if x.potentiel <= r["exclusion_potentiel"] * g["potentiel"]}
        for x in groupe:
            if _nouvelle_rurale(regles, x) and not x["avant_dsu"] and x.code not in r["rurales_admises"]:
                indices.pop(x.code, None)
        rangs = {k: i for i, k in enumerate(sorted(indices, key=lambda k: -indices[k]), 1) if i <= g["eligibles"]}
        haut, bas = r["coefficients"]
        poids = {}
        for k, rang in rangs.items():
            x = toutes[k]
            coefficient = haut - (haut - bas) * (rang - 1) / (g["eligibles"] - 1)
            quartiers = (1 + r["qpv"] * x["qpv"] / x["habitants_insee"]) * (1 + r["zfu"] * x["zfu"] / x["habitants_insee"])
            poids[k] = x["habitants"] * indices[k] * min(x["effort_fiscal"], r["effort_max"]) * coefficient * quartiers
        groupes[nom] = poids
        retenues[nom] = {k for k in poids if toutes[k]["avant_dsu"] > toutes[k]["avant_dsu_garantie"]}
        montants |= {k: poids[k] * g["valeur_nouvelles"] for k in poids if k not in retenues[nom]}
    eligibles = {k for p in groupes.values() for k in p}
    for k, x in toutes.items():
        if k not in eligibles and x["avant_dsu"] > x["avant_dsu_garantie"]:
            passee_sous = x["habitants"] < r["petites"]["de"]
            montants[k] = (r["garantie_population"] if passee_sous else sortie) * x["avant_dsu"]
    acquis = {k: toutes[k]["avant_dsu"] for r_ in retenues.values() for k in r_}
    reste = regles["masses"]["dsu"] - sum(montants.values()) - sum(acquis.values()) - _garanties_anciennes(toutes, eligibles)
    if reste < 0:
        raise ValueError("the urban grant is less than what is promised to those who already had it")
    habitants = {nom: sum(toutes[k]["habitants"] for k in retenues[nom]) for nom in groupes}
    for nom, poids in groupes.items():
        p = partager(reste * habitants[nom] / sum(habitants.values()), {k: poids[k] for k in retenues[nom]})
        c.points[f"progression_{nom}"] = p.valeur
        montants |= {k: acquis[k] + m for k, m in p.montants.items()}
    c.montants["dsu"], c.eligibles["dsu"] = montants, eligibles


def _garanties_anciennes(toutes: dict[str, Commune], eligibles: set[str]) -> float:
    """Guarantees that last several years, granted before last year: their first year is not published, so they are left out."""
    return sum(verses()["dsu"].get(k, 0.0) for k, x in toutes.items() if k not in eligibles and x["avant_dsu_garantie"])


def _indice_urbain(r: dict, g: dict, x: Commune) -> float:
    p = r["poids"]
    return (
        p["potentiel"] * g["potentiel"] / x.potentiel
        + p["logements_sociaux"] * x["logements_sociaux"] / x["logements"] / g["logements_sociaux"]
        + p["aides_logement"] * x["aides_logement"] / x["logements"] / g["aides_logement"]
        + p["revenu"] * g["revenu"] / (x["revenu"] / x["habitants_insee"])
    )


def _bourg_centre(r: dict, x: Commune, toutes: dict[str, Commune], rurale: bool) -> bool:
    habitants, limite = x["habitants_plafonnes"], r["habitants_max"]
    unite = x["unite_urbaine"]
    grande_unite = x["unite_du_chef_lieu"] or (
        unite and (unite >= r["unite_urbaine_part"] * x["unite_urbaine_departement"] or unite > r["unite_urbaine_habitants"])
    )
    if not habitants or grande_unite or x.potentiel > r["potentiel_max"] * r["potentiel_moyen"]:
        return False
    if habitants >= limite and not rurale:
        return bool(x["chef_lieu_arrondissement"]) and habitants <= r["habitants_chef_lieu_arrondissement"]
    if x["bureau_centralisateur"] or x.chef_lieu == x.code:
        return True
    chef = toutes.get(x.chef_lieu)
    return x["part_canton"] >= r["part_canton"] and not (chef and chef["habitants"] > limite)


def _solidarite_rurale(regles: dict, toutes: dict[str, Commune], c: Calcul) -> None:
    r, bornes = regles["dsr"], regles["encadrement"]
    tenue = (bornes["plancher"], bornes["plafond"])
    limite = r["habitants_max"]
    rurales = {k for k, x in toutes.items() if x["habitants"] < limite or _nouvelle_rurale(regles, x)}
    strate = lambda x: _strate(regles, min(x["habitants"], limite - 1))
    moyen = {k: regles["strates"]["potentiel_financier"][strate(toutes[k])] for k in rurales}
    bourgs = {k for k, x in toutes.items() if _bourg_centre(r, x, toutes, k in rurales and x["habitants"] >= limite)}
    pauvres = {k for k in rurales if toutes[k].potentiel < r["potentiel_max"] * moyen[k]}

    def zone(x: Commune, fraction: str) -> float:
        return r["frr"][fraction] if x["frr"] else 1.0

    poids = {
        k: min(x["habitants_plafonnes"], limite)
        * max(0.0, 2 - x.potentiel / r["potentiel_moyen"])
        * min(x["effort_fiscal"], r["effort_max"])
        * zone(x, "bourg_centre")
        for k in bourgs
        for x in (toutes[k],)
    }
    sorties = {
        k: bornes["garantie_de_sortie"] * x.avant("bourg_centre")
        for k, x in toutes.items()
        if x.avant("bourg_centre") and k not in bourgs
    }
    avant = {k: toutes[k].avant("bourg_centre") for k in bourgs}
    p = partager(regles["masses"]["bourg_centre"] - sum(sorties.values()), poids, avant, *tenue)
    c.points["bourg_centre"], c.montants["bourg_centre"], c.eligibles["bourg_centre"] = p.valeur, p.montants | sorties, bourgs

    def indice(k: str) -> float:
        x, q = toutes[k], r["cible_poids"]
        if not x.potentiel or not x["revenu_3_ans"]:
            return 0.0
        revenu = regles["strates"]["revenu"][strate(x)]
        return q["potentiel"] * moyen[k] / x.potentiel + q["revenu"] * revenu / x["revenu_3_ans"]

    candidates = {k for k in pauvres | (bourgs & rurales) if indice(k)}
    cibles = set(sorted(candidates, key=lambda k: -indice(k))[: r["cible_nombre"]])
    for fraction, eligibles in (("perequation", pauvres), ("cible", cibles)):
        avant_total = {k: sum(x.parts_avant(fraction)) for k, x in toutes.items()}
        sorties = {}
        if fraction == "cible":
            sorties = {k: bornes["garantie_de_sortie"] * m for k, m in avant_total.items() if m and k not in eligibles}
        masse = regles["masses"][fraction] - sum(sorties.values())
        morceaux = []
        for i, part in enumerate(r["parts"]):
            poids = {k: _poids_rural(r, toutes[k], moyen[k], limite)[i] * zone(toutes[k], fraction) for k in eligibles}
            avant = {k: toutes[k].parts_avant(fraction)[i] for k in eligibles}
            morceaux.append(partager(part * masse, poids, avant, *tenue))
            c.points[f"{fraction}_{i + 1}"] = morceaux[-1].valeur
        # A part that was nil last year is free, but the whole is held; what that saves is spread over everyone.
        totaux = {k: sum(m.montants[k] for m in morceaux) for k in eligibles}
        totaux = {
            k: min(m, bornes["plafond"] * a) if (a := sum(toutes[k].parts_avant(fraction))) else m for k, m in totaux.items()
        }
        ajuste = masse / sum(totaux.values())
        c.montants[fraction] = {k: ajuste * m for k, m in totaux.items()} | sorties
        c.eligibles[fraction] = eligibles


def _poids_rural(r: dict, x: Commune, moyen: float, limite: int) -> tuple[float, float, float, float]:
    habitants = min(x["habitants"], limite)
    hectare = x["potentiel_financier"] / x["hectares"] if x["hectares"] else 0.0
    return (
        habitants * max(0.0, 2 - x.potentiel / moyen) * min(x["effort_fiscal"], r["effort_max"]),
        x["voirie"] * (2 if x["montagne"] or x["ile"] else 1),
        x["enfants"],
        habitants * max(0.0, 2 - hectare / r["potentiel_hectare"]),
    )


def _porte(r: dict, x: Commune, potentiel: float, effort: float) -> float:
    """The best way into the main part: 1 for the full amount, one half for a middling tax effort, 0 when shut."""
    if x["habitants"] and not x["effort_fiscal"]:
        return 0.0  # no direct tax at all: paid by another rule
    if potentiel < r["potentiel_max"] and (effort > 1 or x["taux_cfe"] >= r["taux_cfe"]):
        return 1.0
    if x["habitants"] >= 10000 and potentiel <= r["grande_potentiel_max"] and effort > r["effort_min"]:
        return 1.0
    return 0.5 if potentiel < r["potentiel_max"] and effort >= r["effort_min"] else 0.0


def _nationale(regles: dict, toutes: dict[str, Commune], c: Calcul) -> None:
    r, bornes = regles["dnp"], regles["encadrement"]
    tenue = (bornes["plancher"], bornes["plafond"])
    potentiels = {k: x.potentiel / _moyenne(regles, x, "potentiel_financier") for k, x in toutes.items()}
    portes = {}
    for k, x in toutes.items():
        if x["habitants"] and (q := _porte(r, x, potentiels[k], x["effort_fiscal"] / _moyenne(regles, x, "effort_fiscal"))):
            portes[k] = q

    def sorties(part: str, eligibles: set[str]) -> dict[str, float]:
        m = {k: bornes["garantie_de_sortie"] * toutes[k].avant(part) for k in toutes if k not in eligibles}
        return {k: v for k, v in m.items() if v > r["versement_min"]}

    def servir(masse: float, poids: dict[str, float], part: str) -> Partage:
        """Sums too small to be paid go back to the others."""
        while True:
            p = partager(masse, poids, {k: toutes[k].avant(part) for k in poids}, *tenue)
            grands = {k: v for k, v in poids.items() if p.montants[k] > r["versement_min"]}
            if len(grands) == len(poids):
                return p
            poids = grands

    s = r["sans_fiscalite"]
    sans_impot = {
        k: s["moyenne"] * s["en_groupement" if x["regime_groupement"] else "isolee"] * x["habitants"]
        for k, x in toutes.items()
        if x["habitants"] and not x["effort_fiscal"]
    }
    grandes = {k for k in portes if toutes[k]["habitants"] >= r["grandes"]}
    masse_grandes = r["par_habitant_avant"] * sum(toutes[k]["habitants"] for k in grandes)
    dehors = sorties("nationale", set(portes) | set(sans_impot))
    masse = regles["masses"]["nationale"] - masse_grandes - sum(sans_impot.values()) - sum(dehors.values())
    montants = dehors | sans_impot
    for nom, groupe, m in (("200000_et_plus", grandes, masse_grandes), ("moins_de_200000", set(portes) - grandes, masse)):
        poids = {k: (r["potentiel_max"] - potentiels[k]) * toutes[k]["habitants"] * portes[k] for k in groupe}
        p = servir(m, poids, "nationale")
        c.points[f"nationale_{nom}"] = p.valeur
        montants |= p.montants
    c.montants["nationale"], c.eligibles["nationale"] = montants, set(portes) | set(sans_impot)

    ecarts = {
        k: 1 - toutes[k]["post_tp"] / _moyenne(regles, toutes[k], "produits_post_tp") for k in {*portes, *sans_impot} - grandes
    }
    eligibles = {k for k, e in ecarts.items() if e > 1 - r["post_tp_max"]}
    dehors = sorties("majoration", eligibles)
    poids = {k: ecarts[k] * toutes[k]["habitants"] for k in eligibles}
    p = servir(regles["masses"]["majoration"] - sum(dehors.values()), poids, "majoration")
    c.points["majoration"] = p.valeur
    c.montants["majoration"], c.eligibles["majoration"] = p.montants | dehors, eligibles
