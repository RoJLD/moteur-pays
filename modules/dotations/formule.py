"""python lancer.py dotations formule [scenario file] [commune=NAME or code] [controles]"""

import tomllib
from importlib import import_module
from pathlib import Path

from modules.dette_publique.controles import Controle, Ligne
from modules.dette_publique.scenarios import RACINE
from modules.dotations.partage import EnveloppeImpossible
from modules.dotations.repartition import Beneficiaire, combien_font_la_moitie, par_taille

SCENARIOS = RACINE / "scenarios" / "dotations"
RECALCUL, DEFAUT = SCENARIOS / "fr-formule-legale-2025.toml", SCENARIOS / "fr-300-millions-par-la-formule.toml"
CHAMPS = {"nom", "hypothese", "ecrite_le", "regles", "variation"}
BORNES = [0, 200, 500, 2000, 3500, 10000, 20000, 50000, 100000]


def lire_regles(nom: str) -> dict:
    return tomllib.loads((RACINE / "regles" / "dotations" / f"{nom}.toml").read_text(encoding="utf-8"))


def lire_essai(chemin: Path) -> dict:
    x = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if inconnus := set(x) - CHAMPS:
        raise ValueError(f"{chemin.name}: unknown settings: {', '.join(sorted(inconnus))}")
    if not x.get("hypothese"):
        raise ValueError(f"{chemin.name}: write the hypothesis before running the scenario")
    if inconnus := set(x.get("variation", {})) - set(lire_regles(x["regles"])["masses"]):
        raise ValueError(f"{chemin.name}: no envelope called {', '.join(sorted(inconnus))}")
    return x


def deplacer_masses(regles: dict, variation: dict[str, float]) -> dict:
    """The same rules with envelopes moved, in millions."""
    return regles | {"masses": {k: m + 1e6 * variation.get(k, 0.0) for k, m in regles["masses"].items()}}


def ecarts(calcule: dict[str, float], verse: dict[str, float], tolerance: float) -> list[str]:
    """Those whose computed amount is further from the one paid than a share of it, and than two euros."""
    tous = {k for k in {*calcule, *verse} if calcule.get(k) or verse.get(k)}
    loin = lambda k: abs(calcule.get(k, 0) - verse.get(k, 0)) > max(2.0, tolerance * verse.get(k, 0))
    return sorted((k for k in tous if loin(k)), key=lambda k: -abs(calcule.get(k, 0) - verse.get(k, 0)))


def points_publies(regles: dict) -> dict[str, float]:
    plats = {}
    for k, v in regles["valeurs_de_point"].items():
        plats |= {f"{k}_{i}": x for i, x in enumerate(v, 1)} if isinstance(v, list) else {k: v}
    return plats


def controler(regles: dict) -> list[Controle]:
    pays = import_module(regles["calcul"])
    toutes, verses = pays.communes(), pays.verses()
    c = pays.calculer(regles, toutes)
    montants, points = [], []
    for p in pays.PARTS:
        tous = {k for k in {*c.montants[p], *verses[p]} if c.montants[p].get(k) or verses[p].get(k)}
        loin = ecarts(c.montants[p], verses[p], 0.01)
        exacts = len(tous) - len(ecarts(c.montants[p], verses[p], 0.0))
        part = 1 - len(loin) / len(tous)
        noms = ", ".join(toutes[k].nom for k in loin[:3])
        note = f"{exacts} sur {len(tous)} à deux euros près" + (f" ; les plus loin : {noms}" if loin else "")
        points_ok = "ok" if part >= 0.95 else "echec"
        montants.append(Ligne(pays.NOMS[p], "95 % des communes à 1 % près", f"{100 * part:.2f} %", points_ok, note))
    for k, publie in points_publies(regles).items():
        ecart = c.points[k] / publie - 1
        etat = "ok" if abs(ecart) < 0.005 else "echec"
        points.append(Ligne(k, f"{publie:.6f}", f"{c.points[k]:.6f}", etat, f"{100 * ecart:+.3f} %"))
    masses = [
        Ligne(pays.NOMS[p], f"{m / 1e6:.3f}", f"{sum(c.montants[p].values()) / 1e6:.3f}", "ok" if abs(sum(c.montants[p].values()) - m) < 2e6 else "echec")
        for p, m in regles["masses"].items()
    ]  # fmt: skip
    return [
        Controle("Montants recalculés contre montants versés", montants),
        Controle("Valeurs de point retrouvées contre celles des notes", points),
        Controle("Enveloppes distribuées, en millions", masses, "calcul"),
    ]


def _beneficiaires(pays, toutes: dict, calcul) -> list[Beneficiaire]:
    return [
        Beneficiaire(k, x.nom, int(x["habitants"]), x["recettes"], {p: calcul.montants[p].get(k, 0.0) for p in pays.PARTS})
        for k, x in toutes.items()
        if x["habitants"] and x["recettes"] > 0
    ]


def essayer(essai: dict) -> tuple[list[Beneficiaire], dict[str, float], object, object]:
    """Each commune, what the change brings it, and the two computations."""
    regles = lire_regles(essai["regles"])
    pays = import_module(regles["calcul"])
    toutes = pays.communes()
    avant = pays.calculer(regles, toutes)
    apres = pays.calculer(deplacer_masses(regles, essai["variation"]), toutes)
    tous, ensuite = _beneficiaires(pays, toutes, avant), _beneficiaires(pays, toutes, apres)
    soldes = {a.code: sum(b.recus.values()) - sum(a.recus.values()) for a, b in zip(tous, ensuite, strict=True)}
    return tous, soldes, avant, apres


def _euros(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


def afficher_commune(regles: dict, mot: str) -> None:
    pays = import_module(regles["calcul"])
    toutes, verses = pays.communes(), pays.verses()
    cherche = mot.casefold().replace("-", " ").strip()
    trouvees = [x for x in toutes.values() if x.code == mot or x.nom.casefold().replace("-", " ") == cherche]
    if not trouvees:
        print(f"Aucune commune de ce nom ou de ce code : {mot}")
        return
    c = pays.calculer(regles, toutes)
    for x in trouvees:
        print(f"{x.nom} ({x.code}), {_euros(x['habitants'])} habitants au sens des dotations, {regles['annee']}")
        print(f"  {'':34}{'recalculé':>14}{'versé':>14}")
        for p in pays.PARTS:
            print(f"  {pays.NOMS[p]:34}{_euros(c.montants[p].get(x.code, 0)):>14}{_euros(verses[p].get(x.code, 0)):>14}")


def afficher(essai: dict) -> None:
    print(f"{essai['nom']}\n\nHypothèse écrite avant l'essai : {essai['hypothese']}\n")
    try:
        tous, soldes, avant, apres = essayer(essai)
    except EnveloppeImpossible as e:
        print(
            f"La loi ne permet pas ce mouvement : une enveloppe de {e.masse / 1e6:.0f} millions, quand les plafonds et les planchers"
        )
        print(f"de chaque commune n'en laissent passer que {e.limite / 1e6:.0f}.")
        return
    print("Solde en millions d'euros")
    print(f"{'habitants':>19}{'communes':>10}{'solde':>9}{'% recettes':>12}{'perdantes':>11}")
    for g in par_taille(tous, soldes, BORNES):
        taille = f"{g.de} à {g.a - 1}" if g.a else f"{g.de} et plus"
        print(
            f"{taille:>19}{g.nombre:10}{g.solde / 1e6:+9.1f}{100 * g.solde / g.recettes:+12.2f}{100 * g.perdants / g.nombre:9.0f} %"
        )
    perdants = [b for b in tous if soldes[b.code] < -0.5]
    forts = [b for b in perdants if soldes[b.code] < -0.01 * b.recettes]
    gagne = sum(m for m in soldes.values() if m > 0)
    print(
        f"\n{len(perdants)} communes sur {len(tous)} perdent ({100 * len(perdants) / len(tous):.0f} %), dont {len(forts)} plus de 1 %."
    )
    print(
        f"{gagne / 1e6:.0f} millions changent de mains ; la moitié des gains va à {combien_font_la_moitie(list(soldes.values()))} communes."
    )
    print("Valeurs de point : " + " ; ".join(f"{k} {avant.points[k]:.3f} puis {v:.3f}" for k, v in apres.points.items() if abs(v / avant.points[k] - 1) > 1e-6))  # fmt: skip
    for titre, ordre in (("Perdent le plus", 1), ("Gagnent le plus", -1)):
        extremes = sorted(tous, key=lambda b: ordre * soldes[b.code] / b.recettes)[:5]
        dits = (f"{b.nom} ({b.habitants} hab., {100 * soldes[b.code] / b.recettes:+.1f} %)" for b in extremes)
        print(f"{titre}, en part des recettes : {' ; '.join(dits)}")
    print("\nMétropole seulement. Personne ne réagit. Maquette, pas un chiffrage.")


def lancer_formule(options: list[str]) -> int:
    commune = next((o.partition("=")[2] for o in options if o.startswith("commune=")), None)
    fichiers = [o for o in options if o != "controles" and not o.startswith("commune=")]
    if len(fichiers) > 1:
        print(__doc__)
        return 2
    essai = lire_essai(Path(fichiers[0]) if fichiers else DEFAUT)
    if commune:
        afficher_commune(lire_regles(essai["regles"]), commune)
    elif "controles" in options or "variation" not in essai:
        signes = {"ok": "passe", "echec": "ÉCHOUE"}
        for c in controler(lire_regles(essai["regles"])):
            print(f"\n{c.nom}")
            for x in c.lignes:
                print(
                    f"  {signes[x.etat]:>7}  {x.objet} : attendu {x.attendu}, obtenu {x.obtenu}"
                    + (f". {x.note}" if x.note else "")
                )
    else:
        afficher(essai)
    return 0
