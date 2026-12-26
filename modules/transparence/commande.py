"""`python lancer.py transparence`: interests, meetings and lobbying, read against the rules of a country or a body.

python lancer.py transparence                                 # the invented example, under the French rules
python lancer.py transparence registre=mon-registre.toml regles=regles/transparence/exemple-association.toml au=2031-06-30
python lancer.py transparence texte=eclairage                 # who was heard about one text, and who should ask to step aside
python lancer.py transparence publier                         # the declared interests, as anyone may read them

The format of a register is shown by `modules/transparence/exemple.toml`.
"""

from datetime import UTC, date, datetime
from itertools import groupby
from pathlib import Path

from modules.dette_publique.scenarios import RACINE
from modules.transparence.controles import Controle, empreinte, publier
from modules.transparence.registre import Registre, lire_registre
from modules.transparence.regles import lire_regles_transparence

EXEMPLE = Path(__file__).parent / "exemple.toml"
JOUR_EXEMPLE = date(2031, 6, 30)
REGLES = RACINE / "regles" / "transparence" / "fr-gouvernement.toml"


def _nom(r: Registre, code: str) -> str:
    return r.responsables[code].nom if code in r.responsables else r.organismes[code].nom


def afficher(c: Controle) -> None:
    lus = c.tout()
    print(
        f"{len(lus)} points à vérifier au {c.jour:%d/%m/%Y}. Aucun n'est une accusation : un oubli ou une exception suffit à l'expliquer\n"
    )
    for qui, points in groupby(sorted(lus, key=lambda s: _nom(c.r, s.qui)), key=lambda s: s.qui):
        fonction = f", {c.r.responsables[qui].fonction}" if qui in c.r.responsables else ""
        print(f"{_nom(c.r, qui)}{fonction}")
        for s in points:
            print(f"  {s.genre.capitalize()}, {s.jour:%d/%m/%Y} : {s.quoi}")
    paires, agenda, visiteurs = c.apparier()
    print(
        f"\nRencontres dites par les deux côtés : {len(paires)}. Par l'agenda seul : {len(agenda)}. Par le visiteur seul : {len(visiteurs)}"
    )


def afficher_texte(c: Controle, code: str) -> None:
    d, e = c.r.decisions[code], empreinte(c, code)
    print(f"{d.titre}, décidé le {d.jour:%d/%m/%Y}\n\nContacts connus avant la décision : {len(e.contacts)}")
    for organisme, n in e.par_organisme.most_common():
        print(f"  {_nom(c.r, organisme):40}{n:>4}")
    if e.caches:
        print(f"Dont jamais rendus publics, ni par l'un ni par l'autre : {e.caches}")
    if e.concernes_absents:
        print("Visés par le texte, sans aucun contact connu : " + ", ".join(_nom(c.r, o) for o in e.concernes_absents))
    print("\nDevraient demander s'ils doivent se retirer de la décision")
    for p in c.a_deporter(code):
        liens = ", ".join(f"{_nom(c.r, i.organisme)}, {lien}" for i, lien in c.interets_en_cause(d, p))
        print(f"  {_nom(c.r, p)} : {liens}")


def lancer_transparence(options: list[str]) -> int:
    reglages = dict(o.split("=", 1) for o in options if "=" in o)
    seuls = [o for o in options if "=" not in o]
    if set(reglages) - {"registre", "regles", "au", "texte"} or seuls not in ([], ["publier"]) or (seuls and "texte" in reglages):
        print(__doc__)
        return 2
    try:
        registre = lire_registre(Path(reglages.get("registre", EXEMPLE)))
        regles = lire_regles_transparence(Path(reglages.get("regles", REGLES)))
        defaut = datetime.now(UTC).date() if "registre" in reglages else JOUR_EXEMPLE
        jour = date.fromisoformat(reglages["au"]) if "au" in reglages else defaut
        c = Controle(registre, regles, jour)
        if (texte := reglages.get("texte")) and texte not in registre.decisions:
            raise ValueError(f"Texte inconnu : {texte}. Au choix : {', '.join(registre.decisions)}")
        print(f"{registre.nom}. {registre.source}\nRègles : {regles.nom}. {regles.source}\n")
        if texte:
            afficher_texte(c, texte)
        elif seuls:
            for ligne in publier(registre, regles, jour):
                print("  " + ", ".join(f"{k} : {v:%d/%m/%Y}" if isinstance(v, date) else f"{k} : {v}" for k, v in ligne.items()))
        else:
            afficher(c)
    except (ValueError, OSError) as e:
        print(e)
        return 2
    return 0
