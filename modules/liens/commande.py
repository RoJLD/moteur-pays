"""python lancer.py liens [family]: what is not linked yet, found in the code and the data (see modules/liens/README.md)"""

from modules.liens.releve import FAMILLES, fausses_preuves, lire_attendus, modules, non_decrits

NOTES = {1: "faible", 2: "moyen", 3: "fort"}


def _a_revoir() -> list[str]:
    attendus = lire_attendus()
    inconnus = [f"{m} : dossier disparu de modules/" for m in attendus.moteurs if m not in modules()]
    return fausses_preuves(attendus) + non_decrits(attendus) + inconnus


def _afficher(code: str, courts: bool) -> None:
    titre, chercher = FAMILLES[code]
    trouves = list(chercher())
    print(f"\n## {titre} ({len(trouves)})\n")
    for x in trouves[:8] if courts else trouves:
        notes = f" [effet {NOTES[x.poids]}, travail {NOTES[x.effort]}]" if x.poids else ""
        print(f"- {x.quoi}{notes}" + (f". {x.detail}" if x.detail and not courts else ""))
    if courts and len(trouves) > 8:
        print(f"- … et {len(trouves) - 8} autres : python lancer.py liens {code}")


def lancer_liens(options: list[str]) -> int:
    if len(options) > 1 or set(options) - {*FAMILLES, "tout"}:
        print(f"{__doc__}\nFamilles : {', '.join(FAMILLES)}, ou tout")
        return 2
    attendus = lire_attendus()
    faits = sum(li.preuve is not None for li in attendus.liens)
    print("# Ce qui n'est pas encore relié\n")
    print(f"Entre moteurs, {faits} liens existent dans le code et {len(attendus.liens) - faits} manquent.")
    print("Effet et travail sont des jugements, écrits dans modules/liens/attendus.toml. Le reste est compté.")
    for code in options if options and options != ["tout"] else FAMILLES:
        _afficher(code, courts=not options)
    if revoir := _a_revoir():
        print(f"\n## La liste elle-même est à revoir ({len(revoir)})\n")
        print("\n".join(f"- {x}" for x in revoir))
    return 0
