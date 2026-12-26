"""`python lancer.py regalien`: defence, police, rescue, courts, prisons, diplomacy and asylum, budgets and organisation only.

python lancer.py regalien                                 # every country, in % of GDP
python lancer.py regalien fr                              # one country: who pays, its budget, who is in charge
python lancer.py regalien cible defense 3.5 2035          # what a target costs, and what it adds to the debt
python lancer.py regalien cible defense 3.5 2035 pays=de depart=2.1 debut=2027
"""

from modules.branches.nombres import nombre
from modules.dette_publique.scenarios import charger_pack
from modules.regalien.cible import viser
from modules.regalien.extraire import NIVEAUX
from modules.regalien.lecture import (
    ORDRE,
    budgets,
    derniere_annee,
    domaines,
    emplois,
    fiche_pays,
    niveaux,
    organisation,
    pack,
    part_du_pib,
    pays_couverts,
    services,
)
from socle.grand_livre import ETAPES

MAX_NOMS = 6


def _part(x: float | None) -> str:
    return "–" if x is None else nombre(x, 2)


def comparer() -> None:
    codes = pays_couverts()
    annees = {c: derniere_annee(c) for c in codes}
    print("Missions régaliennes, toutes administrations publiques, en % du PIB\n")
    print(f"{'':34}" + "".join(f"{charger_pack(c).NOM:>14}" for c in codes))
    print(f"{'':34}" + "".join(f"{annees[c]:>14}" for c in codes))
    lignes = [(d.nom, d.fonctions) for d in domaines().values() if d.fonctions]
    for nom, fonctions in (lignes[0], ("Ordre public, justice comprise", (ORDRE,)), *((f"  {n}", f) for n, f in lignes[1:])):
        print(f"{nom:34}" + "".join(f"{_part(part_du_pib(c, fonctions, annees[c])):>14}" for c in codes))
    print("\nPart payée par l'État central, en % de ce que versent tous les niveaux")
    for nom, fonctions in (("Défense", ("GF02",)), ("Ordre public, justice comprise", (ORDRE,))):
        parts = [niveaux(c, fonctions, annees[c]).get("S1311", 0.0) for c in codes]
        print(f"{nom:34}" + "".join(f"{nombre(100 * p):>14}" for p in parts))
    print("\n– : non publié à part. « Ordre public » compte aussi la recherche et des dépenses non réparties")
    muets = [d.nom.lower() for d in domaines().values() if not d.fonctions]
    print(f"Sans code propre dans les comptes nationaux, donc absents : {', '.join(muets)}")


def _liste(noms: list[str]) -> str:
    reste = f" et {len(noms) - MAX_NOMS} autres" if len(noms) > MAX_NOMS else ""
    return ", ".join(noms[:MAX_NOMS]) + reste


def _comptes(pays: str, fonctions: tuple[str, ...], annee: int) -> str | None:
    if (part := part_du_pib(pays, fonctions, annee)) is None:
        return None
    qui = ", ".join(f"{NIVEAUX[n]} {nombre(100 * x)} %" for n, x in niveaux(pays, fonctions, annee).items())
    return f"  Comptes nationaux {annee} : {nombre(part, 2)} % du PIB" + (f". Payé par : {qui}" if qui else "")


def decrire(pays: str) -> None:
    annee, fiche = derniere_annee(pays), fiche_pays(pays)
    monnaie, dirigeants, absents = pack(pays).monnaie, {}, []
    print(f"{charger_pack(pays).NOM}, missions régaliennes\n\nOrdre public, justice comprise\n{_comptes(pays, (ORDRE,), annee)}")
    for code, d in domaines().items():
        lignes = [x for x in (_comptes(pays, d.fonctions, annee),) if x]
        if lus := budgets(pays, code):
            montants = (f"{nombre(b.total / 1e3, 1)} Md{monnaie} {ETAPES[b.etape]} {b.annee}" for b in lus)
            lignes.append("  Budget de l'État : " + ", ".join(montants))
        if (n := emplois(pays, code)) is not None:
            emploi = nombre(n) if n else "aucun compté ici, ses agents relèvent d'autres programmes"
            lignes.append(f"  Emplois payés par l'État, {fiche.emplois['annee']} : {emploi}")
        o = organisation(pays, code)
        dirigeants |= o.responsables
        if o.responsables:
            lignes.append(f"  En charge : {', '.join(o.responsables.values())}")
        if o.operateurs:
            total, noms = nombre(sum(m for _, m in o.operateurs)), _liste([n for n, _ in o.operateurs])
            lignes.append(f"  Opérateurs, {total} M{monnaie} au projet de budget le plus récent : {noms}")
        if lignes:
            notes = (d.note, fiche.domaines[code].note if code in fiche.domaines else "")
            print("\n".join([f"\n{d.nom}", *lignes, *(f"  {x}" for x in notes if x)]))
        else:
            absents.append(d.nom)
    if absents:
        print(f"\nNon publié à part : {', '.join(absents)}")
    if any(composition := {nom: services(pays, code) for code, nom in dirigeants.items()}.values()):
        print("\nCe que comprennent les ministères en charge")
        for nom, noms in zip(dirigeants.values(), composition, strict=True):
            if noms:
                print(f"  {nom} : {_liste(noms)}")
    if not fiche.domaines:
        print("\nLe budget propre de l'État et son organisation ne sont pas encore décrits pour ce pays")
    if fiche.budgets:
        print(
            "\nLe budget de l'État laisse de côté les cotisations de retraite de ses agents : ses montants sont inférieurs aux comptes nationaux"
        )


def afficher_cible(pays: str, domaine: str, cible: float, fin: int, debut: int, depart: float | None) -> None:
    t, monnaie = viser(pays, domaine, cible, fin, debut, depart), pack(pays).monnaie
    origine = f"comptes nationaux {t.annee_depart}" if t.annee_depart else "point de départ donné"
    print(
        f"{charger_pack(pays).NOM}, {domaines()[domaine].nom.lower()} : de {nombre(t.depart, 2)} à {nombre(cible, 2)} % du PIB en {fin} ({origine})\n"
    )
    print("Année   % du PIB   en plus, Md" + monnaie)
    for a, x in t.points.items():
        print(f"{a}{nombre(x, 2):>12}{nombre(t.montants[a] / 1e3, 1):>14}")
    if t.dettes:
        annee, (_, bas), (_, haut) = max(t.points), t.dettes.bas, t.dettes.haut
        print(
            f"\nSans rien pour le financer, dette publique en {annee} : {nombre(bas, 1)} à {nombre(haut, 1)} points de PIB en plus, selon l'école"
        )
        print("Compté comme des dépenses courantes. Achats à l'étranger, et donc effet plus faible sur l'activité, non modélisés")
    if domaine == "defense":
        print(
            "L'OTAN compte aussi les pensions militaires : partir du chiffre de l'OTAN avec depart= pour lire une cible de l'OTAN"
        )


def lancer_regalien(options: list[str]) -> int:
    reglages = dict(o.split("=", 1) for o in options if "=" in o)
    seuls = [o for o in options if "=" not in o]
    try:
        match seuls:
            case [] if not reglages:
                comparer()
            case [pays] if not reglages and pays in pays_couverts():
                decrire(pays)
            case ["cible", domaine, cible, fin] if not set(reglages) - {"pays", "depart", "debut"}:
                if domaine not in domaines():
                    raise ValueError(f"Domaine inconnu : {domaine}. Au choix : {', '.join(domaines())}")
                if reglages.get("pays", "fr") not in pays_couverts():
                    raise ValueError(f"Pays inconnu : {reglages['pays']}. Au choix : {', '.join(pays_couverts())}")
                depart = float(reglages["depart"]) if "depart" in reglages else None
                afficher_cible(
                    reglages.get("pays", "fr"), domaine, float(cible), int(fin), int(reglages.get("debut", 2027)), depart
                )
            case _:
                print(__doc__)
                return 2
    except ValueError as e:
        print(e)
        return 2
    return 0
