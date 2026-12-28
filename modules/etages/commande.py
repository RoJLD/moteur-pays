"""python lancer.py etages [scenario file] [controles]"""

from pathlib import Path

from modules.etages.chaine import Chaine, controler_chaine, est_chaine, lancer_chaine, lire_chaine
from modules.etages.controles import controler
from modules.etages.essai import DEFAUT, Essai, fiche, hausses, lancer, lire_essai
from modules.etages.etage import additionner, effort, lire, marge, marge_de_hausse, perte, relever

SIGNES = {"ok": "passe", "echec": "ÉCHOUE", "absent": "à venir", "partiel": "incomplet"}


def afficher_versements(essai: Essai) -> None:
    """A level whose members pay the upper one: what each gets and pays, and where a change leaves it against the rule."""
    e = fiche(essai.etage)
    avant, apres = lancer(essai)
    plus = hausses(essai, avant)
    payes, recus, permis = tuple(e["versements"]), tuple(e["transferts"]), e["regle"]["deficit_permis"] / 100
    repere = e.get("recus", {}).get("revenu")
    print(f"{essai.nom}\nHypothèse écrite avant l'essai : {essai.hypothese}\n")
    print(
        f"{e['nom']}, en millions de {e['monnaie']} : ce que chacun reçoit du niveau au-dessus, ce qu'il lui verse ({e['annee']}), et le solde"
    )
    print(f"{'':14}" + "".join(f"{k:>11}" for k in (*recus, *payes, "solde")))
    for m in (*avant, additionner(avant, "Ensemble")):
        chiffres = (*(m.recus[k] for k in recus), *(m.verses[k] for k in payes), m.net)
        print(f"{m.nom:14}" + "".join(f"{x / 1e6:11.0f}" for x in chiffres))
    changements = [f"{k} −{100 * v:.0f} %" for k, v in essai.baisses.items()] + [f"{k} {100 * v:+.1f} %" for k, v in plus.items()]
    print(f"\nAprès le changement ({', '.join(changements)}) : ce que chacun gagne ou perd, du plus perdant au plus gagnant")
    print(f"{'':14}{'solde avant':>13}{'après':>10}{'écart':>9}" + (f"{'en % du revenu national':>26}" if repere else ""))
    for a, b in sorted(zip(avant, apres, strict=True), key=lambda ab: ab[1].net - ab[0].net):
        part = f"{100 * (b.net - a.net) / a.reperes[repere]:26.3f}" if repere else ""
        print(f"{a.nom:14}{a.net / 1e6:13.0f}{b.net / 1e6:10.0f}{(b.net - a.net) / 1e6:+9.0f}{part}")
    if plus:
        print(
            "\nCe que le changement des versements fait au déficit des membres qui ont un moteur dans cette monnaie, en % du PIB"
        )
        print(
            f"{'':14}{'versé en plus':>15}{'en pt de PIB':>14}{'déficit':>9}{'après':>8}{f'sous {100 * permis:.0f} %':>11}{'hausse qui y mène':>20}"
        )
        for a in (m for m in avant if m.taille):
            b = relever(a, plus)
            x = marge_de_hausse(a, tuple(plus), permis)
            bord = "déjà au-delà" if x < 0 else f"{100 * x:.0f} %"
            print(f"{a.nom:14}{(b.depenses - a.depenses) / 1e6:15.0f}{100 * (b.depenses - a.depenses) / a.taille:14.3f}"
                  f"{-100 * a.epargne / a.taille:9.2f}{-100 * b.epargne / b.taille:8.2f}"
                  f"{'oui' if lire(b, permis).fonctionnement_couvert else 'non':>11}{bord:>20}")  # fmt: skip
        sans = sum(not m.taille for m in avant)
        print(f"Sans moteur ici, donc sans lecture de la règle : {sans} membres sur {len(avant)}. {e['regle']['source']}.")
    print("\nCe que le niveau au-dessus dépense chez un membre va surtout à des fermes, des régions et des entreprises :")
    print("une baisse n'est pas lue sur le déficit de l'État. Les dépenses sont celles de la dernière année publiée,")
    print("les versements ceux du budget de l'année suivante. Personne ne réagit. Maquette, pas un chiffrage.")


# What is said of the rule when a level's file does not say it itself: the reading of France's local authorities.
REGLE = "Règle lue : l'emprunt ne finance que l'investissement."
RESERVE = (
    "La source demande des « ressources propres » pour rembourser le capital, sans les lister : ici, seule l'épargne compte."
)


def afficher_essai(essai: Essai) -> None:
    e = fiche(essai.etage)
    if e.get("versements"):
        return afficher_versements(essai)
    avant, apres = lancer(essai)
    sortes = tuple(e["transferts"])
    print(f"{essai.nom}\nHypothèse écrite avant l'essai : {essai.hypothese}\n")
    # A level whose members repay no principal in what is read has no column for it; one that gives their size shows it.
    capital, taille = any(m.remboursement for m in avant), all(m.taille for m in avant)
    print(f"{e['nom']}, comptes de {e['annee']}, {e.get('perimetre', 'budgets principaux')}, en millions de {e['monnaie']}")
    print(f"{'':28}{'recettes':>10}{'dépenses':>10}{'épargne':>9}" + (f"{'capital':>9}" if capital else "")
          + "".join(f"{k:>16}" for k in sortes))  # fmt: skip
    for m in (*avant, additionner(avant, "Ensemble")):
        chiffres = (m.recettes, m.depenses, m.epargne, *((m.remboursement,) if capital else ()))
        print(f"{m.nom:28}" + "".join(f"{x / 1e6:{n}.0f}" for x, n in zip(chiffres, (10, 10, 9, 9), strict=False))
              + "".join(f"{m.recus[k] / 1e6:16.0f}" for k in sortes))  # fmt: skip
    print(
        "Recettes et dépenses de fonctionnement"
        + (" ; capital : ce qui est remboursé de la dette dans l'année." if capital else ".")
    )
    baisses = ", ".join(f"{k} −{100 * v:.0f} %" for k, v in essai.baisses.items())
    print(f"\nAprès la baisse ({baisses})." + (" Épargne nette : ce qui reste une fois le capital remboursé." if capital else ""))
    print(f"{'':28}{'perte':>9}" + (f"{'en % du PIB':>13}" if taille else "")
          + f"{'épargne nette' if capital else 'épargne':>15}{'après':>9}{'à couper':>10}{'fonctionnement':>16}"
          + (f"{'capital':>13}" if capital else ""))  # fmt: skip
    for a, b in zip(avant, apres, strict=True):
        x = lire(b)
        tenu = ("couvert" if x.fonctionnement_couvert else "DÉFICIT", "couvert" if x.capital_couvert else "NON COUVERT")
        print(f"{a.nom:28}{100 * perte(a, b):8.2f} %"
              + (f"{100 * (a.epargne - b.epargne) / a.taille:13.2f}" if taille else "")
              + f"{a.epargne_nette / 1e6:15.0f}{b.epargne_nette / 1e6:9.0f}{effort(b) / 1e6:10.0f}{tenu[0]:>16}"
              + (f"{tenu[1]:>13}" if capital else ""))  # fmt: skip
    print("Perte en % des recettes de fonctionnement. Les dépenses ne bougent pas : personne ne réagit.")
    print(f"\nBaisse qui amènerait l'épargne{' nette' if capital else ''} à zéro, en % de ce que le niveau au-dessus verse")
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
    regle = e["regle"]
    print(f"\n{regle.get('texte', REGLE)} {regle['source']}.")
    print(regle.get("reserve", RESERVE))
    print("Ni effet sur l'activité, ni réaction des membres, ni budgets annexes. Maquette, pas un chiffrage.")


def afficher_chaine(chaine: Chaine) -> None:
    """Level by level, top first: what came down to each member, what it passed on, and where that leaves it."""
    etats = lancer_chaine(chaine)
    print(f"{chaine.essai.nom}\nHypothèse écrite avant l'essai : {chaine.essai.hypothese}")
    for etage, x in etats.items():
        e = fiche(etage)
        vers = [d for d in chaine.descentes if d.de == etage]
        if etage in dict(chaine.repartit):
            noms = " et ".join(fiche(d.vers)["nom"] for d in vers)
            parts = f"{100 * dict(chaine.repartit)[etage]:.0f} % de sa perte, en proportion de ce qu'il verse à : {noms}"
        else:
            parts = " et ".join(f"{100 * d.part:.0f} % vers {fiche(d.vers)['nom']}" for d in vers)
        print(f"\n{e['nom']}, comptes de {e['annee']}, en millions de {e['monnaie']}")
        print("Chaque membre répercute sur les siens " + (parts or "rien : dernier niveau de la chaîne") + ".")
        print(
            f"{'':28}{'reçu en moins':>14}{'répercuté':>11}{'gardé':>9}{'en % des recettes':>19}{'épargne':>10}{'après':>9}{'fonctionnement':>16}"
        )
        permis = e["regle"].get("deficit_permis", 0.0) / 100
        lignes = sorted(
            zip(x.avant, x.apres, strict=True), key=lambda ab: -x.garde[ab[0].nom] / ab[0].recettes if ab[0].recettes else 0.0
        )
        ensemble = (additionner(x.avant, "Ensemble"), additionner(x.apres, "Ensemble"))
        moins, garde = (
            x.recu_en_moins | {"Ensemble": sum(x.recu_en_moins.values())},
            x.garde | {"Ensemble": sum(x.garde.values())},
        )
        # A level with too many members to print says how many of the hardest hit to show.
        for a, b in (*lignes[: e.get("montrer")], ensemble):
            # A member with no accounts read is not judged; a level whose rule allows a deficit is read against it.
            juge = a.nom != "Ensemble" and a.recettes
            tenu = "" if not juge else "couvert" if lire(b, permis).fonctionnement_couvert else "DÉFICIT"
            print(f"{a.nom:28}{moins[a.nom] / 1e6:14.0f}{(moins[a.nom] - garde[a.nom]) / 1e6:11.0f}{garde[a.nom] / 1e6:9.0f}"
                  f"{100 * garde[a.nom] / a.recettes if a.recettes else 0.0:17.2f} %{a.epargne / 1e6:10.0f}{b.epargne / 1e6:9.0f}{tenu:>16}")  # fmt: skip
        rouges = [sum(not lire(m, permis).fonctionnement_couvert for m in ms if m.recettes) for ms in (x.avant, x.apres)]
        seuil = f"au-delà du déficit permis de {100 * permis:.0f} % de leur taille" if permis else "plus que leurs recettes"
        print(f"Dépensent en fonctionnement {seuil} : {rouges[0]} membres avant, {rouges[1]} après.")
    print("\nLes parts répercutées sont l'hypothèse de l'essai : aucune source ne dit ce qu'un membre ferait.")
    print("Un membre ne retire jamais plus que ce qu'il verse. Celui qui n'a personne en dessous garde sa part.")
    print("Les niveaux ne sont pas tous de la même année. Personne ne réagit autrement. Maquette, pas un chiffrage.")


def lancer_etages(options: list[str]) -> int:
    fichiers = [o for o in options if o != "controles"]
    if len(fichiers) > 1:
        print(__doc__)
        return 2
    chemin = Path(fichiers[0]) if fichiers else DEFAUT
    if est_chaine(chemin):
        chaine = lire_chaine(chemin)
        if "controles" not in options:
            afficher_chaine(chaine)
            return 0
        controles = controler_chaine(chaine)
    else:
        essai = lire_essai(chemin)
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
