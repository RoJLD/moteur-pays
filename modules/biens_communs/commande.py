"""python lancer.py biens_communs [scenario file]"""

from pathlib import Path

from modules.biens_communs.essai import DEFAUT, Essai, lancer, lire_essai
from modules.biens_communs.reserve import cumul
from modules.dette_publique.scenarios import charger_pack
from modules.monde.commerce import RESTE
from packs.monde import donnees

MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")


def date(x: float | None, horizon: int) -> str:
    return f"pas avant {horizon + 1}" if x is None else f"{MOIS[int(12 * (x % 1))]} {int(x)}"


def duree(annees: float) -> str:
    """Days under two months, months under two years, years above."""
    if annees < 2 / 12:
        return f"{365 * annees:.0f} jours"
    return f"{12 * annees:.0f} mois" if annees < 2 else f"{annees:.1f} ans"


def afficher_essai(essai: Essai) -> None:
    fiche, x = donnees.biens_communs()[essai.bien], lancer(essai)
    noms = {c: charger_pack(c).NOM for c in essai.pays} | {RESTE: "Reste du monde"}
    monde = sum(x.niveaux.values())
    print(f"{essai.nom}\nHypothèse écrite avant l'essai : {essai.hypothese}\n")
    print(f"{fiche['nom']}. {fiche['usage']}, en {fiche['unite']}, {x.observee}")
    print(f"{'':16}{x.observee:>10}{'part':>8}{'baisse par an':>16}")
    for c, niveau in x.niveaux.items():
        e = essai.efforts.get(c)
        effort = f"{100 * e.baisse_an:.0f} % dès {e.des}" if e else "aucune"
        print(f"{noms[c]:16}{niveau:10.0f}{100 * niveau / monde:7.1f} %{effort:>16}")
    debut, fin = x.annees[0], x.annees[-1]
    sans, avec = x.dates(x.sans), x.dates(x.avec)
    print(f"\nCe qui reste début {debut} avant chaque seuil, et le mois où c'est épuisé")
    print(f"{'':10}{'reste':>10}{'usage tenu à son niveau':>26}{'avec les baisses':>20}{'gagné':>20}")
    for seuil, reste in x.seuils.items():
        a, b = sans[seuil], avec[seuil]
        gagne = "" if a is None else f"plus de {duree(fin + 1 - a)}" if b is None else duree(b - a)
        print(f"{seuil:10}{reste:10.0f}{date(a, fin):>26}{date(b, fin):>20}{gagne:>20}")
    tenu = ", ".join(f"{a - debut:.1f} ans pour {s}" for s, a in sans.items() if a is not None)
    publie = ", ".join(str(s["annees_publiees"]) for s in fiche["seuils"].values())
    print(f"À usage tenu : {tenu}. Publié : environ {publie} ans. {fiche['source']}.")
    dernier = list(x.seuils)[-1]
    evite = {
        c: cumul(x.annees, x.sans[c], avec[dernier]) - cumul(x.annees, x.avec[c], avec[dernier])
        for c in x.niveaux
        if c in essai.efforts
    }
    print(f"\nCe que chacun évite d'ici à l'épuisement du seuil {dernier}, ou à {fin} s'il tient, en {fiche['unite']}")
    for c, y in evite.items():
        print(f"{noms[c]:16}{y:10.0f}{100 * y / sum(evite.values()):7.1f} % de ce qui est évité")
    print("\nChacun reste au niveau de la dernière année mesurée s'il ne fait pas d'effort : ni croissance, ni tendance,")
    print("ni lien avec l'activité des pays, ni coût de la baisse. Maquette, pas un chiffrage.")


def lancer_biens_communs(options: list[str]) -> int:
    if len(options) > 1:
        print(__doc__)
        return 2
    afficher_essai(lire_essai(Path(options[0]) if options else DEFAUT))
    return 0
