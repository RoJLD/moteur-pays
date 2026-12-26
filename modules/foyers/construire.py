"""Draw the sample and weight it: `python -m modules.foyers.construire`. Takes about a minute; its result is frozen.

Weights stay as close as they can to those of the draw while the published totals are found: this is calibration by raking, as
statistical offices do with their surveys, except that the survey is replaced here by a guess.
"""

import csv
import random
import sys
from math import exp, log

from modules.foyers.echantillon import (
    CHAMPS,
    CONCUBINS,
    FAMILIALES,
    MARIES,
    PACKS,
    SEUL,
    Menage,
    Resultat,
    appliquer,
    hypotheses,
    impot_par_revenu,
    marges,
    recours,
    vers_ligne,
    verse,
)
from modules.regles.cas_types import JOUR, loi_du_pays

TAILLE = 4000
GRAINE = 20261226
SOUPLESSE = 2e-6  # how far a total may be missed when several cannot be found together
Ligne = dict[str, float]


def _salaire(d: random.Random, seul: bool) -> float:
    """Gross, per month over the year. Months without work and part time make the low end thick."""
    x = d.lognormvariate(log(2300 if seul else 2900), 0.45 if seul else 0.55)
    if d.random() < 0.35:
        x *= d.uniform(0.05, 0.95)
    if d.random() < (0.02 if seul else 0.08):
        x *= d.uniform(2, 15)
    return round(x, 2)


def _adulte(d: random.Random, aine: bool, seul: bool, inactivite: float) -> tuple[float, float, int]:
    if aine:
        travaille = d.random() < 0.06
        pension = 0.0 if d.random() < 0.02 else round(d.lognormvariate(log(1450), 0.6), 2)
        return (_salaire(d, seul) if travaille else 0.0, pension, d.randint(65, 90))
    age = d.randint(20, 64)
    if age >= 60 and d.random() < 0.6:
        return 0.0, round(d.lognormvariate(log(1500), 0.5), 2), age
    return (0.0 if d.random() < inactivite else _salaire(d, seul)), 0.0, age


def tirer(code: str = "fr", taille: int = TAILLE) -> list[Menage]:
    d, f = random.Random(GRAINE), marges(code)["familles"]
    aines = f["personnes_seules"] * f["part_seules_65"]
    sans = f["couples"] - sum(f["couples_avec_mineurs"])
    genres = {
        ("seul", SEUL, 0): f["personnes_seules"] - aines + f["parents_seuls_enfants_majeurs"],
        ("aine", SEUL, 0): aines,
        ("aine", MARIES, 0): f["couples_65"],
        ("famille", MARIES, 0): sans - f["couples_65"],
        ("heberge", SEUL, 0): 7500.0,  # the tax households left once the others are counted
        **{("famille", MARIES, i): x for i, x in enumerate(f["couples_avec_mineurs"], 1)},
        **{("famille", SEUL, i): x for i, x in enumerate(f["parents_seuls"], 1)},
    }
    total, menages = sum(genres.values()), []
    for (genre, union, enfants), nombre in genres.items():
        n = max(60, round(taille * nombre / total))
        for _ in range(n):
            u = CONCUBINS if union and genre != "aine" and d.random() < 0.27 else union
            inactif = {"heberge": 0.35, "seul": 0.25}.get(genre, 0.35 if union == SEUL else 0.15)
            adultes = [_adulte(d, genre == "aine", union == SEUL, inactif) for _ in range(2 if union else 1)]
            if genre == "heberge":
                adultes = [(s, p, d.randint(19, 34)) for s, p, _ in adultes]
            if enfants:
                adultes = [(s, 0.0, min(a, 55)) for s, _, a in adultes]
            autres = [round(d.lognormvariate(log(2500), 1.6), 0) if d.random() < 0.35 else 0.0 for _ in adultes]
            if u == MARIES:
                autres = [sum(autres), 0.0]
            aise = sum(s + p for s, p, _ in adultes) > 6000
            capital = (
                round(d.lognormvariate(log(20000 if aise else 800), 1.5), 0) if d.random() < (0.7 if aise else 0.25) else 0.0
            )
            if d.random() < (0.12 if aise else 0.002):  # owners: most of the income above 300,000 EUR is capital
                capital = round(d.lognormvariate(log(250000), 1.0), 0)
            petits = sorted(d.randint(0, 17) for _ in range(enfants + (d.random() < 0.3 if enfants == 4 else 0)))
            modeste = sum(s + p for s, p, _ in adultes) < 1500 * len(adultes)
            grands = 0.0 if genre == "heberge" or adultes[0][2] < 42 else 0.25 if union or enfants else 0.2
            demi_parts = (d.random() < grands) * (2 if union and d.random() < 0.17 else 1)
            menages.append(
                Menage(
                    nombre / n, genre, u, *(tuple(x) for x in zip(*adultes, strict=True)), tuple(petits), tuple(autres), capital,
                    demi_parts, d.random() < (0.9 if modeste else 0.5), d.random() < 0.65,
                )
            )  # fmt: skip
    return menages


def totaux(code: str) -> Ligne:
    """The published totals, incomes brought from their year to today's rules."""
    m, g = marges(code), hypotheses()["croissance_revenus"]["central"]
    f, sortie = m["familles"], {}
    for x in impot_par_revenu(code):
        k = f"{x['au_dessus_de']:.0f}"
        sortie |= {
            f"foyers {k}": x["foyers"] / 1000,
            f"revenu {k}": g * x["revenu_fiscal"],
            f"salariés {k}": x["foyers_salaires"] / 1000,
            f"salaires {k}": g * x["salaires"],
            f"retraités {k}": x["foyers_pensions"] / 1000,
            f"pensions {k}": g * x["pensions"],
        }
    sortie |= {f"couples, {i} enfants": x for i, x in enumerate(f["couples_avec_mineurs"], 1)}
    sortie |= {f"parents seuls, {i} enfants": x for i, x in enumerate(f["parents_seuls"], 1)}
    sortie |= {"couples de 65 ans": f["couples_65"], "seuls de 65 ans": f["personnes_seules"] * f["part_seules_65"]}
    sortie |= {
        "couples sans enfant": f["couples"] - sum(f["couples_avec_mineurs"]) - f["couples_65"],
        "seuls de moins de 65 ans": f["personnes_seules"] * (1 - f["part_seules_65"]) + f["parents_seuls_enfants_majeurs"],
    }
    sortie |= {f"tranche {i}": x for i, x in enumerate(m["taux_marginal"]["foyers"], 1)}
    sortie |= {"capital": g * m["bareme"]["revenus_du_capital"]}
    sortie |= {"majeurs rattachés": m["demi_parts"]["rattaches"], "enfant élevé seul": m["demi_parts"]["eleve_seul"]}
    sortie |= {"concubins": f["concubins"], "moins de 3 ans": f["moins_de_3_ans"]}
    sortie |= {f"rsa {k}": x for k, x in m["rsa"]["foyers"].items()}
    sortie |= {f"prime {k}": x for k, x in m["prime"]["foyers"].items()}
    sortie |= {f"dépense de prime {k}": g * x for k, x in m["prime"]["depense"].items()}
    sortie |= m["prestations_familiales"]["foyers"]
    sortie |= {"impôt au barème": g * m["bareme"]["impot"]}
    return sortie | {"minimum vieillesse": m["minimum_vieillesse"]["foyers"]}


def contribution(m: Menage, r: Resultat, avant: Resultat, seuils: list[float], tranches: list[float]) -> Ligne:
    """What one household of weight 1 (a thousand) adds to each total."""
    x: Ligne = {}

    def ajouter(cle: str, v: float) -> None:
        if v:
            x[cle] = x.get(cle, 0.0) + v

    g = hypotheses()["croissance_revenus"]["central"]
    qui = [(0, 1)] if m.union == MARIES else [(i,) for i in range(len(m.ages))]
    total = sum(m.salaires)
    for (net, _, parts, capital), adultes in zip(r.foyers, qui, strict=True):
        k = f"{max(s for s in seuils if (net + capital) / g >= s):.0f}"
        salaires = r.salaires * sum(m.salaires[i] for i in adultes) / total if total else 0.0
        pensions = 12 * sum(m.pensions[i] for i in adultes)
        ajouter(f"foyers {k}", 1)
        ajouter(f"revenu {k}", (net + capital) / 1000)
        ajouter("capital", capital / 1000)
        ajouter(f"tranche {sum(net / parts >= s for s in tranches)}", 1)
        ajouter(f"salariés {k}", float(salaires > 0))
        ajouter(f"salaires {k}", salaires / 1000)
        ajouter(f"retraités {k}", float(pensions > 0))
        ajouter(f"pensions {k}", pensions / 1000)
    if m.enfants:
        ajouter(f"{'couples' if m.union else 'parents seuls'}, {min(len(m.enfants), 4)} enfants", 1)
    elif m.genre == "aine":
        ajouter("couples de 65 ans" if m.union else "seuls de 65 ans", 1)
    elif m.genre != "heberge":
        ajouter("couples sans enfant" if m.union else "seuls de moins de 65 ans", 1)
    ajouter("concubins", float(m.union == CONCUBINS))
    ajouter("moins de 3 ans", float(any(a < 3 for a in m.enfants)))
    ajouter("majeurs rattachés" if m.union or m.enfants else "enfant élevé seul", float(m.demi_parts > 0))
    for cle, p, regles in (("rsa", "rsa", r), ("prime", "prime_activite", avant)):
        ajouter(f"{cle} {m.situation}", recours(m, p, regles.prestations[p]))
    ajouter(f"dépense de prime {m.situation}", verse(m, avant)["prime_activite"] / 1000)
    for p in FAMILIALES:
        ajouter(p, float(r.prestations[p] > 0))
    ajouter("impôt au barème", r.impot / 1000)
    ajouter("minimum vieillesse", recours(m, "minimum_vieillesse", r.prestations["minimum_vieillesse"]))
    return x


def _resoudre(a: list[list[float]], b: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting."""
    n = len(b)
    a = [[*ligne, v] for ligne, v in zip(a, b, strict=True)]
    for i in range(n):
        p = max(range(i, n), key=lambda j: abs(a[j][i]))
        a[i], a[p] = a[p], a[i]
        for j in range(i + 1, n):
            if f := a[j][i] / a[i][i]:
                a[j] = [x - f * y for x, y in zip(a[j], a[i], strict=True)]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (a[i][n] - sum(a[i][j] * x[j] for j in range(i + 1, n))) / a[i][i]
    return x


def caler(poids: list[float], lignes: list[Ligne], cibles: Ligne, essais: int = 200) -> list[float]:
    """Weights d·exp(λ·x) closest to `poids` that give the targets, by Newton's method on λ."""
    noms = {k: i for i, k in enumerate(cibles)}
    creux = [[(noms[k], v / cibles[k]) for k, v in x.items()] for x in lignes]
    n = len(noms)
    lam = [0.0] * n

    def etat(lam: list[float]) -> tuple[list[float], float]:
        w = [p * exp(min(40.0, sum(lam[i] * v for i, v in x))) for p, x in zip(poids, creux, strict=True)]
        return w, sum(w) - sum(lam) + SOUPLESSE / 2 * sum(v * v for v in lam)

    w, valeur = etat(lam)
    for _ in range(essais):
        gradient = [-1 + SOUPLESSE * v for v in lam]
        h = [[0.0] * n for _ in range(n)]
        for p, x in zip(w, creux, strict=True):
            for i, v in x:
                gradient[i] += p * v
                for j, u in x:
                    h[i][j] += p * v * u
        for i in range(n):
            h[i][i] += SOUPLESSE
        pas = _resoudre(h, gradient)
        baisse = sum(a * b for a, b in zip(pas, gradient, strict=True))
        if baisse < 1e-6:
            break
        t = 1.0
        while True:
            essai = [a - t * b for a, b in zip(lam, pas, strict=True)]
            w2, v2 = etat(essai)
            if v2 <= valeur - 1e-4 * t * baisse or t < 1e-6:
                break
            t /= 2
        lam, w, valeur = essai, w2, v2
    return w


def main(code: str = "fr") -> None:
    menages, loi = tirer(code), loi_du_pays(code)
    prime = loi_du_pays(code, PACKS / code / "foyers" / "prime_2024.toml")
    seuils = [x["au_dessus_de"] for x in impot_par_revenu(code)]
    tranches = [s for s, _ in loi.baremes["impot_revenu"].au(JOUR).contenu]
    lignes = [contribution(m, appliquer(loi, m), appliquer(prime, m), seuils, tranches) for m in menages]
    cibles = totaux(code)
    poids = caler([m.poids for m in menages], lignes, cibles)
    trouve: Ligne = {}
    for p, x in zip(poids, lignes, strict=True):
        for k, v in x.items():
            trouve[k] = trouve.get(k, 0.0) + p * v
    for k, v in cibles.items():
        if abs(trouve.get(k, 0) / v - 1) > 0.01:
            print(f"{k}: {trouve.get(k, 0):.0f} against {v:.0f}", file=sys.stderr)
    with (PACKS / code / "foyers" / "echantillon.csv").open("w", encoding="utf-8", newline="") as f:
        ecrire = csv.writer(f, lineterminator="\n")
        ecrire.writerow(CHAMPS)
        for m, p in zip(menages, poids, strict=True):
            ecrire.writerow((f"{p:.6g}", *vers_ligne(m)[1:]))
    print(f"{len(menages)} households standing for {sum(poids) / 1000:.1f} million")


if __name__ == "__main__":
    main(*sys.argv[1:])
