"""`python lancer.py comptes`: the budget and the books of a small institution, from a file that lists what happened.

python lancer.py comptes                          # the examples, all invented
python lancer.py comptes association              # one of them: its accounts, year by year
python lancer.py comptes chemin/vers/fichier.toml # your own; keep it out of a public repository
python lancer.py comptes commune registre.jsonl   # also save the register, chained entry by entry
"""

from collections.abc import Mapping
from datetime import date
from pathlib import Path

from modules.comptabilite.etats import echeances, rediger
from modules.comptabilite.livre import Comptes, Ligne
from modules.comptabilite.regles import lire_exact, lire_regles
from modules.comptabilite.tresorerie import prevoir, retards
from modules.reglement import Irregularite

EXEMPLES = Path(__file__).parent / "exemples"
GESTES = (
    "ouvrir", "reprendre", "voter", "modifier", "autoriser", "virer", "engager", "degager", "ordonner", "regler", "comptant",
    "ecrire", "contrepasser", "mettre_de_cote", "cloturer", "affecter",
)  # fmt: skip


def jouer(fiche: Mapping) -> Comptes:
    """Carry out the operations of a file, in order. `nom` gives an operation a name that later ones can use."""
    if manquants := {"institution", "regles", "operations"} - set(fiche):
        raise ValueError(f"missing {', '.join(sorted(manquants))}")
    comptes, noms = Comptes(lire_regles(fiche["regles"]), fiche["institution"]), {}
    for rang, operation in enumerate(fiche["operations"], 1):
        champs = dict(operation)
        geste, nom = champs.pop("geste", None), champs.pop("nom", None)
        if geste not in GESTES:
            raise ValueError(f"operation {rang}: unknown `geste` {geste!r}, choose among {', '.join(GESTES)}")
        for champ in ("numero", "engagement"):
            if champ in champs:
                champs[champ] = noms.get(champs[champ], champs[champ])
        if geste == "ecrire":
            champs["lignes"] = [Ligne(**x) for x in champs["lignes"]]
        try:
            resultat = getattr(comptes, geste)(**champs)
        except (Irregularite, TypeError, ValueError) as err:
            raise type(err)(f"Opération {rang}, {geste} : {err}") from err
        if nom:
            noms[nom] = resultat
    return comptes


def _tresorerie(comptes: Comptes) -> str:
    jour = date.fromisoformat(comptes.entrees[-1]["inscrit_le"])
    fin = max(x.fin for x in comptes.exercices.values())
    p, dit = prevoir(comptes, jour, fin), comptes.regles.ecrire_montant
    quand, bas = p.creux
    texte = [f"Trésorerie au {jour:%d/%m/%Y} : {dit(p.depart)}. Une fois réglées les factures en cours : {dit(p.fin)}."]
    texte += [f"Point le plus bas : {dit(bas)}, le {quand:%d/%m/%Y}."] if quand else []
    texte += [f"En retard : {f.numero}, {f.libelle}, {dit(f.reste)}." for f in retards(comptes, jour)]
    texte += [f"{x}." for x in echeances(comptes, jour)]
    return "\n".join(texte)


def lancer_comptes(options: list[str]) -> int:
    exemples = {p.stem: p for p in sorted(EXEMPLES.glob("*.toml"))}
    if not options:
        print(__doc__)
        for code, p in exemples.items():
            print(f"{code} : {lire_exact(p)['titre']}")
        return 0
    chemin = exemples.get(options[0], Path(options[0]))
    if len(options) > 2 or not chemin.is_file():
        print(__doc__)
        return 2
    fiche = lire_exact(chemin)
    try:
        comptes = jouer(fiche)
    except Irregularite as err:
        print(err)
        return 1
    print(f"{fiche.get('titre', chemin.stem)}\nRègles : {comptes.regles.nom}\n")
    for annee, x in comptes.exercices.items():
        if x.execute or x.vote:
            print(rediger(comptes, annee))
    print(_tresorerie(comptes))
    if len(options) == 2:
        comptes.ecrire_fichier(Path(options[1]))
        print(f"Registre écrit dans {options[1]}")
    return 0
