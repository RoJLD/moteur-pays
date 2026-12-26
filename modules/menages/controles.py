"""Do the forty groups add up to what is published, and do they look like what Insee finds with its own survey?"""

from pathlib import Path

from modules.branches.nombres import nombre, pourcent
from modules.dette_publique.controles import Controle, Ligne
from modules.menages.population import construire
from packs.commun import Dossier
from packs.menages import POSTES, QUINTILES, SERVICES, TYPES, charger

TOLERANCE = 0.02  # 2 points of the total, as for the content of branches
PACKS = Path(__file__).parents[2] / "packs"


def totaux(code: str) -> Controle:
    pop, m, lignes = construire(code), charger(code), []
    for poste in [*POSTES, *SERVICES]:
        ecarts = []
        for champ, connus, publie in (("quintile", QUINTILES, m.quintile), ("type", TYPES, m.type)):
            for k in connus:
                trouve = sum(g.revenu if poste == "B6G" else g.montants[poste] for g in pop.groupes if getattr(g, champ) == k)
                ecarts.append(abs(trouve - publie[poste][k]))
        nom = POSTES[poste][1] if poste in POSTES else f"Services publics reçus : {SERVICES[poste]}"
        etat = "ok" if max(ecarts) < 1 else "echec"
        lignes.append(Ligne(nom, "totaux publiés à 1 M€ près", f"{nombre(max(ecarts), 1)} M€ au plus", etat))
    return Controle("Les quarante groupes redonnent les totaux publiés", lignes, origine="calcul")


def comparaisons(code: str) -> Controle:
    pop, publies, lignes = construire(code), Dossier(PACKS / code / "menages").toml("publies.toml"), []
    mesures = {
        "prelevements_directs": ("Part des impôts directs", lambda g: g.montants["D5"]),
        "niveau_de_vie": ("Part du revenu disponible", lambda g: g.revenu),
    }
    for cle, (nom, mesure) in mesures.items():
        fiche = publies[cle]
        par_unite = {
            q: sum(mesure(g) for g in pop.groupes if g.quintile == q) / sum(g.unites for g in pop.groupes if g.quintile == q)
            for q in QUINTILES
        }
        for q, texte in QUINTILES.items():
            publie = fiche[q] / sum(fiche[x] for x in QUINTILES)
            trouve = par_unite[q] / sum(par_unite.values())
            lignes.append(
                Ligne(
                    f"{nom}, {texte.lower()}",
                    f"{pourcent(publie, 1)} à 2 points près",
                    pourcent(trouve, 1),
                    "ok" if abs(trouve - publie) <= TOLERANCE else "echec",
                    fiche["source"],
                )
            )
    return Controle("Face à l'enquête de l'Insee", lignes, origine="calcul")


def controler(code: str) -> list[Controle]:
    return [totaux(code), comparaisons(code)]
