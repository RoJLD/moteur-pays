"""`python lancer.py circuit`: what a measure does to activity, jobs, prices and debt, once everyone has reacted.

python lancer.py circuit                              # every measure, 1 point of GDP each
python lancer.py circuit prestations                  # one measure year by year, and who pays whom
python lancer.py circuit tva=-0.5 prestations=0.5     # several at once; a negative amount brings money in
python lancer.py circuit tva retour_au_travail=0.6    # change a reaction for this run
python lancer.py circuit reactions                    # the reactions, their ranges and sources
python lancer.py circuit controles
python lancer.py circuit caler                        # fit the speeds again (about 10 seconds)
"""

from modules.branches.nombres import nombre
from modules.circuit.calage import caler, lire_comportements, lire_reactions
from modules.circuit.controles import controler
from modules.circuit.economie import lire_economie, pays_possibles
from modules.circuit.lecture import dette, sensibilites
from modules.circuit.modele import MESURES, SECTEURS, Comportements, nommer, simuler

ANNEES = (1, 2, 5, 10)
COLONNES = {
    "pib": "PIB",
    "emploi": "Emploi",
    "consommation": "Conso.",
    "investissement": "Invest.",
    "exportations": "Export.",
    "importations": "Import.",
    "prix_consommation": "Prix",
    "solde_public": "Solde public",
}
VUES = ("reactions", "controles", "caler")


def _signe(x: float, decimales: int = 2) -> str:
    texte = nombre(x, decimales)
    return texte if texte.startswith("−") or round(x, decimales) == 0 else f"+{texte}"


def afficher_tout(code: str, c: Comportements) -> None:
    eco = lire_economie(code)
    print(f"Effet de chaque mesure quand elle coûte 1 point de PIB aux finances publiques ({eco.pays}, {eco.annee})\n")
    print(f"{'':42}{'PIB (%), année':^32}{'Solde public (points)':^32}")
    print(f"{'':42}" + "".join(f"{a:>8}" for a in ANNEES * 2))
    for mesure, nom in MESURES.items():
        etats = simuler(eco, c, {mesure: (1.0,)}, max(ANNEES))
        valeurs = [getattr(etats[a - 1], x) for x in ("pib", "solde_public") for a in ANNEES]
        print(f"{nom:42}" + "".join(f"{_signe(v):>8}" for v in valeurs))
    print("\nFace à Mésange, l'activité est trop forte pour les services publics, et les baisses d'impôt rapportent trop :")
    print("voir « circuit controles »")


def afficher_mesures(code: str, c: Comportements, mesures: dict[str, float]) -> None:
    eco = lire_economie(code)
    etats = simuler(eco, c, {k: (v,) for k, v in mesures.items()}, max(ANNEES))
    for k, v in mesures.items():
        print(f"{nommer(k, v)} : {'coûte' if v >= 0 else 'rapporte'} {nombre(abs(v), 2)} point de PIB avant toute réaction")
    print("\nÉcarts à ce qui se serait passé sans la mesure, en % (solde et dette en points de PIB)\n")
    print("Année" + "".join(f"{n:>{max(9, len(n) + 2)}}" for n in COLONNES.values()) + f"{'Dette':>9}")
    for e, (annee, d) in zip(etats, dette(code, etats), strict=False):
        print(
            f"{annee:<5}"
            + "".join(f"{_signe(getattr(e, x)):>{max(9, len(n) + 2)}}" for x, n in COLONNES.items())
            + f"{_signe(d):>9}"
        )
    premier, dernier = etats[0], etats[-1]
    print(f"\nQui finance, en points de PIB{'':14}{'Année 1':>10}{f'Année {len(etats)}':>10}")
    for s, nom in SECTEURS.items():
        print(f"  {nom:40}{_signe(premier.soldes[s]):>11}{_signe(dernier.soldes[s]):>10}")
    print(f"\nCe qui change le plus dans les paiements, année {len(etats)}")
    for de, vers, quoi, x in sorted(dernier.flux, key=lambda f: -abs(f[3]))[:8]:
        print(f"  {_signe(x):>6}  {quoi} ({SECTEURS[de]} vers {SECTEURS[vers]})")
    if len(mesures) == 1:
        mesure = next(iter(mesures))
        print("\nCe dont le résultat dépend le plus : PIB la cinquième année pour 1 point, aux deux bouts de la plage")
        for nom, bas, haut in sensibilites(code, mesure, 5)[:4]:
            print(f"  {_signe(bas):>6} à {_signe(haut):>6}  {nom}")
    print("\nLes taux d'intérêt ne réagissent pas, et la richesse accumulée ne change pas les achats")


def afficher_reactions() -> None:
    for r in lire_reactions().values():
        plage = f"{nombre(r.plage[0], 2)} à {nombre(r.plage[1], 2)}"
        print(f"{r.cle:24}{nombre(r.valeur, 2):>6}  ({plage}, {r.origine})  {r.nom}" + (f" [{r.source}]" if r.source else ""))


def lancer_circuit(options: list[str]) -> int:
    pays = [o for o in options if o in pays_possibles()]
    code, mesures, changes, vues = pays[0] if pays else "fr", {}, {}, []
    for o in options:
        nom, _, valeur = o.partition("=")
        if nom in MESURES:
            mesures[nom] = float(valeur.replace(",", ".")) if valeur else 1.0
        elif nom in lire_reactions() and valeur:
            changes[nom] = float(valeur.replace(",", "."))
        elif o in VUES:
            vues.append(o)
        elif o not in pays:
            print(
                f"Inconnu : {o}. Mesures : {', '.join(MESURES)}. Vues : {', '.join(VUES)}. Pays : {', '.join(pays_possibles())}"
            )
            return 2
    if vues == ["reactions"]:
        afficher_reactions()
    elif vues == ["caler"]:
        c, reste = caler(code)
        for r in lire_reactions().values():
            if r.origine == "calée":
                print(f"{r.cle:24}{nombre(getattr(c, r.cle), 2):>6}  (au dépôt : {nombre(r.valeur, 2)})")
        print(f"Écart moyen restant : {nombre(100 * reste**0.5)} % de la plus grande valeur publiée")
    elif vues:
        from lancer import afficher_controles

        controles = controler(code)
        afficher_controles(controles)
        return 1 if any(x.etat == "echec" for x in controles) else 0
    elif mesures:
        afficher_mesures(code, lire_comportements(changes), mesures)
    else:
        afficher_tout(code, lire_comportements(changes))
    return 0
