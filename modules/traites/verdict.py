"""Is a promise kept? The verdict compares a published series with the limit in the text, and says nothing more.

It is not a legal finding: only the body the treaty names can say that a State broke it.
"""

from dataclasses import dataclass, replace
from datetime import date

from modules.traites.lecture import Engagement, Traite, mesures, serie

TENU, NON_TENU = "tenu", "non tenu"
EN_AVANCE, EN_RETARD = "en avance", "en retard"  # due later: on which side of a straight line to the target
RECUL = 5  # years over which the recent pace is measured, fewer when some are missing
NON_MESURE, SANS_DONNEE, NON_LIE, RETIRE, PAS_PRIS = "non mesuré", "sans donnée", "non lié", "retiré", "pas encore pris"


@dataclass(frozen=True)
class Verdict:
    etat: str
    cible: float | None = None
    valeur: float | None = None
    annee: int | None = None  # year of the value
    attendu: float | None = None  # where the straight line stands that year
    annees: dict[int, bool] | None = None  # for a promise that holds every year: kept or not, year by year
    rythme: tuple[float, float] | None = None  # change a year: lately, then needed from now on to reach the target


def concernes(t: Traite, e: Engagement) -> tuple[str, ...]:
    return e.parties or tuple(dict.fromkeys(p.etat for p in t.parties))


def cible(e: Engagement, etat: str) -> float | None:
    """The limit in the measure's unit; None when the base year is not published."""
    x = e.seuil if e.seuil is not None else e.reduction
    x = x[etat] if isinstance(x, dict) else x
    if e.seuil is not None:
        return x
    base = serie(e.base_mesure or e.mesure, e.commun or etat).get(e.base_annee)
    return None if base is None else base * (1 - x / 100)


def _respecte(e: Engagement, valeur: float, limite: float) -> bool:
    d = mesures()[e.mesure].decimales
    v, x = round(valeur, d), round(limite, d)
    return v <= x if e.sens == "au_plus" else v >= x


def juger(t: Traite, e: Engagement, etat: str, jour: date) -> Verdict:
    """The verdict on figures published for the years before `jour`, or for its own year when an estimate exists."""
    if e.pris_le and jour < e.pris_le:
        return Verdict(PAS_PRIS)
    if not any(p.debut and p.debut <= jour for p in t.liens(etat)):
        return Verdict(NON_LIE)
    parti = not t.lie(etat, jour)
    if e.mesure is None:
        return Verdict(RETIRE if parti else NON_MESURE)
    connues = {a: v for a, v in serie(e.mesure, e.commun or etat).items() if a <= jour.year}
    limite = cible(e, etat)
    if limite is None or not connues:
        return Verdict(RETIRE if parti else SANS_DONNEE, limite)
    v = _mesurer(e, etat, connues, limite)
    return replace(v, etat=RETIRE) if parti else v


def _mesurer(e: Engagement, etat: str, connues: dict[int, float], limite: float) -> Verdict:
    if e.moyenne:
        annees = range(e.moyenne[0], e.moyenne[1] + 1)
        if not set(annees) <= set(connues):
            return Verdict(SANS_DONNEE, limite)
        valeur = sum(connues[a] for a in annees) / len(annees)
        return Verdict(TENU if _respecte(e, valeur, limite) else NON_TENU, limite, valeur, e.moyenne[1])
    if e.debut:
        annees = {a: _respecte(e, v, limite) for a, v in connues.items() if a >= e.debut}
        if not annees:
            return Verdict(SANS_DONNEE, limite)
        derniere = max(annees)
        return Verdict(TENU if annees[derniere] else NON_TENU, limite, connues[derniere], derniere, annees=annees)
    if e.echeance in connues:
        valeur = connues[e.echeance]
        return Verdict(TENU if _respecte(e, valeur, limite) else NON_TENU, limite, valeur, e.echeance)
    depart, derniere = e.depart or e.base_annee, max(connues)
    initiale = serie(e.base_mesure if e.base_mesure and not e.depart else e.mesure, e.commun or etat).get(depart)
    if initiale is None or not depart < derniere < e.echeance:
        return Verdict(SANS_DONNEE, limite)
    attendu = initiale + (limite - initiale) * (derniere - depart) / (e.echeance - depart)
    recent = min((a for a in connues if derniere - RECUL <= a < derniere), default=None)
    rythme = recent and (
        (connues[derniere] - connues[recent]) / (derniere - recent),
        (limite - connues[derniere]) / (e.echeance - derniere),
    )
    etat_ = EN_AVANCE if _respecte(e, connues[derniere], attendu) else EN_RETARD
    return Verdict(etat_, limite, connues[derniere], derniere, attendu, rythme=rythme)
