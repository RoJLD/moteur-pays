"""`python lancer.py cas-types`: a country's own rules applied to typical households, before and after a change.

python lancer.py cas-types                                     # income, taxes and benefits of each household
python lancer.py cas-types reformes/regles/prime-doublee.toml  # who gains or loses, and what their employer pays
python lancer.py cas-types couple_un_smic                      # one household: every rule, down to the article
python lancer.py cas-types salaire parent_smic                 # what is left of 100 EUR more in wages, as the wage rises
python lancer.py cas-types sources                             # every figure, its article and where it was read
"""

import tomllib
from dataclasses import dataclass, replace
from datetime import date
from functools import cache
from itertools import pairwise
from pathlib import Path

from modules.regles.calcul import Calcul, Situation, comparer, lire_situation
from modules.regles.commande import expliquer, montant
from modules.regles.legislation import Legislation, lire_legislation

PACKS = Path(__file__).parents[2] / "packs"
FICHIERS = ("commun", "cotisations", "impot", "prestations")
JOUR = date(2026, 9, 1)  # after the last known change
FOYER = "foyer"
COLONNES = (
    ("revenus_nets", "Salaires et retraites nets", 1),
    ("impot_sur_le_revenu", "Impôt sur le revenu", -1 / 12),
    ("prestations", "Prestations", 1),
    ("revenu_disponible", "Disponible", 1),
)
PAS = 100.0


@dataclass(frozen=True)
class CasType:
    code: str
    nom: str
    adultes: tuple[dict, ...]
    enfants: tuple[int, ...] = ()
    foyer: tuple[tuple[str, bool], ...] = ()  # anything else true or false about the household


def pays_couverts() -> list[str]:
    return sorted(p.parents[1].name for p in PACKS.glob("*/regles/cas_types.toml"))


def fichiers(code: str) -> list[Path]:
    if code not in pays_couverts():
        raise ValueError(f"{code}: no rules written yet, only for {', '.join(pays_couverts())}")
    return [PACKS / code / "regles" / f"{f}.toml" for f in FICHIERS]


def loi_du_pays(code: str, *reformes: Path) -> Legislation:
    return lire_legislation(*fichiers(code), *reformes)


@cache
def lire_cas_types(code: str) -> dict[str, CasType]:
    fichiers(code)
    brut = tomllib.loads((PACKS / code / "regles" / "cas_types.toml").read_text(encoding="utf-8"))
    sortie = {}
    for cle, c in brut.items():
        autres = tuple((k, v) for k, v in c.items() if k not in ("nom", "adultes", "enfants"))
        sortie[cle] = CasType(cle, c["nom"], tuple(c["adultes"]), tuple(c.get("enfants", ())), autres)
    return sortie


def situer(loi: Legislation, cas: CasType, jour: date = JOUR) -> Situation:
    """A wage in Smic follows today's Smic, not the reform's: a higher Smic is a wage policy, not a rule about this person."""
    smic = loi.parametres["smic_horaire"].au(jour).contenu * 35 * 52 / 12
    individus = {}
    for i, a in enumerate(cas.adultes, 1):
        champs = {k: v for k, v in a.items() if k != "smic"}
        if "smic" in a:
            champs["salaire_brut"] = round(a["smic"] * smic, 2)
        individus[f"adulte {i}"] = champs
    individus |= {f"enfant {i}": {"enfant": True, "age": age} for i, age in enumerate(cas.enfants, 1)}
    foyer = {"membres": list(individus), "couple": len(cas.adultes) == 2} | dict(cas.foyer)
    return lire_situation(loi, {"individu": individus, "foyer": {FOYER: foyer}})


def calculer(loi: Legislation, cas: CasType, jour: date = JOUR, situation: Situation | None = None) -> Calcul:
    return Calcul(loi, situation or situer(loi, cas, jour), jour)


def cout_employeur(c: Calcul) -> float:
    return sum(c.valeur("cout_du_travail", q) for q, e in c.situation.entites.items() if e == "individu")


def ecarts(code: str, reformes: list[Path], jour: date = JOUR) -> list[tuple[CasType, float, float, list]]:
    """(household, disposable income gained, more paid by its employers, every rule that changes)."""
    avant, apres = loi_du_pays(code), loi_du_pays(code, *reformes)
    sortie = []
    for cas in lire_cas_types(code).values():
        situation = situer(avant, cas, jour)
        a, b = calculer(avant, cas, jour, situation), calculer(apres, cas, jour, situation)
        gain = b.valeur("revenu_disponible", FOYER) - a.valeur("revenu_disponible", FOYER)
        sortie.append((cas, gain, cout_employeur(b) - cout_employeur(a), comparer(a, b)))
    return sortie


def selon_le_salaire(
    loi: Legislation, cas: CasType, jusqua: float = 6000.0, jour: date = JOUR
) -> list[tuple[float, float, float]]:
    """(gross wage of the first adult, disposable income, share of the next 100 EUR paid by the employer that is kept)."""
    if any("pension" in a for a in cas.adultes):
        raise ValueError(f"{cas.code}: this household lives on a pension")
    points = []
    for i in range(int(jusqua / PAS) + 2):
        premier = {k: v for k, v in cas.adultes[0].items() if k != "smic"} | {"salaire_brut": i * PAS}
        c = calculer(loi, replace(cas, adultes=(premier, *cas.adultes[1:])), jour)
        points.append((i * PAS, c.valeur("revenu_disponible", FOYER), cout_employeur(c)))
    return [(s, r, (r2 - r) / (c2 - c)) for (s, r, c), (_, r2, c2) in pairwise(points)]


def afficher_tous(code: str) -> None:
    loi = loi_du_pays(code)
    print(f"Cas types au {JOUR:%d/%m/%Y}, euros par mois. Aide au logement non comptée\n")
    print(f"{'':46}" + "".join(f"{n:>{len(n) + 3}}" for _, n, _ in COLONNES))
    for cas in lire_cas_types(code).values():
        c = calculer(loi, cas)
        valeurs = [c.valeur(cle, FOYER) * echelle for cle, _, echelle in COLONNES]
        print(
            f"{cas.nom:46}"
            + "".join(f"{montant(round(v)):>{len(n) + 3}}" for v, (_, n, _) in zip(valeurs, COLONNES, strict=True))
        )


def afficher_reforme(code: str, reformes: list[Path]) -> None:
    print(f"{'Euros par mois':46}{'Revenu disponible':>19}{'Coût employeur':>17}")
    for cas, gain, cout, _ in ecarts(code, reformes):
        print(f"{cas.nom:46}{montant(round(gain)):>19}{montant(round(cout)):>17}")
    print("\nCe sont des exemples, pas une moyenne : ni le nombre de ménages concernés ni le coût total ne s'en déduisent")


def afficher_salaire(code: str, cas: CasType) -> None:
    print(f"{cas.nom} : quand le premier salaire augmente\n")
    print(f"{'Salaire brut':>14}{'Disponible':>13}{'Gardé sur 100 € de plus payés par l’employeur':>49}")
    for salaire, revenu, garde in selon_le_salaire(loi_du_pays(code), cas)[::5]:
        print(f"{montant(salaire):>14}{montant(round(revenu)):>13}{montant(round(100 * garde)):>49}")


def afficher_sources(code: str) -> None:
    loi = loi_du_pays(code)
    for genre in ("parametres", "baremes"):
        for code_, t in getattr(loi, genre).items():
            v = t.au(JOUR)
            valeur = montant(v.contenu) if genre == "parametres" and v.contenu >= 1 else v.contenu
            print(f"{t.nom} [{code_}] : {valeur}\n    {v.source} ; lu sur {v.lien}")


def lancer_cas_types(options: list[str]) -> int:
    code = next((o for o in options if o in pays_couverts()), "fr")
    options = [o for o in options if o != code]
    types = lire_cas_types(code)
    fichiers_ = [Path(o) for o in options if o.endswith(".toml")]
    choisis = [types[o] for o in options if o in types]
    if inconnus := [o for o in options if o not in types and o not in ("salaire", "sources") and not o.endswith(".toml")]:
        print(f"Inconnu : {', '.join(inconnus)}. Cas types : {', '.join(types)}")
        return 2
    if "sources" in options:
        afficher_sources(code)
    elif "salaire" in options:
        for cas in choisis or [types["seul_smic"]]:
            afficher_salaire(code, cas)
    elif fichiers_:
        afficher_reforme(code, fichiers_)
    elif choisis:
        for cas in choisis:
            print(f"{cas.nom}\n" + "\n".join(expliquer(calculer(loi_du_pays(code), cas), "revenu_disponible", FOYER)))
    else:
        afficher_tous(code)
    return 0
