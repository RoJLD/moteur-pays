"""`python lancer.py reforme`: describe a reform in one file, read what it costs, who gains, and what follows.

python lancer.py reforme                                      # every file of reformes/, side by side
python lancer.py reforme reformes/tva-contre-prime.toml       # one of them, in full
python lancer.py reforme plans/effort-recettes.toml           # a recovery plan is a reform too
"""

from pathlib import Path

from modules.branches.nombres import nombre
from modules.circuit.boucle import boucler, lien
from modules.circuit.commande import raconter_retour
from modules.circuit.economie import lire_economie
from modules.circuit.modele import nommer
from modules.circuit.trimestre import PAR_AN, lire_reglages, nommer_trimestre, raconter
from modules.foyers.cout import afficher_cout
from modules.menages.commande import afficher_effets, decrire
from modules.menages.effets import apres_reactions, au_depart, perdants, pib, resumer
from modules.menages.population import construire
from modules.reformes.reforme import (
    Reforme,
    activite,
    activite_trimestrielle,
    anticipee,
    chiffree,
    lire_reforme,
    reformes,
    selon_la_naissance,
    selon_les_ecoles,
)
from modules.regles.cas_types import afficher_reforme
from modules.regles.commande import lancer_regles

COLONNES = {"pib": "PIB", "emploi": "Emploi", "prix_consommation": "Prix", "solde_public": "Solde public"}


def _signe(x: float, decimales: int = 1) -> str:
    texte = nombre(x, decimales)
    return texte if texte.startswith("−") or round(x, decimales) == 0 else f"+{texte}"


def afficher(r: Reforme) -> None:
    print(f"{r.plan.nom}\nHypothèse écrite avant l'essai : {r.plan.hypothese}")
    entiere, cout = chiffree(r)
    if cout:
        print("\nCe que les nouvelles règles changent pour des ménages types")
        afficher_reforme(r.plan.pays, list(r.regles))
        print()
        afficher_cout(cout)
        if r.plan.mesures:
            print("Les montants de `mesures` s'y ajoutent")
    print()
    afficher_montants(entiere)
    for cas in r.cas:
        print(f"\nCas type : {cas.name}")
        lancer_regles([str(cas)])


def afficher_montants(r: Reforme) -> None:
    pop, eco = construire(r.plan.pays), lire_economie(r.plan.pays)
    annees, etats = activite(r)
    parts = r.montants(annees[-1])
    milliards = pib(pop) / 1e5  # one point of GDP
    print(f"Coût avant toute réaction, en {annees[-1]}, montants de {pop.annee}")
    for p in parts:
        verbe = "coûte" if p.montant >= 0 else "rapporte"
        montant = f"{nombre(abs(p.montant), 2)} point de PIB, {nombre(abs(p.montant) * milliards, 1)} Md€"
        print(f"  {nommer(p.mesure, p.montant)} : {verbe} {montant}{decrire(p)}")
    reste = sum(p.montant for p in parts)
    print(
        f"  Ensemble : {'équilibré' if abs(reste) < 0.005 else ('coûte ' if reste > 0 else 'rapporte ') + nombre(abs(reste) * milliards, 1) + ' Md€'}"
    )
    print("\nActivité et finances publiques, écarts en % (solde et dette en points de PIB)\n")
    print("Année" + "".join(f"{n:>{len(n) + 4}}" for n in COLONNES.values()) + f"{'Dette':>9}{'Taux':>8}")
    retours = boucler(r.plan.pays, etats)
    for e, x in zip(etats, retours, strict=True):
        print(
            f"{x.annee}"
            + " "
            + "".join(f"{_signe(x.pib if c == 'pib' else getattr(e, c), 2):>{len(n) + 4}}" for c, n in COLONNES.items())
            + f"{_signe(x.dette, 2):>9}{_signe(x.taux, 2):>8}"
        )
    print(raconter_retour(retours, boucler(r.plan.pays, etats, lien("haut"))))
    afficher_trimestres(r, annees[0])
    afficher_effets(au_depart(pop, parts), apres_reactions(pop, eco, etats[-1], parts), len(annees))
    print(f"\nLe même plan lu par chaque école, en {annees[-1]} : PIB en %, dette en points")
    print(f"  {'Circuit ci-dessus':34}{_signe(retours[-1].pib):>7}{_signe(retours[-1].dette):>8}")
    print(f"  {'DSGE : chacun anticipe':34}{_signe(anticipee(r)[-1][0]):>7}{'':>8}")
    for nom, (activite_, points) in selon_les_ecoles(r).items():
        print(f"  {nom:34}{_signe(activite_):>7}{_signe(points):>8}")
    print("Les écoles lisent des études ; elles ne savent pas à qui va l'argent, qui ne change donc pas leur réponse")
    print("Le DSGE suppose que chacun remboursera la dette et le sait : il ne dit donc rien de la dette elle-même")
    if r.plan.pays == "fr":
        afficher_naissances(r)


def afficher_trimestres(r: Reforme, premiere: int) -> None:
    print("\nQuand la réforme agit, trimestre par trimestre, chaque étape étant prise un 1er janvier\n")
    try:
        debut, etats = activite_trimestrielle(r)
    except ValueError as e:
        print(f"Pas de lecture par trimestre avec ces [reactions] : {e}")
        return
    print(f"{'':9}" + "".join(f"{n:>{len(n) + 4}}" for n in COLONNES.values()))
    for i, e in enumerate(etats[debut : debut + 12], debut):
        valeurs = "".join(f"{_signe(getattr(e, x), 2):>{len(n) + 4}}" for x, n in COLONNES.items())
        print(f"{nommer_trimestre(premiere, i):9}{valeurs}")
    montrees = lire_reglages()["annees_montrees"]
    print(f"Sur les {montrees} premières années")
    for champ, nom in (("pib", "Activité"), ("emploi", "Emploi")):
        print(
            f"{nom} : {raconter([getattr(e, champ) for e in etats[debut : debut + PAR_AN * montrees]], premiere + debut // PAR_AN)}"
        )
    print("Ce calcul démarre un peu plus lentement que le calcul annuel ci-dessus : leurs moyennes diffèrent un peu")


def afficher_naissances(r: Reforme) -> None:
    effets, points = selon_la_naissance(r)
    print("\nSelon l'année de naissance, sur le reste de la vie, en milliers d'euros par personne, sans réaction de l'activité")
    print("  " + "".join(f"{b:>8}" for b in effets) + "\n  " + "".join(f"{_signe(x / 1000):>8}" for x in effets.values()))
    print(f"  Dette laissée en 2070, si les mesures durent jusque-là : {_signe(points)} points de PIB")


def comparer() -> None:
    print("Réformes de reformes/, dernière année de la projection\n")
    print(f"{'':48}{'PIB':>7}{'Dette':>8}{'Modestes':>10}{'Aisés':>8}{'Groupes perdants':>18}")
    for r in (chiffree(x)[0] for x in reformes().values()):
        pop = construire(r.plan.pays)
        annees, etats = activite(r)
        parts = r.montants(annees[-1])
        par_quintile = resumer(au_depart(pop, parts), "quintile")
        perd = perdants(au_depart(pop, parts))[1]
        fin = boucler(r.plan.pays, etats)[-1]
        valeurs = (fin.pib, fin.dette, par_quintile["QG1"][1], par_quintile["QG5"][1])
        print(
            f"{r.plan.nom[:47]:48}"
            + "".join(f"{_signe(v):>{n}}" for v, n in zip(valeurs, (7, 8, 10, 8), strict=True))
            + f"{nombre(perd):>16} %"
        )
    print(
        "\nPIB en %, dette en points de PIB, puis pouvoir d'achat le premier jour des 20 % les plus modestes et les plus aisés, en %"
    )
    print("Groupes perdants : part des ménages dont le groupe perd plus de 0,1 % de revenu le premier jour")
    print("Une baisse de cotisations va d'abord aux entreprises : elle n'apparaît dans aucun gain du premier jour")


def lancer_reforme(options: list[str]) -> int:
    if len(options) > 1:
        print(__doc__)
        return 2
    try:
        afficher(lire_reforme(Path(options[0]))) if options else comparer()
    except ValueError as e:
        print(e)
        return 2
    return 0
