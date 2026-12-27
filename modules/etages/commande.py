"""python lancer.py etages [scenario file] [controles]"""

from pathlib import Path

from modules.etages.controles import controler
from modules.etages.essai import DEFAUT, Essai, fiche, lancer, lire_essai
from modules.etages.etage import additionner, effort, lire, marge, marge_de_hausse, perte

SIGNES = {"ok": "passe", "echec": "ÉCHOUE", "absent": "à venir", "partiel": "incomplet"}


def afficher_versements(essai: Essai) -> None:
    """A level whose members pay the upper one: what a rise costs each, and where it leaves them against the rule."""
    e = fiche(essai.etage)
    avant, apres = lancer(essai)
    sortes, permis = tuple(e["versements"]), e["regle"]["deficit_permis"] / 100
    print(f"{essai.nom}\nHypothèse écrite avant l'essai : {essai.hypothese}\n")
    print(f"{e['nom']}, {e['annee']}, ce que chacun verse au niveau au-dessus, en millions de {e['monnaie']}")
    print(f"{'':16}" + "".join(f"{k:>12}" for k in (*sortes, "ensemble")))
    for m in (*avant, additionner(avant, "Ensemble")):
        print(f"{m.nom:16}" + "".join(f"{x / 1e6:12.0f}" for x in (*(m.verses[k] for k in sortes), sum(m.verses.values()))))
    hausses = ", ".join(f"{k} +{100 * v:.0f} %" for k, v in essai.hausses.items())
    print(f"\nAprès la hausse ({hausses}), pour les membres qui ont un moteur dans cette monnaie. Déficit en % du PIB.")
    print(
        f"{'':16}{'en plus':>10}{'en pt de PIB':>14}{'déficit':>9}{'après':>8}{f'sous {100 * permis:.0f} %':>11}{'hausse qui y mène':>20}"
    )
    for a, b in zip(avant, apres, strict=True):
        if not a.taille:
            continue
        plus, x = b.depenses - a.depenses, marge_de_hausse(a, tuple(essai.hausses), permis)
        bord = "déjà au-delà" if x < 0 else f"{100 * x:.0f} %"
        print(f"{a.nom:16}{plus / 1e6:10.0f}{100 * plus / a.taille:14.3f}{-100 * a.epargne / a.taille:9.2f}"
              f"{-100 * b.epargne / b.taille:8.2f}{'oui' if lire(b, permis).fonctionnement_couvert else 'non':>11}{bord:>20}")  # fmt: skip
    sans = [m.nom for m in avant if not m.taille]
    print(f"Sans moteur ici, donc sans lecture de la règle : {len(sans)} membres sur {len(avant)}.")
    print(f"\nRègle lue : {e['regle']['source']}.")
    print("Les comptes de chaque État sont ceux que son moteur projette, sans rien y changer. Ce que l'Union fait de l'argent")
    print("et ce que chaque État en reçoit ne sont pas dans le dépôt. Personne ne réagit. Maquette, pas un chiffrage.")


def afficher_essai(essai: Essai) -> None:
    e = fiche(essai.etage)
    if e.get("versements"):
        return afficher_versements(essai)
    avant, apres = lancer(essai)
    sortes = tuple(e["transferts"])
    print(f"{essai.nom}\nHypothèse écrite avant l'essai : {essai.hypothese}\n")
    print(f"{e['nom']}, comptes de {e['annee']}, budgets principaux, en millions de {e['monnaie']}")
    print(f"{'':28}{'recettes':>10}{'dépenses':>10}{'épargne':>9}{'capital':>9}" + "".join(f"{k:>16}" for k in sortes))
    for m in (*avant, additionner(avant, "Ensemble")):
        chiffres = (m.recettes, m.depenses, m.epargne, m.remboursement)
        print(f"{m.nom:28}" + "".join(f"{x / 1e6:{n}.0f}" for x, n in zip(chiffres, (10, 10, 9, 9), strict=True))
              + "".join(f"{m.recus[k] / 1e6:16.0f}" for k in sortes))  # fmt: skip
    print("Recettes et dépenses de fonctionnement ; capital : ce qui est remboursé de la dette dans l'année.")
    baisses = ", ".join(f"{k} −{100 * v:.0f} %" for k, v in essai.baisses.items())
    print(f"\nAprès la baisse ({baisses}). Épargne nette : ce qui reste une fois le capital remboursé.")
    print(f"{'':28}{'perte':>9}{'épargne nette':>15}{'après':>9}{'à couper':>10}{'fonctionnement':>16}{'capital':>13}")
    for a, b in zip(avant, apres, strict=True):
        x = lire(b)
        tenu = ("couvert" if x.fonctionnement_couvert else "DÉFICIT", "couvert" if x.capital_couvert else "NON COUVERT")
        print(f"{a.nom:28}{100 * perte(a, b):8.2f} %{a.epargne_nette / 1e6:15.0f}{b.epargne_nette / 1e6:9.0f}"
              f"{effort(b) / 1e6:10.0f}{tenu[0]:>16}{tenu[1]:>13}")  # fmt: skip
    print("Perte en % des recettes de fonctionnement. Les dépenses ne bougent pas : personne ne réagit.")
    print("\nBaisse qui amènerait l'épargne nette à zéro, en % de ce que le niveau au-dessus verse")
    print(f"{'':28}" + "".join(f"{k:>16}" for k in (*sortes, "tout")))
    for m in avant:
        marges = [marge(m, (k,)) for k in sortes] + [marge(m, sortes)]
        print(
            f"{m.nom:28}"
            + "".join(
                f"{'aucun versement':>16}" if x is None else f"{'plus que tout':>16}" if x > 1 else f"{100 * x:14.0f} %"
                for x in marges
            )
        )
    print(f"\nRègle lue : l'emprunt ne finance que l'investissement. {e['regle']['source']}.")
    print(
        "La source demande des « ressources propres » pour rembourser le capital, sans les lister : ici, seule l'épargne compte."
    )
    print("Ni effet sur l'activité, ni réaction des membres, ni budgets annexes. Maquette, pas un chiffrage.")


def lancer_etages(options: list[str]) -> int:
    fichiers = [o for o in options if o != "controles"]
    if len(fichiers) > 1:
        print(__doc__)
        return 2
    essai = lire_essai(Path(fichiers[0]) if fichiers else DEFAUT)
    if "controles" not in options:
        afficher_essai(essai)
        return 0
    controles = controler(essai)
    for c in controles:
        juge = {"source": "compare des chiffres publiés entre eux", "calcul": "juge le calcul"}[c.origine]
        print(f"\n[{SIGNES[c.etat]}] {c.nom} ({juge})")
        for x in c.lignes:
            print(
                f"  {SIGNES[x.etat]:>8}  {x.objet} : attendu {x.attendu}, obtenu {x.obtenu}" + (f". {x.note}" if x.note else "")
            )
    print(f"\n{sum(c.etat == 'ok' for c in controles)} contrôles sur {len(controles)} passent")
    return 0
