"""`python lancer.py circuit`: what a measure does to activity, jobs, prices and debt, once everyone has reacted.

python lancer.py circuit                              # every measure, 1 point of GDP each
python lancer.py circuit prestations                  # one measure year by year, and who pays whom
python lancer.py circuit tva=-0.5 prestations=0.5     # several at once; a negative amount brings money in
python lancer.py circuit tva retour_au_travail=0.6    # change a reaction for this run
python lancer.py circuit energie=petrole-plus-10-euros.toml          # dearer energy or a carbon tax, from scenarios/branches
python lancer.py circuit energie=taxe-carbone-100-euros.toml prestations=1.6  # and what the tax brings in is handed back
python lancer.py circuit energie controles            # the same, against Mésange
python lancer.py circuit reactions                    # the reactions, their ranges and sources
python lancer.py circuit controles
python lancer.py circuit trimestres prestations       # one or several measures, quarter by quarter
python lancer.py circuit trimestres tva vitesse_emploi=0.4  # another quarterly speed for this run
python lancer.py circuit trimestres controles
python lancer.py circuit trimestres caler             # fit the quarterly speeds again
python lancer.py circuit caler                        # fit the speeds again (about 10 seconds)
"""

from pathlib import Path

from modules.branches.nombres import nombre
from modules.branches.scenarios import lire_scenario
from modules.circuit.boucle import Retour, boucler, lien
from modules.circuit.calage import caler, lire_comportements, lire_reactions
from modules.circuit.controles import controler
from modules.circuit.economie import lire_economie, pays_possibles
from modules.circuit.energie import SCENARIOS, controler_energie, rencherir
from modules.circuit.lecture import sensibilites
from modules.circuit.modele import MESURES, SECTEURS, Comportements, nommer, simuler
from modules.circuit.trimestre import caler as caler_trimestres
from modules.circuit.trimestre import (
    comportements,
    controler_trimestres,
    lire_reglages,
    lire_vitesses,
    raconter,
    simuler_trimestres,
)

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
VUES = ("reactions", "controles", "caler", "trimestres", "energie")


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
    print("\nFace à Mésange : voir « circuit controles »")


def afficher_mesures(code: str, c: Comportements, mesures: dict[str, float], scenario: str = "") -> None:
    eco, energie = lire_economie(code), None
    if scenario:
        chemin = next((p for p in (Path(scenario), SCENARIOS / scenario) if p.is_file()), None)
        if chemin is None:
            raise ValueError(
                f"Scénario introuvable : {scenario}. Au dépôt : {', '.join(p.name for p in sorted(SCENARIOS.glob('*.toml')))}"
            )
        s = lire_scenario(chemin)
        energie = rencherir(eco, s)
        payes = {"à l'étranger": energie.facture, "à l'État": energie.taxe + energie.tva}
        print(
            f"{s.nom} : "
            + ", ".join(f"{nombre(x, 2)} point de PIB {ou}" for ou, x in payes.items() if x)
            + ", avant toute réaction"
        )
    etats = simuler(eco, c, {k: (v,) for k, v in mesures.items()}, max(ANNEES), energie=energie)
    for k, v in mesures.items():
        print(f"{nommer(k, v)} : {'coûte' if v >= 0 else 'rapporte'} {nombre(abs(v), 2)} point de PIB avant toute réaction")
    print("\nÉcarts à ce qui se serait passé sans la mesure, en % (solde et dette en points de PIB)\n")
    print("Année" + "".join(f"{n:>{max(9, len(n) + 2)}}" for n in COLONNES.values()) + f"{'Dette':>9}{'Taux':>9}")
    retours = boucler(code, etats)
    for e, r in zip(etats, retours, strict=False):
        print(
            f"{r.annee:<5}"
            + "".join(f"{_signe(r.pib if x == 'pib' else getattr(e, x)):>{max(9, len(n) + 2)}}" for x, n in COLONNES.items())
            + f"{_signe(r.dette):>9}{_signe(r.taux):>9}"
        )
    print(f"\n{raconter_retour(retours, boucler(code, etats, lien('haut')))}")
    premier, dernier = etats[0], etats[-1]
    print(f"\nQui finance, en points de PIB{'':14}{'Année 1':>10}{f'Année {len(etats)}':>10}")
    for s, nom in SECTEURS.items():
        print(f"  {nom:40}{_signe(premier.soldes[s]):>11}{_signe(dernier.soldes[s]):>10}")
    print(f"\nCe qui change le plus dans les paiements, année {len(etats)}")
    for de, vers, quoi, x in sorted(dernier.flux, key=lambda f: -abs(f[3]))[:8]:
        print(f"  {_signe(x):>6}  {quoi} ({SECTEURS[de]} vers {SECTEURS[vers]})")
    if energie:
        print("\nPersonne ne consomme moins d'énergie parce qu'elle est plus chère, et les autres pays ne changent rien")
        print("Face à Mésange : voir « circuit energie controles »")
    elif len(mesures) == 1:
        mesure = next(iter(mesures))
        print("\nCe dont le résultat dépend le plus : PIB la cinquième année pour 1 point, aux deux bouts de la plage")
        for nom, bas, haut in sensibilites(code, mesure, 5)[:4]:
            print(f"  {_signe(bas):>6} à {_signe(haut):>6}  {nom}")
    print("\nEmploi, prix et solde ne comptent pas ce retour des taux, et la richesse accumulée ne change pas les achats")


def raconter_retour(central: list[Retour], haut: list[Retour]) -> str:
    """What the debt does to rates, then to activity, in the last year, and at the high end of both studies."""
    r, h = central[-1], haut[-1]
    if abs(r.dette) < 0.05:
        return "La dette ne bouge presque pas, donc le taux auquel l'État emprunte non plus."
    plus = r.dette > 0
    suite = f"ce qui {'retire' if r.frein < 0 else 'ajoute'} {nombre(abs(r.frein), 2)} % d'activité, déjà compté dans le PIB"
    if abs(r.frein) < 0.005:
        suite = "trop peu pour changer l'activité"
    return (
        f"En {r.annee}, la dette {'en plus' if plus else 'en moins'} {'renchérit' if plus else 'allège'} l'emprunt de l'État de "
        f"{nombre(abs(r.taux), 2)} point, {suite}. "
        f"Au plus fort des études : {nombre(abs(h.taux), 2)} point et {nombre(abs(h.frein), 2)} %."
    )


def afficher_reactions() -> None:
    for r in lire_reactions().values():
        plage = f"{nombre(r.plage[0], 2)} à {nombre(r.plage[1], 2)}"
        print(f"{r.cle:24}{nombre(r.valeur, 2):>6}  ({plage}, {r.origine})  {r.nom}" + (f" [{r.source}]" if r.source else ""))


def afficher_trimestres(code: str, changes: dict[str, float], mesures: dict[str, float]) -> None:
    eco, series = lire_economie(code), {k: (v,) for k, v in (mesures or dict.fromkeys(MESURES, 1.0)).items()}
    # Within a year, a speed typed in is a quarterly one.
    vitesses = {k: v for k, v in changes.items() if k in lire_vitesses()}
    changes = {k: v for k, v in changes.items() if k not in vitesses}
    marge = nombre(100 * lire_reglages()["marge"])
    print("PIB, écart en %, chaque mesure étant prise le premier jour du trimestre 1. Entre parenthèses, ce que donnent")
    print(f"des vitesses plus lentes ou plus rapides de {marge} %\n")
    ensembles = [series] if mesures else [{k: v} for k, v in series.items()]
    for ensemble in ensembles:
        lent, central, rapide = (
            [e.pib for e in simuler_trimestres(eco, comportements(r, changes, vitesses), ensemble, 10)]
            for r in ("lent", "central", "rapide")
        )
        print(", ".join(f"{nommer(k, v[0])} ({_signe(v[0])} point de PIB)" for k, v in ensemble.items()))
        for i in (0, 1, 2, 3, 5, 7, 11, 15, 19):
            bouts = sorted((lent[i], central[i], rapide[i]))
            print(f"  trimestre {i + 1:<3}{_signe(central[i]):>7}   ({_signe(bouts[0])} à {_signe(bouts[-1])})")
        print(f"  {raconter(central, 1)}\n")
    print("« 3 T2 » : deuxième trimestre de la troisième année. Vitesses lues dans les équations de Mésange 2017.")


def lancer_circuit(options: list[str]) -> int:
    pays = [o for o in options if o in pays_possibles()]
    code, mesures, changes, vues, scenario = pays[0] if pays else "fr", {}, {}, [], ""
    for o in options:
        nom, _, valeur = o.partition("=")
        if nom in MESURES:
            mesures[nom] = float(valeur.replace(",", ".")) if valeur else 1.0
        elif nom in {*lire_reactions(), *lire_vitesses()} and valeur:
            changes[nom] = float(valeur.replace(",", "."))
        elif nom == "energie" and valeur:
            scenario = valeur
        elif o in VUES:
            vues.append(o)
        elif o not in pays:
            print(
                f"Inconnu : {o}. Mesures : {', '.join(MESURES)}. Vues : {', '.join(VUES)}. Pays : {', '.join(pays_possibles())}"
            )
            return 2
    if scenario and vues:
        print("energie=… se lit année par année, sans autre vue")
        return 2
    if vues == ["energie"]:
        print(f"Scénarios : {', '.join(f'energie={p.name}' for p in sorted(SCENARIOS.glob('*.toml')))}. Ou : energie controles")
        return 2
    if "trimestres" in vues:
        return _lancer_trimestres(code, changes, mesures, [v for v in vues if v != "trimestres"])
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

        controles = controler_energie(code) if "energie" in vues else controler(code)
        afficher_controles(controles)
        return 1 if any(x.etat == "echec" for x in controles) else 0
    elif mesures or scenario:
        try:
            afficher_mesures(code, lire_comportements(changes), mesures, scenario)
        except ValueError as e:
            print(e)
            return 2
    else:
        afficher_tout(code, lire_comportements(changes))
    return 0


def _lancer_trimestres(code: str, changes: dict[str, float], mesures: dict[str, float], vues: list[str]) -> int:
    if vues == ["controles"]:
        from lancer import afficher_controles

        controles = controler_trimestres(code)
        afficher_controles(controles)
        return 1 if any(x.etat == "echec" for x in controles) else 0
    if vues == ["caler"]:
        for k, v in caler_trimestres().items():
            print(f"{k:24}{nombre(v, 2):>6}  (au dépôt : {nombre(lire_vitesses()[k].valeur, 2)})")
        return 0
    try:
        afficher_trimestres(code, changes, mesures)
    except ValueError as e:
        print(e)
        return 2
    return 0
