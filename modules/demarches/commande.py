"""`python lancer.py droit request.toml`: what a request entitles to, by the dated rules of its country.

python lancer.py droit                                              # the procedures it can calculate
python lancer.py droit tests/demarches/prime-parent-seul.toml
python lancer.py droit tests/demarches/prime-parent-seul.toml detail  # every step, down to the article

The request file:

demarche = "fr-prime-activite"    # a file of regles/demarches that has a `droit`, or a path relative to this one
jour = 2026-10-05                 # the day of the request

[reponses]                        # one line per field of the form
couple = false
"""

import tomllib
from datetime import date
from pathlib import Path

from modules.demarches.dossier import Demarche, Dossier, lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite

DEMARCHES = RACINE / "regles" / "demarches"


def lire_demande(chemin: Path) -> tuple[Demarche, date, dict]:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    if set(fiche) != {"demarche", "jour", "reponses"} or type(fiche["jour"]) is not date:
        raise ValueError(f"{chemin.name}: `demarche`, `jour` (a date) and `reponses` are needed, and nothing else")
    nom = fiche["demarche"]
    return (
        lire_demarche(chemin.parent / nom if nom.endswith(".toml") else DEMARCHES / f"{nom}.toml"),
        fiche["jour"],
        fiche["reponses"],
    )


def lancer_droit(options: list[str]) -> int:
    detail, options = "detail" in options, [o for o in options if o != "detail"]
    if len(options) != 1:
        print(__doc__)
        print("Démarches dont le droit se calcule :")
        for chemin in sorted(DEMARCHES.glob("*.toml")):
            if (d := lire_demarche(chemin)).droit:
                print(f"  {chemin.stem} : {d.nom}")
        return 0 if not options else 2
    demarche, jour, reponses = lire_demande(Path(options[0]))
    if demarche.droit is None:
        print(f"« {demarche.nom} » : aucun calcul de droit dans cette démarche")
        return 2
    dossier = Dossier(demarche, "essai", "essai")
    try:
        dossier.deposer(jour, reponses)
        examen = dossier.examiner()
    except Irregularite as e:
        print(f"{demarche.nom} : {e}")
        return 1
    print(f"{demarche.nom}\n\n{examen.resume()}")
    if detail:
        print("\nCalcul :\n" + "\n".join(f"  {ligne}" for ligne in examen.explication))
    print("\nOrdre de grandeur pour comprendre un droit, pas une décision")
    return 0
