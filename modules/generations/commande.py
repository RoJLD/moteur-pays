"""`python lancer.py generations`: pensions, care and debt until 2070, and which generation pays for each way out.

python lancer.py generations                              # until 2070, if nothing changes
python lancer.py generations issues                       # eight ways to bring the debt back to its level of 2025, and who pays
python lancer.py generations issues cible=150             # the same for another debt in 2070, in % of GDP
python lancer.py generations age=1 cotisations=0.5        # several levers at once
python lancer.py generations population=fecondite_basse productivite=1  # another future
python lancer.py generations comptes                      # what each generation still receives and pays
python lancer.py generations sensibilites                 # which choices matter most in 2070
python lancer.py generations choix                        # the choices, their ranges and sources
python lancer.py generations controles                    # against published projections
"""

from modules.branches.nombres import nombre
from modules.generations.lecture import NAISSANCES, compte, controles, issues, net, salaires, sensibilites
from modules.generations.modele import (
    DEPART,
    DEPENSES,
    FIN,
    LEVIERS,
    RECETTES,
    Choix,
    Projection,
    lire_choix,
    lire_population,
    lire_reactions,
    projeter,
)

ANNEES = (2025, 2030, 2040, 2050, 2060, 2070)
NOMS = {
    "retraites": "Retraites",
    "sante": "Santé",
    "autonomie": "Autonomie",
    "ecole": "École",
    "superieur": "Enseignement supérieur",
    "famille": "Prestations familiales",
    "petite_enfance": "Accueil des jeunes enfants",
    "chomage": "Chômage",
    "solidarite": "Solidarité, logement, invalidité",
    "commun": "Services communs à tous",
}
MODES = {"", "issues", "comptes", "sensibilites", "choix", "controles"}


def _signe(x: float, decimales: int = 0) -> str:
    texte = nombre(x, decimales)
    return texte if texte.startswith("−") or round(x, decimales) == 0 else f"+{texte}"


def _montant(levier: str, x: float) -> str:
    nom, unite, _, _ = LEVIERS[levier]
    if x >= 2:
        unite = {"an": "ans", "point de PIB": "points de PIB"}.get(unite, unite)
    return f"{nom} : {nombre(x, 1 if x >= 2 else 2)} {unite}"


def _titre(texte: str, colonnes: tuple[int, ...]) -> None:
    print(f"{texte:44}" + "".join(f"{x:>8}" for x in colonnes))


def afficher(p: Projection) -> None:
    _titre("En % du PIB", ANNEES)
    for k, nom in NOMS.items():
        print(f"  {nom:42}" + "".join(f"{nombre(p[a].depenses[k], 1):>8}" for a in ANNEES))
    lignes = (
        ("Dépenses hors intérêts", lambda a: sum(a.depenses.values())),
        ("Recettes", lambda a: sum(a.recettes.values())),
        ("Solde public, intérêts compris", lambda a: a.solde),
        ("Dette publique", lambda a: a.dette),
    )
    for nom, lire in lignes:
        print(f"{nom:44}" + "".join(f"{nombre(lire(p[a]), 1):>8}" for a in ANNEES))
    print(f"\n{'Personnes en emploi par retraité':44}" + "".join(f"{nombre(p[a].actifs / p[a].retraites, 2):>8}" for a in ANNEES))
    print(
        f"{'Pension moyenne face aux salaires, 2025 = 100':44}"
        + "".join(f"{nombre(100 * p[a].pension_relative):>8}" for a in ANNEES)
    )
    print(f"{'PIB en volume, 2025 = 100':44}" + "".join(f"{nombre(100 * p[a].pib):>8}" for a in ANNEES))
    print(
        "\nAucune réaction de l'activité aux impôts ni aux dépenses : ce calcul dit qui paie, le circuit et le DSGE disent ce qui suit"
    )


def afficher_leviers(p: Projection, sans: Projection, leviers: dict[str, float]) -> None:
    for k, x in leviers.items():
        print(f"{_montant(k, x)}, atteint en dix ans à partir de 2028")
    print()
    afficher(p)
    print(f"Dette de 2070 sans rien changer : {nombre(sans[FIN].dette)} % du PIB\n")
    _titre("Reste de la vie, en milliers d'euros", NAISSANCES)
    print(f"{'  Reçu moins payé, écart':44}" + "".join(f"{_signe((net(p, b) - net(sans, b)) / 1e3):>8}" for b in NAISSANCES))
    if leviers.get("age"):
        print(f"{'  Salaires gagnés en travaillant plus':44}" + "".join(f"{_signe((salaires(p, b) - salaires(sans, b)) / 1e3):>8}" for b in NAISSANCES))  # fmt: skip


def afficher_issues(pays: str, c: Choix, cible: float, population: str) -> None:
    sans = projeter(pays, c, population)[FIN].dette
    print(
        f"Ramener la dette de 2070 de {nombre(sans)} à {nombre(cible)} % du PIB par un seul levier, atteint en dix ans à partir de 2028"
    )
    print("Écart sur le reste de la vie, en milliers d'euros par personne, selon l'année de naissance\n")
    print(f"{'':58}" + "".join(f"{b:>6}" for b in NAISSANCES))
    for x in issues(pays, c, cible, population):
        if x.montant is None:
            print(f"{LEVIERS[x.levier][0]} : ne suffit pas à lui seul")
            continue
        print(f"{_montant(x.levier, x.montant):58}" + "".join(f"{_signe(v / 1e3):>6}" for v in x.effets.values()))
        if x.levier == "age":
            print(
                f"{'  salaires gagnés en plus, non comptés au-dessus':58}"
                + "".join(f"{_signe(v / 1e3):>6}" for v in x.gains.values())
            )
    print("\nNe rien faire ne coûte rien ici à personne avant 2070 : la dette reste alors à ceux qui suivent")
    print("Aucun levier ne fait réagir l'activité, sauf l'âge de départ, qui change le nombre de personnes en emploi")


def afficher_comptes(p: Projection) -> None:
    print("Ce que chaque génération recevra et paiera de 2026 à la fin de sa vie, en milliers d'euros par personne")
    print("Chaque année est ramenée aux salaires de 2025. Après 2070, chaque âge garde ce qu'il reçoit et paie en 2070\n")
    comptes = {b: compte(p, b) for b in NAISSANCES}
    _titre("Année de naissance", NAISSANCES)
    for k in DEPENSES:
        print(f"  {NOMS[k]:42}" + "".join(f"{nombre(comptes[b][k] / 1e3):>8}" for b in NAISSANCES))
    print(
        f"{'Impôts et cotisations':44}" + "".join(f"{nombre(sum(comptes[b][k] for k in RECETTES) / 1e3):>8}" for b in NAISSANCES)
    )
    print(f"{'Reçu moins payé':44}" + "".join(f"{_signe(sum(comptes[b].values()) / 1e3):>8}" for b in NAISSANCES))
    print("\nLe passé n'y est pas : les générations nées avant 2008 ont déjà reçu l'école et payé des impôts")


def afficher_controles(pays: str) -> None:
    tous = controles(pays)
    print(f"{'':66}{'Publié':>8}{'Obtenu':>8}")
    for x in tous:
        marque = "" if x.tenu else "  hors tolérance"
        print(
            f"{x.nom:66}{nombre(x.publie, 1):>8}{nombre(x.obtenu, 1):>8}  {x.unite}{' (a servi au calage)' if x.cale else ''}{marque}"
        )
    libres = [x for x in tous if not x.cale]
    print(
        f"\n{sum(x.tenu for x in libres)} résultats publiés sur {len(libres)} retrouvés, sans compter ceux qui ont servi au calage"
    )
    print("Sources : " + " ; ".join(dict.fromkeys(x.source for x in tous)))


def lire_options(pays: str, options: list[str]) -> tuple[str, dict[str, float], dict[str, float], str, float | None]:
    """(what to show, levers, changed choices, population, debt aimed at)."""
    mode, leviers, changes, population, cible = "", {}, {}, "central", None
    for o in options:
        cle, egal, valeur = o.partition("=")
        if not egal and cle in MODES and not mode:
            mode = cle
        elif cle == "population" and egal:
            population = valeur
            if valeur not in lire_population(pays):
                raise ValueError(f"unknown population « {valeur} », choose among {', '.join(lire_population(pays))}")
        elif cle == "cible" and egal:
            cible = float(valeur)
        elif cle in LEVIERS and egal:
            leviers[cle] = float(valeur)
        elif cle in lire_reactions() and egal:
            changes[cle] = float(valeur)
        else:
            raise ValueError(
                f"« {o} » is neither a lever ({', '.join(LEVIERS)}) nor a choice with its value ({', '.join(lire_reactions())})"
            )
    if cible is not None and mode != "issues":
        raise ValueError("cible= goes with `issues`")
    if leviers and mode:
        raise ValueError(f"levers are not read with `{mode}`")
    return mode, leviers, changes, population, cible


def lancer_generations(options: list[str], pays: str = "fr") -> int:
    try:
        mode, leviers, changes, population, cible = lire_options(pays, options)
        c = lire_choix(changes)
        p = projeter(pays, c, population)
        if mode == "controles":
            afficher_controles(pays)
        elif mode == "choix":
            for r in lire_reactions().values():
                bornes = " à ".join(f"{x:g}".replace(".", ",") for x in r.plage)
                print(f"{r.nom} [{r.cle}] : {r.valeur:g}".replace(".", ",") + f", de {bornes}. {r.source}")
        elif mode == "comptes":
            afficher_comptes(p)
        elif mode == "issues":
            afficher_issues(pays, c, p[DEPART].dette if cible is None else cible, population)
        elif mode == "sensibilites":
            print("Retraites et dette de 2070, en % du PIB, aux deux bouts de chaque plage\n")
            print(f"{'':90}{'Retraites':>12}{'Dette':>14}")
            for nom, a, b, da, db in sensibilites(pays, population):
                print(f"{nom:90}{nombre(a, 1):>6}{nombre(b, 1):>6}{nombre(da):>8}{nombre(db):>6}")
        elif leviers:
            afficher_leviers(projeter(pays, c, population, tuple(leviers.items())), p, leviers)
        else:
            afficher(p)
    except ValueError as e:
        print(e)
        return 2
    return 0
