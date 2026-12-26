"""`python lancer.py prospective`: France in 2070 under several climates, populations and productivities, and what each asks for.

python lancer.py prospective                                  # seven worlds side by side
python lancer.py prospective climat=transition productivite=ia   # a world of your own; what is not named stays central
python lancer.py prospective pieces                           # each climate, population and productivity alone, and which matters most
python lancer.py prospective reforme=reformes/cotisations-contre-tva.toml   # does a reform hold in every world?
python lancer.py prospective tout_va_mal depense_tenue=1      # a named world, public spending that does not follow activity
python lancer.py prospective choix                            # where every piece comes from
python lancer.py prospective controles
"""

from pathlib import Path

from modules.branches.nombres import nombre
from modules.generations.modele import DEPART, FIN
from modules.prospective.lecture import (
    Bilan,
    bilan,
    controles,
    poids_des_dimensions,
    reforme,
    selon_la_depense,
    une_par_une,
)
from modules.prospective.modele import DIMENSIONS, Monde, brut, depense_tenue, mondes, simuler

NOMS = {"climat": "Climat", "demographie": "Population", "productivite": "Productivité"}
ANNEES = (2025, 2030, 2040, 2050, 2060, 2070)


def _signe(x: float, decimales: int = 0) -> str:
    texte = nombre(x, decimales)
    return texte if texte.startswith("−") or round(x, decimales) == 0 else f"+{texte}"


def _entete() -> None:
    print(f"{'':62}{'PIB':>8}{'par hab.':>10}{'Retraites':>11}{'Dette':>8}{'Effort':>9}")
    print(f"{'':62}{f'% depuis {DEPART}':>18}{'% du PIB':>19}{'pts PIB':>9}")


def _ligne(nom: str, b: Bilan) -> None:
    print(
        f"{nom:62}{_signe(b.pib):>8}{_signe(b.pib_par_habitant):>10}{nombre(b.retraites, 1):>11}{nombre(b.dette):>8}{_signe(b.effort, 1):>9}"
    )


def _legende() -> None:
    print(f"\nEffort : à trouver chaque année, en impôts ou en économies, pour que la dette de {FIN} soit celle de {DEPART}.")
    print("Il monte de 2028 à 2037. Il s'ajoute à celui déjà prévu pour 2026 et 2027. Aucun de ces mondes n'est une prévision")


def comparer() -> None:
    print(f"La France en {FIN} dans {len(mondes())} mondes, sans nouvelle réforme\n")
    _entete()
    for m in mondes().values():
        _ligne(m.nom, bilan(m))
    _legende()


def detailler(m: Monde, tenue: float | None) -> None:
    print(m.nom)
    for d in DIMENSIONS:
        print(f"  {NOMS[d]} : {brut()[d][getattr(m, d)]['nom']}")
    p = simuler(m, tenue=tenue)
    print(f"\n{'':44}" + "".join(f"{a:>8}" for a in ANNEES))
    for nom, lire, d in (
        ("PIB en volume, 100 en 2025", lambda a: 100 * a.pib, 0),
        ("Retraites, % du PIB", lambda a: a.depenses["retraites"], 1),
        ("Toutes les dépenses hors intérêts, % du PIB", lambda a: sum(a.depenses.values()), 1),
        ("Recettes, % du PIB", lambda a: sum(a.recettes.values()), 1),
        ("Dette, % du PIB", lambda a: a.dette, 0),
    ):
        print(f"{nom:44}" + "".join(f"{nombre(lire(p[a]), d):>8}" for a in ANNEES))
    print(
        f"\nEffort pour ramener la dette de {FIN} à celle de {DEPART} : {_signe(bilan(m, tenue=tenue).effort, 1)} points de PIB par an"
    )
    if tenue is None and brut()["climat"][m.climat].get("pertes"):
        suit, tient = selon_la_depense(m)
        print(f"  {_signe(suit, 1)} si la dépense publique baisse avec l'activité, {_signe(tient, 1)} si elle ne baisse pas")


def afficher_pieces() -> None:
    print("Une pièce change, les deux autres restent centrales\n")
    _entete()
    for d, lignes in une_par_une().items():
        print(NOMS[d])
        for b in lignes.values():
            _ligne("  " + b.monde.nom, b)
    parts, bas, haut = poids_des_dimensions()
    print(f"\nToutes les combinaisons : effort de {_signe(bas, 1)} à {_signe(haut, 1)} points de PIB")
    ordre = sorted(parts, key=lambda d: -parts[d])
    print("Part des écarts expliquée : " + ", ".join(f"{NOMS[d].lower()} {nombre(100 * parts[d])} %" for d in ordre))
    print("Cette part dépend des pièces écrites dans hypotheses/prospective.toml, pas de leurs chances d'arriver")


def afficher_reforme(chemin: Path) -> None:
    nom, lignes = reforme(chemin)
    print(f"{nom}, dans chaque monde, avant tout effet sur l'activité\n")
    print(f"{'':62}{f'Dette {FIN}':>12}{'Effort sans':>13}{'avec':>7}")
    for k, (dette, sans, avec) in lignes.items():
        print(f"{mondes()[k].nom:62}{_signe(dette, 1):>12}{_signe(sans, 1):>13}{_signe(avec, 1):>7}")
    print("\nDette en points de PIB, effort en points de PIB par an. Une mesure garde ici sa part du PIB :")
    print("ce qu'elle ajoute à la dette change donc peu d'un monde à l'autre, mais pas l'effort qui reste à trouver")


def afficher_choix() -> None:
    for d in DIMENSIONS:
        print(NOMS[d])
        for k, x in brut()[d].items():
            print(f"  {x['nom']} [{d}={k}]. {x.get('source', 'Insee, projections de population 2026')}")
    r = depense_tenue()
    bornes = " à ".join(f"{x:g}".replace(".", ",") for x in r.plage)
    print(f"{r.nom} [depense_tenue] : {f'{r.valeur:g}'.replace('.', ',')}, de {bornes}. {r.source}")


def afficher_controles() -> None:
    tous = controles()
    for x in tous:
        print(
            f"{x.nom}\n  publié {_signe(x.publie, 1)}, obtenu {_signe(x.obtenu, 1)} {x.unite}{'' if x.tenu else '  hors tolérance'}. {x.source}"
        )
    print(
        f"\n{sum(x.tenu for x in tous)} sur {len(tous)} à un quart près. Population et productivité : voir `python lancer.py generations controles`"
    )


def lancer_prospective(options: list[str]) -> int:
    try:
        mode, pieces, monde, tenue, chemin = "", {}, None, None, None
        for o in options:
            cle, egal, valeur = o.partition("=")
            if o in ("pieces", "choix", "controles") and not mode:
                mode = o
            elif o in mondes() and monde is None:
                monde = mondes()[o]
            elif cle in DIMENSIONS and egal:
                pieces[cle] = valeur
            elif cle == "depense_tenue" and egal:
                tenue = float(valeur.replace(",", "."))
                if not 0 <= tenue <= 1:
                    raise ValueError("`depense_tenue` is a share, between 0 and 1")
            elif cle == "reforme" and egal:
                chemin = Path(valeur)
            else:
                raise ValueError(
                    f"Inconnu : {o}. Mondes : {', '.join(mondes())}. Pièces : {', '.join(f'{d}=' for d in DIMENSIONS)}"
                )
        if len(options) > 1 and (mode or chemin):
            raise ValueError(f"nothing else is read with `{mode or 'reforme='}`")
        if monde and pieces:
            raise ValueError("a named world is read as it is: name its pieces instead to change one")
        if mode:
            {"pieces": afficher_pieces, "choix": afficher_choix, "controles": afficher_controles}[mode]()
        elif chemin:
            afficher_reforme(chemin)
        elif monde or pieces or tenue is not None:
            detailler(monde or Monde("Un monde composé ici", **pieces), tenue)
        else:
            comparer()
    except (ValueError, OSError) as e:
        print(e)
        return 2
    return 0
