"""`python lancer.py evaluation`: what a reform promised, what was observed, and what cannot be concluded.

python lancer.py evaluation                                   # every evaluation of packs/<country>/evaluations/
python lancer.py evaluation fr/cice                           # one of them in full; a file path works too
python lancer.py evaluation fr/cice regles=regles/evaluation/fr-assemblee-nationale.toml  # other thresholds and due dates
python lancer.py evaluation figer reformes/tva-contre-prime.toml   # freeze what the engine promises for a reform
python lancer.py evaluation comparer emploi_seniors fr 2010 2017   # one country beside the others, before and after
python lancer.py evaluation performance                       # the State's own targets, by mission, and the marks it gives itself
python lancer.py evaluation performance Justice               # one mission, target by target
"""

from datetime import UTC, date, datetime
from pathlib import Path

from modules.branches.nombres import nombre
from modules.dette_publique.scenarios import RACINE
from modules.evaluation.jugement import (
    Jugement,
    Lecture,
    ReglesEvaluation,
    echeances,
    juger,
    lire_regles_evaluation,
)
from modules.evaluation.lecture import SERIES, comparer_pays, en_toml, evaluations, observer, promettre
from modules.evaluation.performance import (
    ATTEINTE,
    Indicateur,
    bilan,
    cibles_deplacees,
    desaccords,
    indicateurs,
    par_mission,
    pays_couverts,
)
from modules.evaluation.promesse import PORTEES, Evaluation, completer, lire_evaluation

REGLES = RACINE / "regles" / "evaluation" / "exemple-evaluation.toml"


def _n(x: float) -> str:
    """As many decimals as the figure needs: two at most, one from 10 upwards."""
    plus = 1 if abs(x) >= 10 else 2
    return nombre(x, next(d for d in range(plus + 1) if d == plus or abs(x - round(x, d)) < 1e-9))


def _valeur(x: float, bas: float | None, haut: float | None) -> str:
    return _n(x) + (f" (de {_n(bas)} à {_n(haut)})" if bas is not None else "")


def _part(x: Lecture) -> str:
    return "" if x.part is None or x.part < 0 else f", soit {nombre(100 * x.part)} % du chemin promis"


def afficher(e: Evaluation, r: ReglesEvaluation, jour: date, rendez_vous: bool) -> None:
    print(f"{e.nom}\nDécidée le {e.decidee_le:%d/%m/%Y}. {e.source}")
    print(f"Seuils : {r.nom}, {r.source}\n")
    for j in juger(e, r, jour):
        p = j.promesse
        print(f"{p.nom} ({PORTEES[p.portee]}) : {j.verdict}")
        depuis = f", depuis {_n(p.depart)}" if p.portee == "niveau" else ""
        print(f"  Promis  : {_valeur(p.cible, p.bas, p.haut)} {p.unite}{depuis}, au {p.echeance:%d/%m/%Y}. {p.source}")
        for x in (*j.etapes, *j.lectures):
            c = x.constat
            quand = f", au {c.jour:%d/%m/%Y}" if x in j.etapes else ""
            print(f"  Constaté : {_valeur(c.valeur, c.bas, c.haut)} {p.unite}{quand}{_part(x)}. {c.methode}, {c.auteur}")
        for reserve in j.reserves:
            print(f"  {reserve}")
    if rendez_vous and (prevues := echeances(e, r)):
        print("\nRendez-vous d'évaluation")
        for x in prevues:
            etat = f"fait le {x.fait_le:%d/%m/%Y}" if x.fait_le else "aucun bilan inscrit dans ce fichier"
            print(f"  {x.nom}, avant le {x.limite:%d/%m/%Y} : {etat}")
    if e.limites:
        print("\nÀ savoir\n" + "\n".join(f"  {x}" for x in e.limites))
    print(f"\nEmpreinte des promesses : {e.empreinte or 'aucune, elles ne sont pas figées'}")


def resumer(r: ReglesEvaluation, jour: date) -> None:
    print("Ce qui était promis, ce qui a été constaté\n")

    def cellule(j: Jugement) -> str:
        return " / ".join(_n(x.constat.valeur) for x in j.lectures) or "aucun"

    for code, e in evaluations().items():
        print(f"{e.nom} ({code})")
        for j in juger(e, r, jour):
            print(f"  {j.promesse.nom:46}{_n(j.promesse.cible):>9} promis, {cellule(j)} constaté : {j.verdict}")
    print("\nUn niveau atteint ou manqué ne dit pas ce que la réforme a changé ; seuls les effets et les coûts la jugent")


def comparer(nom: str, pays: str, debut: int, fin: int) -> None:
    x, (titre, unite) = comparer_pays(nom, pays, debut, fin), SERIES[nom]
    signe = "+" if x.ecart > 0 else ""
    print(f"{titre} ({unite}), de {debut} à {fin}\n")
    print(f"  Changement ici                       {nombre(x.pays, 1):>7}")
    print(f"  Changement moyen ailleurs            {nombre(x.temoins, 1):>7}")
    print(
        f"  Écart                                {signe + nombre(x.ecart, 1):>7}, de {nombre(x.bas, 1)} à {nombre(x.haut, 1)} selon le pays comparé"
    )
    if x.avant is None:
        print(f"  Écart sur les {fin - debut} années d'avant        inconnu, séries trop courtes")
    else:
        print(f"  Écart sur les {fin - debut} années d'avant        {nombre(x.avant, 1):>7}")
    print("  Même calcul pour les autres pays     " + ", ".join(f"{c} {nombre(v, 1)}" for c, v in x.placebos.items()))
    if x.distinct:
        passe = "" if x.avant is None else " et de son passé"
        print(
            f"\nLe pays se distingue des autres{passe}. C'est un indice, pas une preuve : {len(x.placebos)} pays comparés, c'est très peu"
        )
    else:
        print("\nRien à conclure : le même calcul trouve un écart aussi grand sans réforme, avant ou ailleurs")


def _ligne(x: Indicateur) -> str:
    chiffres = [("avant", x.avant), ("cible", x.cible), ("constat", x.constat)]
    lus = ", ".join(f"{nom} {'illisible' if v is None else _n(v)}" for nom, v in chiffres)
    return f"  {x.programme:>4}  {x.nom[:110]} ({x.unite}) : {lus}. {x.avis or 'sans avis'}"


def performance(pays: str, annee: int, mission: str | None) -> int:
    if mission:
        lus = [x for x in indicateurs(pays, annee) if x.mission.lower() == mission.lower()]
        if not lus:
            print("Mission inconnue. Au choix : " + ", ".join(par_mission(pays, annee)))
            return 2
        b = bilan(lus)
        print(
            f"{lus[0].mission}, {annee} : {b.avis[ATTEINTE]} cibles atteintes sur {b.avis.total()} jugées, {b.sans_avis} sans avis\n"
        )
        print("\n".join(_ligne(x) for x in lus))
        return 0
    print(f"Cibles des programmes de l'État en {annee}, selon l'État lui-même\n")
    print(f"{'':66}{'atteintes':>10}{'jugées':>8}{'sans avis':>11}")
    lignes = [
        *sorted(par_mission(pays, annee).items(), key=lambda x: -x[1].part_atteinte),
        ("Ensemble", bilan(indicateurs(pays, annee))),
    ]
    for nom, b in lignes:
        part = f"{nombre(100 * b.part_atteinte)} %" if b.avis.total() else "aucune"
        print(f"{nom[:65]:66}{part:>10}{b.avis.total():>8}{b.sans_avis:>11}")
    ecarts, verifies = desaccords(pays, annee)
    print(
        f"\nRefait à partir des chiffres et du sens publiés, l'avis change pour {len(ecarts)} cibles sur les {verifies} vérifiables"
    )
    print("L'erreur peut venir de l'avis, du sens ou d'un chiffre : à relire une par une")
    print("\n".join(_ligne(x) + f", calcul : {x.calcul}" for x in ecarts[:5]))
    if annee - 1 in pays_couverts()[pays]:
        deplacees, compares = cibles_deplacees(pays, annee)
        faciles = [x for x in deplacees if x.plus_facile]
        print(f"\nCibles de {annee} changées depuis le rapport précédent : {len(deplacees)} sur {compares} comparées")
        print(f"Devenues plus faciles à atteindre : {len(faciles)}")
        for x in faciles:
            print(f"  {x.indicateur.programme:>4}  {x.indicateur.nom[:90]} : de {_n(x.annoncee)} à {_n(x.indicateur.cible)}")
    print("\nAtteindre une cible fixée par soi-même ne dit ni qu'elle était ambitieuse, ni que la politique marche")
    return 0


def lancer_evaluation(options: list[str]) -> int:
    reglages = dict(o.split("=", 1) for o in options if "=" in o)
    options = [o for o in options if "=" not in o]
    if set(reglages) - {"regles", "au", "pays", "annee"}:
        print(__doc__)
        return 2
    try:
        r = lire_regles_evaluation(Path(reglages.get("regles", REGLES)))
        jour = date.fromisoformat(reglages["au"]) if "au" in reglages else datetime.now(UTC).date()
        match options:
            case []:
                resumer(r, jour)
            case ["figer", chemin]:
                print(en_toml(*promettre(Path(chemin)), jour), end="")
            case ["comparer", nom, pays, debut, fin]:
                comparer(nom, pays, int(debut), int(fin))
            case ["performance", *mission] if len(mission) <= 1:
                pays, couverts = reglages.get("pays", "fr"), pays_couverts()
                if pays not in couverts:
                    raise ValueError(f"Pas de rapport de performance pour {pays}. Couverts : {', '.join(couverts)}")
                return performance(pays, int(reglages.get("annee", max(couverts[pays]))), *(mission or [None]))
            case [un]:
                connues = evaluations()
                afficher(
                    connues[un] if un in connues else completer(lire_evaluation(Path(un)), observer),
                    r,
                    jour,
                    "regles" in reglages,
                )
            case _:
                print(__doc__)
                return 2
    except (ValueError, OSError) as e:
        print(e)
        return 2
    return 0
