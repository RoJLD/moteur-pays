"""python lancer.py dotations [scenario file] [commune=NAME or code] [controles]
python lancer.py dotations formule [scenario file] [commune=NAME or code] [controles]"""

import tomllib
from importlib import import_module
from pathlib import Path

from modules.dette_publique.controles import Controle, Ligne
from modules.dette_publique.scenarios import RACINE
from modules.dotations.repartition import Beneficiaire, combien_font_la_moitie, deplacer, par_taille

DEFAUT = RACINE / "scenarios" / "dotations" / "fr-500-millions-vers-la-perequation.toml"
CHAMPS = {"nom", "hypothese", "ecrite_le", "niveau", "variation"}


def lire_essai(chemin: Path) -> dict:
    x = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if inconnus := set(x) - CHAMPS:
        raise ValueError(f"{chemin.name}: unknown settings: {', '.join(sorted(inconnus))}")
    if not x.get("hypothese"):
        raise ValueError(f"{chemin.name}: write the hypothesis before running the scenario")
    if inconnus := set(x["variation"]) - set(fiche(x["niveau"])["sortes"]):
        raise ValueError(f"{chemin.name}: no grant called {', '.join(sorted(inconnus))}")
    return x | {"variation": {k: 1e6 * v for k, v in x["variation"].items()}}


def fiche(niveau: str) -> dict:
    return tomllib.loads((RACINE / "packs" / niveau / "niveau.toml").read_text(encoding="utf-8"))


def controler(essai: dict) -> list[Controle]:
    lecteur = import_module(fiche(essai["niveau"])["lecteur"])
    tous, publie = lecteur.beneficiaires(), lecteur.total_publie()
    nombre, manque = lecteur.ecartes()
    lus = sum(sum(b.recus.values()) for b in tous)
    ecart = lus + manque - sum(publie.values())
    soldes = deplacer(tous, essai["variation"])
    attendu, obtenu = sum(essai["variation"].values()), sum(soldes.values())
    rien = deplacer(tous, dict.fromkeys(essai["variation"], 0.0))
    return [
        Controle("Addition", [Ligne("Bénéficiaires un à un contre le total déjà figé, en millions", f"{sum(publie.values()) / 1e6:.0f}",
                 f"{(lus + manque) / 1e6:.0f}", "ok" if abs(ecart) < 1e5 else "echec",
                 f"{nombre} écartés faute d'habitants ou de recettes, qui reçoivent {manque / 1e6:.1f} millions")]),
        Controle("Conservation", [Ligne("Ce que tous gagnent ou perdent, en millions", f"{attendu / 1e6:.1f}", f"{obtenu / 1e6:.1f}",
                 "ok" if abs(attendu - obtenu) < 1 else "echec")], "calcul"),
        Controle("Sans changement", [Ligne("Chacun", "ni gain ni perte", "tenu" if not any(rien.values()) else "écart",
                 "echec" if any(rien.values()) else "ok")], "calcul"),
    ]  # fmt: skip


def chercher(tous: list[Beneficiaire], mot: str) -> list[Beneficiaire]:
    cherche = mot.casefold().replace("-", " ").strip()
    return [b for b in tous if b.code == mot or b.nom.casefold().replace("-", " ") == cherche]


def _signe(x: float) -> str:
    return f"{x:+_.0f}".replace("_", " ")


def afficher(essai: dict, commune: str | None = None) -> None:
    e = fiche(essai["niveau"])
    lecteur = import_module(e["lecteur"])
    tous, sortes = lecteur.beneficiaires(), e["sortes"]
    soldes = deplacer(tous, essai["variation"])
    print(f"{essai['nom']}\n")
    if commune:
        trouves = chercher(tous, commune)
        if not trouves:
            print(f"Aucune commune de ce nom ou de ce code : {commune}")
        for b in trouves:
            print(f"{b.nom} ({b.code}), {b.habitants} habitants, {e['annee']}")
            for s, x in sortes.items():
                print(f"  {x['nom']:34}{_signe(b.recus[s]).lstrip('+'):>14} €{b.recus[s] / b.habitants:9.0f} € par habitant")
            print(
                f"  {'Avec ce changement':34}{_signe(soldes[b.code]):>14} €{100 * soldes[b.code] / b.recettes:+9.2f} % des recettes"
            )
        return
    print(f"Hypothèse écrite avant l'essai : {essai['hypothese']}\n")
    print(f"{e['nom']}, {e['annee']}, en euros par habitant ; solde en millions d'euros")
    print(
        f"{'habitants':>19}{'communes':>10}"
        + "".join(f"{s:>13}" for s in sortes)
        + f"{'solde':>9}{'% recettes':>12}{'perdantes':>11}"
    )
    for g in par_taille(tous, soldes, e["tailles"]["bornes"]):
        taille = f"{g.de} à {g.a - 1}" if g.a else f"{g.de} et plus"
        print(f"{taille:>19}{g.nombre:10}" + "".join(f"{g.recus[s] / g.habitants:13.0f}" for s in sortes)
              + f"{g.solde / 1e6:+9.1f}{100 * g.solde / g.recettes:+12.2f}{100 * g.perdants / g.nombre:9.0f} %")  # fmt: skip
    perdants = [b for b in tous if soldes[b.code] < 0]
    forts = [b for b in perdants if soldes[b.code] < -0.01 * b.recettes]
    gagne = sum(m for m in soldes.values() if m > 0)
    print(
        f"\n{len(perdants)} communes sur {len(tous)} perdent ({100 * len(perdants) / len(tous):.0f} %), dont {len(forts)} plus de 1 % de leurs recettes."
    )
    print(
        f"{gagne / 1e6:.0f} millions changent de mains ; la moitié des gains va à {combien_font_la_moitie(list(soldes.values()))} communes."
    )
    for titre, ordre in (("Perdent le plus", 1), ("Gagnent le plus", -1)):
        extremes = sorted(tous, key=lambda b: ordre * soldes[b.code] / b.recettes)[:5]
        dits = (f"{b.nom} ({b.habitants} hab., {100 * soldes[b.code] / b.recettes:+.1f} %)" for b in extremes)
        print(f"{titre}, en part des recettes : {' ; '.join(dits)}")
    print(
        "\nChaque enveloppe bouge en proportion de ce que chacun reçoit aujourd'hui : sans la formule légale (voir `dotations formule`),"
    )
    print("et personne n'entre dans une dotation ni n'en sort. Personne ne réagit. Maquette, pas un chiffrage.")


def lancer_dotations(options: list[str]) -> int:
    if options[:1] == ["formule"]:
        from modules.dotations.formule import lancer_formule

        return lancer_formule(options[1:])
    commune = next((o.partition("=")[2] for o in options if o.startswith("commune=")), None)
    fichiers = [o for o in options if o != "controles" and not o.startswith("commune=")]
    if len(fichiers) > 1:
        print(__doc__)
        return 2
    essai = lire_essai(Path(fichiers[0]) if fichiers else DEFAUT)
    if "controles" not in options:
        afficher(essai, commune)
        return 0
    signes = {"ok": "passe", "echec": "ÉCHOUE"}
    for c in controler(essai):
        for x in c.lignes:
            print(
                f"[{signes[x.etat]}] {c.nom} : {x.objet}, attendu {x.attendu}, obtenu {x.obtenu}"
                + (f". {x.note}" if x.note else "")
            )
    return 0
