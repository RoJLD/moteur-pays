"""python lancer.py monde [scenario file] [controles]"""

from dataclasses import replace
from pathlib import Path

from modules.dette_publique.scenarios import charger_pack, multiplicateurs
from modules.monde.commerce import RESTE
from modules.monde.controles import controler, effet
from modules.monde.essai import CANAUX, DEFAUT, Essai, hypotheses, lancer, lire_essai

SIGNES = {"ok": "passe", "echec": "ÉCHOUE", "absent": "à venir", "partiel": "incomplet"}


def afficher_essai(essai: Essai) -> None:
    central = multiplicateurs()["central"]["valeur"]
    monde, annees, matrice = lancer(essai, multiplicateur=central)
    seul = lancer(essai, liens=False, multiplicateur=central)[0]
    reference = lancer(replace(essai, chocs={}), liens=False, multiplicateur=central)[0]
    print(f"{essai.nom}\nHypothèse écrite avant l'essai : {essai.hypothese}\n")
    print(f"Liens : {' ; '.join(CANAUX[c] for c in essai.canaux)}.")
    print(f"Commerce de {matrice.annee}. Part des exportations de chaque pays achetée par les autres, en % :")
    noms = {c: charger_pack(c).NOM for c in essai.pays} | {RESTE: "Reste du monde"}
    for c in essai.pays:
        parts = ", ".join(f"{noms[p]} {100 * x:.0f}" for p, x in matrice.debouches(c).items())
        print(f"  {noms[c]:14} {parts}")
    touchees = sorted({a for choc in essai.chocs.values() for a in choc} & set(annees))
    periode = f"moyenne {touchees[0]} à {touchees[-1]}"

    def moyenne(serie) -> float:
        """Over the years of the shocks, for a series on the world's calendar."""
        return sum(x for a, x in zip(annees, serie, strict=True) if a in touchees) / len(touchees)

    def pib(resultat, c: str) -> float:
        paires = zip(resultat.rendus[c].detail, reference.rendus[c].detail, strict=True)
        return sum(100 * (a.pib / b.pib - 1) for a, b in paires if a.annee in touchees) / len(touchees)

    print(f"\nÉcart au fil de l'eau, {periode} : PIB en %, exportations en %, taux d'emprunt en point")
    print(f"{'':14}{'PIB seul':>10}{'PIB relié':>11}{'exportations':>14}{'taux':>8}")
    for c in essai.pays:
        recu = monde.recus[c]
        vendu, taux = 100 * moyenne(recu.exportations), 100 * moyenne(recu.taux)
        print(f"{noms[c]:14}{pib(seul, c):10.3f}{pib(monde, c):11.3f}{vendu:14.3f}{taux:8.3f}")
    print(f"\nDette publique en {annees[-1]}, en % du PIB")
    print(f"{'':14}{'seul':>9}{'relié':>9}{'écart':>9}")
    for c in essai.pays:
        avant, apres = (100 * r.rendus[c].detail[-1].ratio for r in (seul, monde))
        print(f"{noms[c]:14}{avant:9.2f}{apres:9.2f}{apres - avant:9.2f}")
    print(f"\nLes pays s'accordent en {monde.tours} tours, sur {annees[0]} à {annees[-1]}.")
    if r := essai.reference:
        print(f"\nPIB, {noms[r.pays]}, en %, selon l'effet de la dépense sur l'activité et la réaction des importations")
        print(f"{'':14}" + "".join(f"{x:>12}" for x in ("basse", "de l'étude", "haute")))
        for m in multiplicateurs().values():
            print(
                f"{m['nom']:14}"
                + "".join(f"{effet(replace(essai, cas=cas), m['valeur']):12.3f}" for cas in ("bas", "valeur", "haut"))
            )
        print(f"Repère publié : {r.repere} %, au plus {r.haut} %. {r.source}")
        print(f"Réaction des importations : {hypotheses()['elasticite_importations']['source']}")
    print("\nNi prix, ni taux de change, ni effet des taux sur l'activité. Maquette, pas un chiffrage.")


def lancer_monde(options: list[str]) -> int:
    fichiers = [o for o in options if o != "controles"]
    if len(fichiers) > 1:
        print(__doc__)
        return 2
    essai = lire_essai(Path(fichiers[0]) if fichiers else DEFAUT)
    if "controles" not in options:
        afficher_essai(essai)
        return 0
    controles = controler(essai, multiplicateurs()["central"]["valeur"])
    for c in controles:
        juge = {"source": "compare des chiffres publiés entre eux", "calcul": "juge le calcul"}[c.origine]
        print(f"\n[{SIGNES[c.etat]}] {c.nom} ({juge})")
        for x in c.lignes:
            print(
                f"  {SIGNES[x.etat]:>8}  {x.objet} : attendu {x.attendu}, obtenu {x.obtenu}" + (f". {x.note}" if x.note else "")
            )
    passes = sum(c.etat == "ok" for c in controles)
    print(f"\n{passes} contrôles sur {len(controles)} passent")
    return 0
