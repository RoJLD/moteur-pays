"""Where the figures come from: the packs for what is observed, the engine for what a reform of this project promises."""

from datetime import date
from functools import cache
from pathlib import Path

from modules.dette_publique.scenarios import RACINE, charger_pack
from modules.evaluation.comparaison import Ecart, comparer
from modules.evaluation.promesse import EFFET, Evaluation, Promesse, completer, empreinte_promesses, lire_evaluation
from packs.structure import INDICATEURS, PAYS, structure

COMPTES = {
    "dette": ("Dette publique", "% du PIB", lambda a: 100 * a.dette / a.pib),
    "solde": ("Solde public", "% du PIB", lambda a: 100 * a.solde / a.pib),
    "depenses": ("Dépenses publiques", "% du PIB", lambda a: 100 * a.depenses / a.pib),
}
SERIES = {k: (nom, unite) for k, (nom, unite, _) in COMPTES.items()} | {k: x[:2] for k, x in INDICATEURS.items()}


def serie(pays: str, nom: str) -> dict[int, float]:
    if nom not in SERIES:
        raise ValueError(f"unknown series {nom}, choose among {', '.join(SERIES)}")
    if nom in COMPTES:
        return {a: COMPTES[nom][2](x) for a, x in charger_pack(pays).charger().apu.items()}
    return structure(pays).tableau_de_bord()[nom] if pays in PAYS else {}


def observer(pays: str, nom: str, annee: int) -> tuple[float, str] | None:
    lu = serie(pays, nom).get(annee)
    return None if lu is None else (lu, f"packs/{pays}, série « {SERIES[nom][0]} », {annee}")


@cache
def evaluations() -> dict[str, Evaluation]:
    """Every file of `packs/<country>/evaluations/`, with what the packs observe."""
    chemins = sorted((RACINE / "packs").glob("*/evaluations/*.toml"))
    return {f"{c.parent.parent.name}/{c.stem}": completer(lire_evaluation(c), observer) for c in chemins}


def comparer_pays(nom: str, pays: str, debut: int, fin: int) -> Ecart:
    tous = {p.parent.name for p in (RACINE / "packs").glob("*/pack.py")}
    return comparer({c: serie(c, nom) for c in sorted(tous)}, pays, debut, fin)


def promettre(chemin: Path) -> tuple[str, str, tuple[Promesse, ...]]:
    """What the engine promises for a reform file: its name, its country, and the effects of the last projected year.

    The range covers every reading the engine has: the circuit, the model that looks ahead, and each school of thought.
    """
    from modules.circuit.boucle import boucler
    from modules.reformes.reforme import activite, anticipee, chiffree, lire_reforme, selon_les_ecoles

    r = chiffree(lire_reforme(chemin))[0]
    annees, etats = activite(r)
    lues = selon_les_ecoles(r).values()
    fin, etat, retour = annees[-1], etats[-1], boucler(r.plan.pays, etats)[-1]
    dettes = [retour.dette, *(d for _, d in lues)]
    pibs = [retour.pib, anticipee(r)[-1][0], *(p for p, _ in lues)]

    def promesse(code: str, nom: str, unite: str, valeurs: list[float]) -> Promesse:
        ronds = [round(v, 2) + 0.0 for v in valeurs]
        bornes = {"bas": min(ronds), "haut": max(ronds)} if len(ronds) > 1 else {}
        return Promesse(code, nom, unite, EFFET, date(fin, 12, 31), ronds[0], "moteur-pays", **bornes)

    return r.plan.nom, r.plan.pays, (
        promesse("pib", "PIB, écart avec l'absence de réforme", "%", pibs),
        promesse("emploi", "Emploi, écart avec l'absence de réforme", "%", [etat.emploi]),
        promesse("solde", "Solde public, écart avec l'absence de réforme", "points de PIB", [etat.solde_public]),
        promesse("dette", "Dette publique, écart avec l'absence de réforme", "points de PIB", dettes),
    )  # fmt: skip


def en_toml(nom: str, pays: str, promesses: tuple[Promesse, ...], decidee_le: date) -> str:
    """An evaluation file ready to be completed, its promises frozen."""

    def texte(x: str) -> str:
        return '"' + x.replace("\\", "\\\\").replace('"', '\\"') + '"'

    lignes = [
        f"nom = {texte(nom)}",
        'source = "Effets calculés par moteur-pays, sans validation officielle"',
        f'pays = "{pays}"',
        f"decidee_le = {decidee_le}",
        "# en_vigueur_le = AAAA-MM-JJ",
        'responsable = "à compléter"',
        f'empreinte = "{empreinte_promesses(promesses)}"',
    ]
    for p in promesses:
        lignes += ["", "[[promesses]]", f'code = "{p.code}"', f"nom = {texte(p.nom)}", f'unite = "{p.unite}"']
        lignes += [f'portee = "{p.portee}"', f"echeance = {p.echeance}", f"cible = {p.cible}"]
        lignes += [] if p.bas is None else [f"bas = {p.bas}", f"haut = {p.haut}"]
        lignes += [f"source = {texte(p.source)}"]
    return "\n".join(lignes) + "\n"
