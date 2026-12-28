"""The State's monthly budget: each month expected from the pace of the year before, frozen, then compared.

The rule: a month's total since January is last year's, plus the lead or delay already seen this year. It knows nothing of the
budget that was voted, nor of a tax moved from one month to another; that is what the comparison brings out. All figures are
in bn EUR, added up since January.
"""

import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from modules.attentes.mesures import DOSSIER, ecrire_nouveau, marge, nombre, verdict
from packs.fr import budget_mensuel as source

SIGNES = dict(source.POSTES.values())
NOMS_MOIS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]
Serie = dict[str, float]


@dataclass(frozen=True)
class Attente:
    mois: str  # "2026-11"
    fige_le: date
    connu: str  # last month published when it was frozen
    solde: float
    marge: float
    postes: Serie


def chemin(mois: str) -> Path:
    return DOSSIER / f"budget-{mois}.toml"


def nom(mois: str) -> str:
    return f"{NOMS_MOIS[int(mois[5:]) - 1]} {mois[:4]}"


def suivant(mois: str) -> str:
    a, m = int(mois[:4]), int(mois[5:])
    return f"{a + m // 12}-{m % 12 + 1:02}"


def _an_avant(mois: str) -> str:
    return f"{int(mois[:4]) - 1}{mois[4:]}"


def attendre(serie: Serie, mois: str, connu: str) -> float:
    """The rule. The first months of a year start from last year's alone: nothing of the new one is known."""
    avance = serie[connu] - serie[_an_avant(connu)] if connu[:4] == mois[:4] else 0.0
    return serie[_an_avant(mois)] + avance


def marge_de(serie: Serie, mois: str, connu: str) -> float:
    """The error the same rule made on eight past years out of ten, for the same month foreseen from the same one."""
    ecarts = []
    for a in range(int(min(serie)[:4]) + 1, int(mois[:4])):
        recul = int(mois[:4]) - a
        m, c = f"{a}{mois[4:]}", f"{int(connu[:4]) - recul}{connu[4:]}"
        ecarts.append(serie[m] - attendre(serie, m, c))
    return marge(ecarts)


def texte(mois: str, jour: date) -> str:
    solde, postes = source.totaux()[source.SOLDE], source.postes()
    connu = max(solde)
    if mois <= connu:
        raise ValueError(f"{mois} is already published")
    if any(max(v) != connu for v in postes.values()):
        raise ValueError(f"the detail does not reach {connu} yet")
    lignes = [
        "# Frozen before the publication and never changed since: see modules/attentes/README.md.",
        "# bn EUR since January. The rule: last year's total, plus the lead or delay already seen this year.",
        "",
        f'mois = "{mois}"',
        f"fige_le = {jour.isoformat()}",
        f'connu = "{connu}"',
        f"solde = {attendre(solde, mois, connu):.1f}",
        f"marge = {marge_de(solde, mois, connu):.1f}  # what the rule did not exceed on eight past years out of ten",
        "",
        "[postes]  # spending counted as positive",
        *(f'"{k}" = {attendre(v, mois, connu):.2f}' for k, v in postes.items()),
    ]
    return "\n".join(lignes) + "\n"


def figer(mois: str) -> Path:
    ecrire_nouveau(chemin(mois), texte(mois, datetime.now(UTC).date()))
    return chemin(mois)


def figer_suivant() -> Path | None:
    """The month after the last one published, unless it is frozen already or the last detail is still to come."""
    connu = max(source.totaux()[source.SOLDE])
    mois = suivant(connu)
    if chemin(mois).exists() or any(max(v) < connu for v in source.postes().values()):
        return None
    return figer(mois)


def lire(fichier: Path) -> Attente:
    return Attente(**tomllib.loads(fichier.read_text(encoding="utf-8")))


def causes(x: Attente) -> Serie:
    """Each line's part in the gap on the balance: above zero when it improves it. Empty until the detail is out."""
    postes = source.postes()
    if any(x.mois not in postes.get(k, {}) for k in x.postes):
        return {}
    return {k: SIGNES[k] * (postes[k][x.mois] - v) for k, v in x.postes.items()}


def message(x: Attente) -> str:
    solde = source.totaux()[source.SOLDE]
    titre = f"## Budget de l'État à fin {nom(x.mois)} : attendu et publié\n\n"
    depuis = f"Attendu depuis le {x.fige_le:%d/%m/%Y}, d'après les chiffres à fin {nom(x.connu)}"
    if x.mois not in solde:
        return f"{titre}Pas encore publié. {depuis} : solde de {nombre(x.solde)} Md€ depuis janvier (marge {nombre(x.marge)}).\n"
    publie, avant = solde[x.mois], solde[_an_avant(x.mois)]
    ecart = publie - x.solde
    sens = "meilleur" if ecart > 0 else "moins bon"
    t = [
        f"Le solde depuis janvier est {verdict(ecart, x.marge)} : {nombre(publie)} Md€, {sens} que prévu de {nombre(abs(ecart))} Md€.",
        "",
        "| Solde depuis janvier, Md€ | |",
        "|---|---:|",
        f"| Attendu | {nombre(x.solde)} |",
        f"| Publié | {nombre(publie)} |",
        f"| Marge | {nombre(x.marge)} |",
        f"| Un an plus tôt | {nombre(avant)} |",
        "",
    ]
    if c := causes(x):
        grandes = sorted(c, key=lambda k: -abs(c[k]))[:4]
        t += ["**D'où vient l'écart**, en Md€ sur le solde (un signe − le creuse) :", ""]
        t += [f"- {k} : {nombre(c[k], signe=True)}" for k in grandes]
        t += [f"- Tout le reste : {nombre(ecart - sum(c[k] for k in grandes), signe=True)}", ""]
        dette = source.postes()["Charge de la dette"]
        t += [
            f"La charge de la dette atteint {nombre(dette[x.mois])} Md€, contre {nombre(dette[_an_avant(x.mois)])} un an plus tôt.",
            "",
        ]
    else:
        t += ["Le détail par poste n'est pas encore publié.", ""]
    fin = f"{x.mois[:4]}-12"
    if x.mois != fin:
        annee = attendre(solde, fin, x.mois)
        t += [
            f"**Si cet écart tient jusqu'à décembre**, l'année finirait à {nombre(annee)} Md€ au lieu de {nombre(annee - ecart)}.",
            "",
        ]
    t += [f"{depuis}. Ces comptes sont ceux de l'État seul : ils ne disent pas à eux seuls où va le déficit public."]
    return titre + "\n".join(t) + "\n"


def _figees() -> Iterator[Attente]:
    yield from map(lire, sorted(DOSSIER.glob("budget-*.toml")))


def messages() -> dict[str, str]:
    """The last month published among those expected, and the ones still to come."""
    solde, x = source.totaux()[source.SOLDE], list(_figees())
    publies = [a for a in x if a.mois in solde]
    return {f"budget-{a.mois}": message(a) for a in publies[-1:] + [a for a in x if a.mois not in solde]}
