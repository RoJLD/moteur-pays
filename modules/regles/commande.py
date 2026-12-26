"""`python lancer.py regles cas.toml`: apply dated rules to one case, and show where each figure comes from.

The case file names the rules it uses, paths being relative to it:

nom = "..."
jour = 2026-01-01
regles = ["pays.toml"]
reforme = ["reforme.toml"]        # optional: the same case before and after
resultats = ["impot"]             # optional: what to explain, every rule otherwise

[cas.personne.alice]              # cas.<entity>.<who>
salaire = 30000
"""

import tomllib
from datetime import date
from pathlib import Path

from modules.regles.calcul import Calcul, comparer, lire_situation
from modules.regles.legislation import Legislation, lire_legislation


def montant(x: float) -> str:
    if x is True or x is False:
        return "oui" if x else "non"
    return f"{x:,.2f}".replace(",", " ").replace(".", ",").removesuffix(",00").replace("-", "−")


def lire_cas(chemin: Path) -> dict:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if manquants := {"nom", "jour", "regles", "cas"} - set(fiche):
        raise ValueError(f"{chemin.name}: missing {', '.join(sorted(manquants))}")
    if inconnus := set(fiche) - {"nom", "jour", "regles", "cas", "reforme", "resultats"}:
        raise ValueError(f"{chemin.name}: unknown fields: {', '.join(sorted(inconnus))}")
    if type(fiche["jour"]) is not date:
        raise ValueError(f"{chemin.name}: `jour` must be a date")
    return fiche


def _nom(loi: Legislation, code: str) -> str:
    return next(getattr(loi, g)[code].nom for g in ("donnees", "regles", "parametres", "baremes") if code in getattr(loi, g))


def expliquer(calcul: Calcul, nom: str, qui: str, retrait: int = 0, vus: set | None = None) -> list[str]:
    """One result, then what it was made from, down to the data. A result already shown is not detailed again."""
    vus, loi = set() if vus is None else vus, calcul.loi
    calcul.valeur(nom, qui)
    e, marge = calcul.etapes[nom, qui], "  " * retrait
    lignes = [f"{marge}{_nom(loi, nom)}, {qui} : {montant(e.valeur)}"]
    if (nom, qui) in vus or nom in loi.donnees:
        return lignes
    vus.add((nom, qui))
    if e.version is None:
        return [f"{lignes[0]} (aucune règle en vigueur ce jour)"]
    lignes.append(f"{marge}  = {e.version.contenu.texte}   [{e.version.source or 'source à trouver'}]")
    for lu, porteur, v in e.lus:
        if porteur:
            lignes += expliquer(calcul, lu, porteur, retrait + 1, vus)
        else:
            t = loi.parametres.get(lu) or loi.baremes[lu]
            source = t.au(calcul.jour).source or "source à trouver"
            quoi = f"barème appliqué à {montant(v)}" if lu in loi.baremes else montant(v)
            lignes.append(f"{marge}  {t.nom} : {quoi}   [{source}]")
    return lignes


def lancer_regles(options: list[str]) -> int:
    if len(options) != 1:
        print(__doc__)
        return 2
    chemin = Path(options[0])
    fiche = lire_cas(chemin)
    fichiers = [chemin.parent / f for f in fiche["regles"]]
    loi = lire_legislation(*fichiers)
    calcul = Calcul(loi, lire_situation(loi, fiche["cas"]), fiche["jour"])
    print(f"{fiche['nom']}, au {fiche['jour']:%d/%m/%Y}\n")
    if inconnus := set(fiche.get("resultats", [])) - set(loi.regles):
        raise ValueError(f"{chemin.name}: unknown results: {', '.join(sorted(inconnus))}")
    for nom in fiche.get("resultats") or loi.regles:
        for qui, entite in calcul.situation.entites.items():
            if loi.regles[nom].entite == entite:
                print("\n".join(expliquer(calcul, nom, qui)) + "\n")
    if "reforme" in fiche:
        apres = lire_legislation(*fichiers, *(chemin.parent / f for f in fiche["reforme"]))
        ecarts = comparer(calcul, Calcul(apres, lire_situation(apres, fiche["cas"]), fiche["jour"]))
        print("Avec la réforme" + ("" if ecarts else " : rien ne change"))
        for nom, qui, a, b in ecarts:
            print(f"  {_nom(apres, nom)}, {qui} : {montant(a)} puis {montant(b)}, soit {'+' if b > a else ''}{montant(b - a)}")
    if manques := loi.lacunes():
        print(f"\n{len(manques)} version(s) sans source")
    return 0
