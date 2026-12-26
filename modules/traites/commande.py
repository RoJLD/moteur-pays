"""`python lancer.py traites`: who promised what, and who keeps it.

python lancer.py traites                      # every promise, country by country
python lancer.py traites fr                   # one country in full
python lancer.py traites paris                # one text in full: who is bound since when, and each verdict
python lancer.py traites jour=2019-06-01      # with who was bound, and the years known, on that day
"""

from datetime import UTC, date, datetime

from modules.branches.nombres import nombre
from modules.traites.lecture import Engagement, Traite, mesures, traites
from modules.traites.verdict import NON_LIE, NON_TENU, PAS_PRIS, RETIRE, TENU, Verdict, concernes, juger
from packs.format import ICI as PACKS
from packs.format import lire_pack

ORDRE = ("fr", "de", "it", "us", "jp", "kr")
AVERTISSEMENT = "Un verdict compare un chiffre publié à la limite du texte. Ce n'est pas un jugement de droit."


def _nom(etat: str) -> str:
    return lire_pack(PACKS / etat).nom


def _mot(e: Engagement, v: Verdict) -> str:
    """An aim is reached or not; only an obligation is kept or not."""
    return {TENU: "atteint", NON_TENU: "pas atteint"}.get(v.etat, v.etat) if e.force == "objectif" else v.etat


def comparer(jour: date) -> None:
    print(f"Qui a promis quoi, et qui le tient, le {jour:%d/%m/%Y}\n")
    noms = {c: _nom(c) for c in ORDRE}
    print(f"{'':74}" + "".join(f"{n:>14}" for n in noms.values()))
    for t in traites().values():
        pris = [e for e in t.engagements if not e.pris_le or e.pris_le <= jour]
        if pris:
            print(t.nom + (", engagement politique" if t.statut != "traité" else ""))
        for e in pris:
            mots = [_mot(e, juger(t, e, c, jour)) if c in concernes(t, e) else "." for c in ORDRE]
            print(f"  {e.nom:72}" + "".join(f"{m:>14}" for m in mots))
    print("\n. : n'est pas concerné. Non lié : n'a pas ratifié, ou pas encore. Retiré : a quitté le texte")
    print("En avance, en retard : l'échéance est à venir ; place par rapport à une ligne droite entre le départ et la cible")
    print(AVERTISSEMENT)


def _chiffres(e: Engagement, v: Verdict) -> list[str]:
    if v.valeur is None:
        return []
    m = mesures()[e.mesure]
    d = m.decimales
    estime = " (estimation)" if m.estime_depuis and v.annee >= m.estime_depuis else ""
    quand = f"moyenne {e.moyenne[0]}-{e.moyenne[1]}" if e.moyenne else str(v.annee)
    borne = "limite" if e.sens == "au_plus" else "minimum"
    lignes = [f"{nombre(v.valeur, d)} {m.unite} en {quand}{estime}, {borne} {nombre(v.cible, d)}"]
    if e.moyenne:
        lignes[0] = lignes[0].replace(" en moyenne", ", moyenne")
    if v.annees:
        lignes.append(f"{sum(v.annees.values())} années sur {len(v.annees)}, de {min(v.annees)} à {max(v.annees)}")
    if v.attendu is not None:
        lignes.append(f"Ligne droite jusqu'en {e.echeance} : {nombre(v.attendu, d)} en {v.annee}")
    if v.rythme:
        recent, requis = (nombre(x, d if abs(x) >= 1 else d + 1) for x in v.rythme)
        lignes.append(f"Par an : {recent} ces cinq dernières années au plus, {requis} pour y arriver")
    return lignes


def _reserves(e: Engagement) -> None:
    if e.nuance:
        print(f"    À savoir : {e.nuance}")
    if e.mesure and mesures()[e.mesure].limite:
        print(f"    Mesure : {mesures()[e.mesure].limite}")


def _lien(t: Traite, etat: str) -> str:
    textes = []
    for p in t.liens(etat):
        if p.debut:
            textes.append(f"depuis le {p.debut:%d/%m/%Y}" if not p.fin else f"du {p.debut:%d/%m/%Y} au {p.fin:%d/%m/%Y}")
        else:
            textes.append(f"a signé le {p.signature:%d/%m/%Y}, sans ratifier" if p.signature else "n'a pas ratifié")
    return " ; ".join(textes)


def situer(etat: str, jour: date) -> None:
    print(f"{_nom(etat)} : ce qui a été promis, et ce qui est tenu, le {jour:%d/%m/%Y}")
    for t in traites().values():
        if not t.liens(etat):
            continue
        print(f"\n{t.nom} : {_lien(t, etat)}")
        for e in t.engagements:
            if etat not in concernes(t, e):
                continue
            v = juger(t, e, etat, jour)
            if v.etat == PAS_PRIS:
                continue
            print(f"  [{_mot(e, v)}] {e.nom}")
            for ligne in _chiffres(e, v):
                print(f"    {ligne}")
            if v.etat != NON_LIE:
                _reserves(e)
    print(f"\n{AVERTISSEMENT}")


def detailler(t: Traite, jour: date) -> None:
    print(f"{t.nom} ({t.statut})\n{t.source}")
    if t.note:
        print(t.note)
    print()
    for etat in dict.fromkeys(p.etat for p in t.parties):
        print(f"  {_nom(etat):14} {_lien(t, etat)}")
    for e in t.engagements:
        print(f"\n{e.nom} ({e.force})\n    {e.article}")
        _reserves(e)
        lus = {etat: juger(t, e, etat, jour) for etat in concernes(t, e)}
        if e.commun and len({v.etat for v in lus.values()}) == 1:
            lus = dict(list(lus.items())[:1])
        for etat, v in lus.items():
            print(
                f"  {'Ensemble' if e.commun and v.etat != RETIRE else _nom(etat):14} [{_mot(e, v)}] " + ". ".join(_chiffres(e, v))
            )
    print(f"\n{AVERTISSEMENT}")


def lancer_traites(options: list[str]) -> int:
    reglages = dict(o.split("=", 1) for o in options if "=" in o)
    mots = [o for o in options if "=" not in o]
    try:
        jour = date.fromisoformat(reglages.pop("jour", datetime.now(UTC).date().isoformat()))
    except ValueError:
        print("Écrire le jour ainsi : jour=2026-12-31")
        return 2
    if reglages or len(mots) > 1:
        print(__doc__)
        return 2
    if not mots:
        comparer(jour)
    elif mots[0] in ORDRE:
        situer(mots[0], jour)
    elif mots[0] in traites():
        detailler(traites()[mots[0]], jour)
    else:
        print(f"Inconnu : {mots[0]}. Textes : {', '.join(traites())}. Pays : {', '.join(ORDRE)}")
        return 2
    return 0
