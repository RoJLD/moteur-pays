"""`python lancer.py dsge`: the same measures in a model where households and firms look ahead.

python lancer.py dsge                                    # seven measures, 1 point of GDP each, beside the circuit
python lancer.py dsge tva                                # one of them, year by year
python lancer.py dsge tva=-0.5 prestations=0.5           # several at once; a negative amount brings money in
python lancer.py dsge tva part_contraints=0.2            # another choice for this run
python lancer.py dsge fonctionnement financement=travail # who pays in the end: forfait, travail or depenses
python lancer.py dsge sensibilites tva                   # which choices matter most, five years on
python lancer.py dsge choix                              # the choices, their ranges and sources
python lancer.py dsge controles                          # against two published models of the same kind
"""

from modules.branches.nombres import nombre
from modules.circuit.calage import lire_comportements
from modules.circuit.economie import lire_economie
from modules.circuit.modele import MESURES, nommer
from modules.circuit.modele import simuler as simuler_circuit
from modules.dsge.lecture import comparaison, sensibilites
from modules.dsge.modele import FINANCEMENTS, Annee, a_long_terme, lire_choix, lire_reactions, simuler
from modules.dsge.resolution import SansSolution

ANNEES = (1, 2, 5, 10)
COLONNES = {
    "pib": "PIB", "consommation": "Consommation", "investissement": "Investissement", "emploi": "Heures",
    "salaires": "Salaire net", "prix_consommation": "Prix", "solde_public": "Solde public", "dette": "Dette",
}  # fmt: skip


def _signe(x: float, decimales: int = 2) -> str:
    texte = nombre(x, decimales)
    return texte if texte.startswith("−") or round(x, decimales) == 0 else f"+{texte}"


def comparer(code: str, changes: dict) -> None:
    c, eco = lire_choix(changes), lire_economie(code)
    print("PIB, écart en %, pour une mesure permanente qui coûte 1 point de PIB aux finances publiques")
    print(f"Dans le DSGE, elle est annoncée le premier jour et remboursée peu à peu par {FINANCEMENTS[c.financement]}\n")
    print(f"{'':42}{'DSGE':^34}{'Circuit':^28}")
    print(
        f"{'':42}" + "".join(f"{f'an {a}':>7}" for a in ANNEES) + f"{'à terme':>9}" + "".join(f"{f'an {a}':>7}" for a in ANNEES)
    )
    for m in MESURES:
        etats, circuit = simuler(code, c, {m: (1.0,)}, 10), simuler_circuit(eco, lire_comportements(), {m: (1.0,)}, 10)
        ligne = "".join(f"{_signe(etats[a - 1].pib):>7}" for a in ANNEES)
        ligne += f"{_signe(a_long_terme(code, c, {m: 1.0}).pib):>9}" + "".join(f"{_signe(circuit[a - 1].pib):>7}" for a in ANNEES)
        print(f"{nommer(m, 1.0):42}{ligne}")
    print(
        "\nLe circuit n'anticipe rien et personne n'y rembourse la dette. Les deux ont tort quelque part : ils se lisent ensemble"
    )


def detailler(code: str, mesures: dict[str, float], changes: dict) -> None:
    c = lire_choix(changes)
    print(" ; ".join(f"{nommer(m, x)} : {nombre(abs(x), 2)} point de PIB" for m, x in mesures.items()))
    print(f"La dette est remboursée peu à peu par {FINANCEMENTS[c.financement]}. Écarts en %, solde et dette en points de PIB\n")
    print(f"{'Année':8}" + "".join(f"{n:>{max(len(n), 6) + 3}}" for n in COLONNES.values()))
    etats: list[tuple[str, Annee]] = [
        (str(i), e) for i, e in enumerate(simuler(code, c, {m: (x,) for m, x in mesures.items()}, 10), 1)
    ]
    for nom, e in [*etats, ("À terme", a_long_terme(code, c, mesures))]:
        print(f"{nom:8}" + "".join(f"{_signe(getattr(e, k)):>{max(len(n), 6) + 3}}" for k, n in COLONNES.items()))
    print("\nLe solde public est compté avant le remboursement de la dette et ses intérêts")


def afficher_controles(code: str) -> None:
    lignes = comparaison(code).lignes
    for x in lignes:
        print(f"[{'passe' if x.etat == 'ok' else 'ÉCHOUE'}] {x.objet} : publié {x.attendu}, obtenu {x.obtenu}")
    print(
        f"\n{sum(x.etat == 'ok' for x in lignes)} sur {len(lignes)} passent. Aucun de ces résultats n'a servi à régler le modèle"
    )


def lire_options(options: list[str]) -> tuple[dict[str, float], dict[str, float | str]]:
    mesures, changes = {}, {}
    for o in options:
        cle, _, valeur = o.partition("=")
        if cle == "financement":
            changes[cle] = valeur
        elif cle in MESURES:
            mesures[cle] = float(valeur.replace(",", ".")) if valeur else 1.0
        elif valeur:
            changes[cle] = float(valeur.replace(",", "."))
        else:
            raise ValueError(f"« {cle} » is neither a measure ({', '.join(MESURES)}) nor a choice with its value")
    return mesures, changes


def lancer_dsge(options: list[str], code: str = "fr") -> int:
    try:
        if options == ["controles"]:
            afficher_controles(code)
        elif options == ["choix"]:
            for r in lire_reactions().values():
                bornes = " à ".join(f"{x:g}".replace(".", ",") for x in r.plage)
                print(f"{r.nom} [{r.cle}] : {r.valeur:g}".replace(".", ",") + f", de {bornes}. {r.source or 'Choix, sans étude'}")
        elif len(options) == 2 and options[0] == "sensibilites" and options[1] in MESURES:
            print(f"{nommer(options[1], 1.0)}, 1 point de PIB : PIB la cinquième année, aux deux bouts de chaque plage\n")
            for nom, bas, haut in sensibilites(code, options[1], 5):
                print(f"{nom:94}{_signe(bas):>7}{_signe(haut):>7}")
        else:
            mesures, changes = lire_options(options)
            detailler(code, mesures, changes) if mesures else comparer(code, changes)
    except (ValueError, SansSolution) as e:
        print(e)
        return 2
    return 0
