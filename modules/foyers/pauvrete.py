"""`python lancer.py pauvrete`: who is poor today, and what a change of rules does to poverty and inequality.

python lancer.py pauvrete                                      # standards of living today, by kind of family
python lancer.py pauvrete reformes/regles/prime-doublee.toml   # one change, or several files together
python lancer.py pauvrete sans=prime_activite                  # if a benefit did not exist
python lancer.py pauvrete controles                            # beside what holders of the real survey publish
"""

from dataclasses import dataclass
from pathlib import Path

from modules.branches.nombres import nombre
from modules.foyers.cout import NOMS
from modules.foyers.echantillon import PACKS, PRESTATIONS
from modules.foyers.niveaux import PAUVRE, Effet, comparer, mesurer, places, publies, retirer

TOLERANCE = 0.25  # of a published effect, as for costings; never less than what its rounding hides


@dataclass(frozen=True)
class Controle:
    nom: str
    unite: str
    publie: float
    obtenu: float
    marge: float
    source: str
    decimales: int = 1

    @property
    def tenu(self) -> bool:
        return abs(self.obtenu - self.publie) <= self.marge


def epreuve(pays: str, cle: str) -> Effet:
    e, dossier = publies(pays)["epreuves"][cle], PACKS / pays / "foyers"
    depuis = tuple(dossier / f for f in e["depuis"])
    return retirer(pays, tuple(e["retirer"]), depuis) if "retirer" in e else comparer(pays, depuis=depuis)


def controles(pays: str = "fr") -> list[Controle]:
    p = publies(pays)
    ensemble, avant = p["ensemble"], mesurer(places(pays))
    sortie = [
        Controle("Taux de pauvreté", "%", ensemble["pauvrete"], avant.pauvrete, 0.5, p["source"]),
        Controle("Indice de Gini", "", ensemble["gini"], avant.gini, 0.01, p["source"], 3),
    ]
    for cle, e in p["epreuves"].items():
        x = epreuve(pays, cle)
        ecart = x.apres.pauvrete - x.avant.pauvrete
        marge = max(0.05, TOLERANCE * abs(e["pauvrete"]))
        sortie.append(Controle(f"{e['nom']} : taux de pauvreté", "point", e["pauvrete"], ecart, marge, e["source"]))
        for i, (publie, obtenu) in enumerate(zip(e.get("par_dixieme", ()), x.par_dixieme, strict=False), 1):
            nom = f"{e['nom']} : dixième {i}, du plus modeste au plus aisé"
            sortie.append(Controle(nom, "€ par an", publie, obtenu, max(5.0, TOLERANCE * abs(publie)), e["source"], 0))
    return sortie


def _signe(x: float, decimales: int) -> str:
    rond = round(x, decimales)
    return nombre(0, decimales) if rond == 0 else ("+" if rond > 0 else "") + nombre(rond, decimales)


def _afficher_etat(pays: str) -> None:
    p, e = publies(pays), mesurer(places(pays))
    print(f"Niveaux de vie d'après les tableaux de {p['annee']}, revenus portés à aujourd'hui")
    print(f"  Médiane : {nombre(e.mediane)} € par an et par unité de consommation")
    print(f"  Seuil de pauvreté, 60 % de la médiane : {nombre(PAUVRE * e.mediane / 12)} € par mois")
    print(f"  Personnes sous ce seuil : {nombre(e.pauvres / 1000, 1)} millions, soit {nombre(e.pauvrete, 1)} %")
    print(
        f"  Indice de Gini : {nombre(e.gini, 3)}. Rapport entre les plus aisés et les plus modestes (D9/D1) : {nombre(e.d9_d1, 1)}\n"
    )
    print("Part de personnes pauvres")
    for t, x in e.par_type.items():
        print(f"  {p['types'][t]['nom']:42}{nombre(x, 1):>7} %")


def afficher_effet(x: Effet, pays: str = "fr") -> None:
    a, b = x.avant, x.apres
    if a == b:
        print("Ces règles ne changent rien aux niveaux de vie")
        return
    total = a.pauvres / a.pauvrete
    print("Effet sur une année pleine, si personne ne change de conduite\n")
    print(f"{'':52}{'Avant':>8}{'Après':>8}{'Écart':>8}")
    print(f"{'Pauvreté, seuil d’avant, % des personnes':52}{nombre(a.pauvrete, 1):>8}{nombre(x.seuil_fixe, 1):>8}"
          f"{_signe(x.seuil_fixe - a.pauvrete, 2):>8}")  # fmt: skip
    print(f"{'Pauvreté, seuil recalculé (définition officielle)':52}{nombre(a.pauvrete, 1):>8}{nombre(b.pauvrete, 1):>8}"
          f"{_signe(b.pauvrete - a.pauvrete, 2):>8}")  # fmt: skip
    print(f"{'Indice de Gini':52}{nombre(a.gini, 3):>8}{nombre(b.gini, 3):>8}{_signe(b.gini - a.gini, 3):>8}")
    print(f"\nAu seuil d'avant : {_signe((x.seuil_fixe - a.pauvrete) * total, 0)} milliers de personnes pauvres")
    print("Le seuil recalculé bouge avec la médiane : aider aussi le milieu peut faire monter le taux officiel")
    print("\nNiveau de vie, du dixième le plus modeste au plus aisé, euros par an")
    print("  " + "".join(f"{_signe(g, 0):>8}" for g in x.par_dixieme))
    print("\nÉcart de pauvreté par type de famille, seuil recalculé, en points")
    for t in a.par_type:
        print(f"  {publies(pays)['types'][t]['nom']:50}{_signe(b.par_type[t] - a.par_type[t], 1):>8}")
    if x.ailleurs > 0.005:
        print(
            f"\n{nombre(100 * x.ailleurs)} % de l'argent touche des adultes hébergés par d'autres : il est réparti également, faute de savoir chez qui"
        )


def afficher_controles(pays: str = "fr") -> None:
    tous, source = controles(pays), ""
    for c in tous:
        if c.source != source:
            source = c.source
            print(f"\n{source}")
        verdict = "passe" if c.tenu else "ÉCHOUE"
        publie, obtenu = (nombre(v, c.decimales) for v in (c.publie, c.obtenu))
        print(f"  [{verdict}] {c.nom} : publié {publie}, obtenu {obtenu} {c.unite}".rstrip())
    print(f"\n{sum(c.tenu for c in tous)} sur {len(tous)}")


def lancer_pauvrete(options: list[str], pays: str = "fr") -> int:
    try:
        if not options:
            _afficher_etat(pays)
        elif options == ["controles"]:
            afficher_controles(pays)
        elif options[0].startswith("sans="):
            noms = tuple(options[0].removeprefix("sans=").split(","))
            if len(options) > 1 or not set(noms) <= set(PRESTATIONS):
                raise ValueError(
                    "Après `sans=`, une ou plusieurs prestations séparées par des virgules : " + ", ".join(PRESTATIONS)
                )
            print("Sans : " + ", ".join(NOMS[n] for n in noms) + "\n")
            afficher_effet(retirer(pays, noms), pays)
        else:
            afficher_effet(comparer(pays, *map(Path, options)), pays)
    except (ValueError, OSError) as e:
        print(e)
        return 2
    return 0
