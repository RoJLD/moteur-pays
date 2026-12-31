"""Does every euro paid reach someone, and does the circuit give what Mésange publishes?"""

from modules.branches.nombres import nombre
from modules.circuit.calage import TOLERANCE, lire_comportements, lire_reactions, lire_variantes, rejouer
from modules.circuit.economie import lire_economie
from modules.circuit.modele import MESURES, simuler
from modules.dette_publique.controles import Controle, Ligne

NOMS_USAGES = {"calage": "ayant servi à régler les vitesses", "contrôle": "laissés de côté pendant le réglage"}
VOLUMES = {"pib": "PIB", "solde_public": "solde public"}
PRIX = {"prix_consommation": "prix à la consommation"}


def fermeture(code: str) -> Controle:
    eco, c, lignes = lire_economie(code), lire_comportements(), []
    for mesure, nom in MESURES.items():
        etats = simuler(eco, c, {mesure: (1.0,)}, 30, taux=0.02)
        pire = max(abs(sum(e.soldes.values())) for e in etats)
        lignes.append(Ligne(nom, "soldes des cinq secteurs de somme nulle", nombre(pire, 6), "ok" if pire < 1e-6 else "echec"))
    return Controle("Ce que l'un paie, un autre le reçoit", lignes, origine="calcul")


def comparaison(code: str, nom: str, usages: tuple[str, ...], resultats: dict[str, str]) -> Controle:
    eco, c, lignes = lire_economie(code), lire_comportements(), []
    for v in lire_variantes():
        if v.usage not in usages:
            continue
        trouve = rejouer(eco, c, v)
        for resultat in [x for x in resultats if x in v.publie]:
            for annee, x, publie in zip(v.annees, trouve[resultat], v.publie[resultat], strict=True):
                lignes.append(
                    Ligne(
                        f"{v.titre}, {resultats[resultat]}, année {annee}",
                        f"{nombre(publie, 2)} à {nombre(TOLERANCE, 1)} près",
                        nombre(x, 2),
                        "ok" if abs(x - publie) <= TOLERANCE else "echec",
                    )
                )
    return Controle(nom, lignes, origine="calcul")


def plages() -> Controle:
    return Controle(
        "Chaque réaction reste dans sa plage",
        [
            Ligne(
                r.nom,
                f"entre {nombre(r.plage[0], 2)} et {nombre(r.plage[1], 2)}",
                nombre(r.valeur, 2),
                "ok" if r.plage[0] <= r.valeur <= r.plage[1] else "echec",
                "Au bord de la plage" if r.origine == "calée" and r.valeur in r.plage else "",
            )
            for r in lire_reactions().values()
        ],
        origine="calcul",
    )


def controler(code: str) -> list[Controle]:
    volumes = [comparaison(code, f"Résultats publiés {nom}", (u,), VOLUMES) for u, nom in NOMS_USAGES.items()]
    return [fermeture(code), *volumes, comparaison(code, "Prix des mêmes publications", tuple(NOMS_USAGES), PRIX), plages()]
