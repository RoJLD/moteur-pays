"""`python lancer.py equilibre`: which branches grow and which shrink once prices have moved and everyone has turned to what is cheaper.

python lancer.py equilibre                                    # five shocks side by side
python lancer.py equilibre carbone=100                        # euros per tonne; exoneration:AZ leaves a branch out
python lancer.py equilibre carbone=100 recettes=travail       # what it brings lowers contributions instead of going to households
python lancer.py equilibre prix:BZ=50 prix:CD=30              # world prices, in %, by branch code
python lancer.py equilibre droits:CL=10                       # a tariff
python lancer.py equilibre taxe:AZ=10 tva:IZ=5                # on what a branch sells, on what households buy
python lancer.py equilibre productivite:CL=5 etranger:CL=-10  # more made with the same means, less foreign demand
python lancer.py equilibre depense=1 investissement=-0.5      # public consumption and public works, in points of GDP
python lancer.py equilibre scenario=scenarios/branches/taxe-carbone-100-euros.toml
python lancer.py equilibre reforme=reformes/tva-contre-prime.toml
python lancer.py equilibre carbone=100 consommation=0.5       # another choice for this run
python lancer.py equilibre carbone=100 annee=2022             # another starting year
python lancer.py equilibre sensibilites
python lancer.py equilibre choix
python lancer.py equilibre controles
"""

from pathlib import Path

from modules.branches.nombres import nombre
from modules.equilibre.lecture import (
    comparaisons,
    deplaces,
    depuis_reforme,
    depuis_scenario,
    essayer,
    sensibilites,
)
from modules.equilibre.modele import Choc, Equilibre, lire_choix, lire_reactions
from socle.branches import BRANCHES

EXEMPLES = (
    ("Taxe carbone de 100 par tonne", Choc(carbone=100.0)),
    ("Pétrole et gaz 50 % plus chers", Choc(prix_mondiaux={"BZ": 0.5, "CD": 0.3})),
    ("Droits de douane de 10 % sur les véhicules", Choc(droits={"CL": 0.1})),
    ("Demande étrangère de véhicules : −20 %", Choc(demande_mondiale={"CL": -0.2})),
    ("Dépense publique : +1 point de PIB", Choc(depense=1.0)),
)
PAR_BRANCHE = {
    "prix": "prix_mondiaux",
    "droits": "droits",
    "taxe": "production",
    "tva": "consommation",
    "productivite": "productivite",
    "etranger": "demande_mondiale",
}
SIMPLES = ("carbone", "depense", "investissement")
MONTREES = 6


def _signe(x: float, decimales: int = 1) -> str:
    texte = nombre(x, decimales)
    return texte if texte.startswith("−") or round(x, decimales) == 0 else f"+{texte}"


def _ecart(x: float, decimales: int = 1) -> str:
    return _signe(100 * (x - 1), decimales) + " %"


def comparer(pays: str, changes: dict[str, float], annee: int | None) -> None:
    print("Une fois le travail et les machines déplacés, écarts avec l'année de départ\n")
    print(f"{'':44}{'PIB':>9}{'Emplois déplacés':>18}   Branche qui perd et qui gagne le plus, en production")
    for nom, choc in EXEMPLES:
        q = essayer(pays, lire_choix(changes), choc, annee)
        rang = sorted(zip(q.production, q.economie.branches, strict=True))
        (bas, b), (haut, h) = rang[0], rang[-1]
        print(
            f"{nom:44}{_ecart(q.pib, 2):>9}{nombre(deplaces(q), 1) + ' %':>18}   "
            f"{BRANCHES[b]} {_ecart(bas)}, {BRANCHES[h]} {_ecart(haut)}"
        )
    print("\nLe total des emplois ne change pas ici : le circuit dit combien il s'en crée ou s'en perd, ce modèle dit où")


def detailler(pays: str, changes: dict[str, float], choc: Choc, titre: str, annee: int | None) -> None:
    essais: list[Equilibre] = [essayer(pays, lire_choix(changes, x), choc, annee) for x in (True, False)]
    tot, tard = essais
    print(f"{titre}. Année de départ : {tard.economie.annee}\n")
    print(f"{'':52}{'Tout de suite':>14}{'Une fois déplacé':>18}")
    lignes = [
        ("PIB en volume", "pib"),
        ("Revenus du travail et des machines, avant recettes", "revenus"),
        ("Consommation des ménages, recettes rendues", "consommation"),
        ("Exportations", "exportations"),
        ("Importations", "importations"),
    ]
    for nom, champ in lignes:
        print(f"{nom:52}" + "".join(f"{_ecart(getattr(q, champ), 2):>{k}}" for q, k in ((tot, 14), (tard, 18))))
    print(f"{'Émissions':52}" + "".join(f"{_ecart(q.emissions / q.emissions_depart):>{k}}" for q, k in ((tot, 14), (tard, 18))))
    if any(abs(q.recettes) > 1 for q in essais):
        milliards = [nombre(q.recettes / 1000, 1) for q in essais]
        print(f"{'Recettes nouvelles, en milliards':52}{milliards[0]:>14}{milliards[1]:>18}")
    print(f"{'Emplois qui changent de branche':52}{nombre(deplaces(tot), 1) + ' %':>14}{nombre(deplaces(tard), 1) + ' %':>18}\n")
    print(f"{'Une fois déplacé, par branche':44}{'Production':>12}{'Emplois':>12}{'Salaires':>12}{'Prix':>12}")
    rang = sorted(range(len(tard.economie.branches)), key=lambda i: tard.production[i])
    for bloc in (rang[:MONTREES], rang[-MONTREES:]):
        for i in bloc:
            valeurs = (tard.production[i], tard.emplois[i], tard.salaires[i], tard.prix[i] / tard.prix_menages)
            print(f"{BRANCHES[tard.economie.branches[i]]:44}" + "".join(f"{_ecart(x):>12}" for x in valeurs))
        if bloc[0] == rang[0]:
            print("  …")
    print("\nSalaires et prix comparés à ce que paient les ménages. Le total des emplois est donné, seule leur place change")
    if tard.consommation > 1 > tard.pib:
        print("La consommation monte quand le PIB baisse : nos prix montent et l'étranger paie une part, ce qui reste incertain")


def afficher_controles() -> None:
    tous, essai = comparaisons(), ""
    print(f"{'':44}{'Publié':>10}{'Obtenu':>10}")
    for x in tous:
        if x.essai != essai:
            essai = x.essai
            print(f"{essai} ({x.source})")
        print(f"  {x.nom:42}{_signe(x.publie, 2):>10}{_signe(x.obtenu, 2):>10} %{'' if x.tenu else '  hors tolérance'}")
    print(
        f"\n{sum(x.tenu for x in tous)} résultats publiés sur {len(tous)} retrouvés à un quart près, avec les réactions de chaque étude"
    )
    print("Ce sont d'autres modèles de la même famille : ils contrôlent le calcul, pas que l'économie se comporte ainsi")


def lire_options(pays: str, options: list[str]) -> tuple[str, Choc, dict[str, float], str, int | None]:
    """(what to show, shock, changed choices, title, starting year)."""
    mode, changes, champs, titres, fichiers, exonerees, annee = "", {}, {}, [], [], [], None
    for o in options:
        cle, egal, valeur = o.partition("=")
        nom, _, branche = cle.partition(":")
        if branche and branche not in BRANCHES:
            raise ValueError(f"unknown branch « {branche} », choose among {', '.join(BRANCHES)}")
        if not egal and cle in {"sensibilites", "choix", "controles"} and not mode:
            mode = cle
        elif branche and nom in PAR_BRANCHE and egal:
            champs.setdefault(PAR_BRANCHE[nom], {})[branche] = float(valeur) / 100
            titres.append(f"{nom} {BRANCHES[branche].lower()} {_signe(float(valeur))} %")
        elif branche and nom == "exoneration":
            exonerees.append(branche)
        elif cle in SIMPLES and egal:
            champs[cle] = float(valeur)
            unite = "par tonne" if cle == "carbone" else "point de PIB"
            titres.append(f"{cle} {_signe(float(valeur), 0 if cle == 'carbone' else 1)} {unite}")
        elif cle == "recettes" and egal:
            champs[cle] = valeur
        elif cle == "annee" and egal:
            annee = int(valeur)
        elif cle in ("scenario", "reforme") and egal:
            fichiers.append((cle, valeur))
        elif cle in lire_reactions() and egal:
            changes[cle] = float(valeur)
        else:
            raise ValueError(f"« {o} » is neither a shock, nor a choice with its value: see `python lancer.py equilibre`")
    if exonerees:
        champs["exonerees"] = tuple(exonerees)
    if fichiers and (champs or len(fichiers) > 1):
        raise ValueError("a scenario or a reform is read alone")
    if mode in ("choix", "controles") and (fichiers or champs or changes or annee):
        raise ValueError(f"nothing else is read with `{mode}`")
    if fichiers and fichiers[0][0] == "scenario":
        choc, titre, annee = depuis_scenario(Path(fichiers[0][1]), pays, annee)
        return mode, choc, changes, titre, annee
    if fichiers:
        choc, titre, autres = depuis_reforme(Path(fichiers[0][1]))
        if autres:
            titre += ". Ses impôts et prestations passent d'une poche à l'autre et ne déplacent rien dans ce modèle"
        return mode, choc, changes, titre, annee
    return mode, Choc(**champs), changes, " ; ".join(titres)[:1].upper() + " ; ".join(titres)[1:], annee


def lancer_equilibre(options: list[str], pays: str = "fr") -> int:
    try:
        mode, choc, changes, titre, annee = lire_options(pays, options)
        if mode == "controles":
            afficher_controles()
        elif mode == "choix":
            for r in lire_reactions().values():
                bornes = " à ".join(f"{x:g}".replace(".", ",") for x in r.plage)
                print(f"{r.nom} [{r.cle}] : {r.valeur:g}".replace(".", ",") + f", de {bornes}. {r.source}")
        elif mode == "sensibilites":
            choc = choc if choc != Choc() else EXEMPLES[0][1]
            print(f"{titre or EXEMPLES[0][0]} : emplois qui changent de branche, en %, aux deux bouts de chaque plage\n")
            for nom, bas, haut in sensibilites(pays, choc, annee):
                print(f"{nom:98}{nombre(bas, 1):>6}{nombre(haut, 1):>6}")
        elif choc == Choc() and titre:
            print(f"{titre}. Aucun achat public ne change : rien à lire par branche")
        elif choc == Choc():
            comparer(pays, changes, annee)
        else:
            detailler(pays, changes, choc, titre, annee)
    except (ValueError, OSError) as e:
        print(e)
        return 2
    return 0
