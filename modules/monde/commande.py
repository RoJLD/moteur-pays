"""python lancer.py monde [scenario file] [controles]"""

from dataclasses import replace
from pathlib import Path

from modules.dette_publique.scenarios import charger_pack, multiplicateurs
from modules.monde.commerce import RESTE
from modules.monde.controles import controler, effet
from modules.monde.essai import DEFAUT, Essai, hypotheses, lancer, lire_essai

SIGNES = {"ok": "passe", "echec": "ÉCHOUE", "absent": "à venir", "partiel": "incomplet"}


def afficher_essai(essai: Essai) -> None:
    central = multiplicateurs()["central"]["valeur"]
    monde, annees, matrice = lancer(essai, multiplicateur=central)
    seul = lancer(essai, liens=False, multiplicateur=central)[0]
    print(f"{essai.nom}\nHypothèse écrite avant l'essai : {essai.hypothese}\n")
    print(f"Commerce de {matrice.annee}. Part des exportations de chaque pays achetée par les autres, en % :")
    noms = {c: charger_pack(c).NOM for c in essai.pays} | {RESTE: "Reste du monde"}
    for c in essai.pays:
        parts = ", ".join(f"{noms[p]} {100 * x:.0f}" for p, x in matrice.debouches(c).items())
        print(f"  {noms[c]:14} {parts}")
    touchees = [i for i, a in enumerate(annees) if any(a in choc for choc in essai.chocs.values())]
    reference = lancer(replace(essai, chocs={}), liens=False, multiplicateur=central)[0]

    def moyenne(serie) -> float:
        return sum(100 * serie[i] for i in touchees) / len(touchees)

    def pib(resultat, c: str) -> float:
        return moyenne([a.pib / b.pib - 1 for a, b in zip(resultat.rendus[c].detail, reference.rendus[c].detail, strict=True)])

    print(f"\nPIB, écart au fil de l'eau en %, moyenne {annees[touchees[0]]} à {annees[touchees[-1]]}")
    print(f"{'':14}{'seul':>9}{'relié':>9}{'exportations':>14}")
    for c in essai.pays:
        print(f"{noms[c]:14}{pib(seul, c):9.3f}{pib(monde, c):9.3f}{moyenne(monde.recus[c].exportations):14.3f}")
    print(f"\nDette publique en {annees[-1]}, en % du PIB")
    print(f"{'':14}{'seul':>9}{'relié':>9}")
    for c in essai.pays:
        print(f"{noms[c]:14}{100 * seul.rendus[c].detail[-1].ratio:9.2f}{100 * monde.rendus[c].detail[-1].ratio:9.2f}")
    print(f"\nLes pays s'accordent en {monde.tours} tours.")
    if r := essai.reference:
        e = hypotheses()["elasticite_importations"]
        print(f"\nPIB, {noms[r.pays]}, en %, selon l'effet de la dépense sur l'activité et la réaction des importations")
        print(f"{'':14}" + "".join(f"{'importations × ' + format(x, 'g'):>20}" for x in (e["bas"], e["haut"])))
        for m in multiplicateurs().values():
            cas = (effet(replace(essai, hypotheses={"elasticite_importations": x}), m["valeur"]) for x in (e["bas"], e["haut"]))
            print(f"{m['nom']:14}" + "".join(f"{x:20.3f}" for x in cas))
        print(f"Repère publié : {r.repere} %, au plus {r.haut} %. {r.source}")
    print("\nCommerce seul : ni prix, ni taux d'intérêt, ni taux de change. Maquette, pas un chiffrage.")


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
