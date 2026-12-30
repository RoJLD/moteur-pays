"""Read the review of studies, the measures and the schools, and refuse any value that no source backs."""

import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

RACINE = Path(__file__).parents[2]
DOSSIER = RACINE / "hypotheses"


@dataclass(frozen=True)
class Profil:
    """What one point of GDP of improvement costs in GDP (%), by number of years since the measure."""

    etude: str
    annees: tuple[int, ...]
    valeurs: tuple[float, ...]

    def a(self, n: int) -> float:
        return interpoler(self.annees, self.valeurs, n)


@dataclass(frozen=True)
class Age:
    """One more year before retirement: GDP gained (%) and public balance gained (points of GDP)."""

    etude: str
    annees: tuple[int, ...]
    pib: tuple[float, ...]
    solde: tuple[float, ...]


@dataclass(frozen=True)
class Ecole:
    code: str
    nom: str
    idee: str
    limites: str
    ordre: int
    leviers: dict[str, Profil]
    age: Age
    emissions: Profil  # greenhouse gases avoided (%) by a carbon tax of 1 point of GDP, by number of years since
    reaction_taux: float  # hundredths of a point of rate per point of GDP of debt
    lecture_taux: str


def interpoler(annees: tuple[int, ...], valeurs: tuple[float, ...], n: int) -> float:
    """Straight line between two known years, flat outside them."""
    if n <= annees[0]:
        return valeurs[0]
    for (a, va), (b, vb) in zip(zip(annees, valeurs), zip(annees[1:], valeurs[1:])):
        if n <= b:
            return va + (vb - va) * (n - a) / (b - a)
    return valeurs[-1]


def _toml(chemin: Path) -> dict:
    return tomllib.loads(chemin.read_text(encoding="utf-8"))


@cache
def etudes() -> dict:
    return _toml(DOSSIER / "etudes.toml")


@cache
def leviers() -> dict:
    return _toml(DOSSIER / "leviers.toml")


@cache
def revue() -> dict:
    return _toml(DOSSIER / "revue.toml")


def deduire(etude: str) -> Profil:
    """What a study says of one kind of spending, once the others it mixed in are taken out."""
    e = etudes()[etude]
    m, annees = e["melange"], tuple(e["annees"])
    parts, cherche = m["parts"], m["deduit"]
    if set(parts) != {cherche, *m["avec"]} or abs(sum(parts.values()) - 1) > 1e-9:
        raise ValueError(f"{etude}: the mix must add up to 1 and name a study for each measure but « {cherche} »")
    autres = {k: profil(source, k) for k, source in m["avec"].items()}
    restes = [x - sum(parts[k] * p.a(n) for k, p in autres.items()) for n, x in zip(annees, m["effet"], strict=True)]
    return Profil(etude, annees, tuple(round(x / parts[cherche], 2) for x in restes))


def mesures_de(etude: str) -> set[str]:
    e = etudes()[etude]
    return set(e.get("effets", {})) | ({e["melange"]["deduit"]} if "melange" in e else set())


def profil(etude: str, levier: str) -> Profil:
    e = etudes()[etude]
    if levier not in e["effets"] and levier in mesures_de(etude):
        return deduire(etude)
    if levier not in e["effets"]:
        raise ValueError(f"{etude} says nothing about « {levier} »")
    valeurs = e["effets"][levier]
    if len(valeurs) != len(e["annees"]):
        raise ValueError(f"{etude}.{levier}: one value per year is needed")
    return Profil(etude, tuple(e["annees"]), tuple(valeurs))


def emissions_evitees(etude: str) -> Profil:
    """What a carbon tax of 1 point of GDP does to emissions, activity included."""
    e = etudes()[etude]
    if "emissions" not in e:
        raise ValueError(f"{etude} says nothing about emissions")
    return Profil(etude, tuple(e["annees"]), tuple(e["emissions"]["taxe_carbone"]))


def profils(levier: str) -> list[Profil]:
    """Every study that measures one lever."""
    return [profil(nom, levier) for nom in etudes() if levier in mesures_de(nom)]


def age(etude: str) -> Age:
    e = etudes()["age"][etude]
    return Age(etude, tuple(e["annees"]), tuple(e["pib"]), tuple(e["solde"]))


@cache
def ecoles() -> dict[str, Ecole]:
    attendus = set(leviers()) - {"age"}
    sortie = []
    for chemin in (DOSSIER / "ecoles").glob("*.toml"):
        f = _toml(chemin)
        if set(f["leviers"]) != attendus:
            raise ValueError(f"{chemin.name}: one study per measure is needed, {set(f['leviers']) ^ attendus} differ")
        lecture = f["reaction_taux"]
        sortie.append(
            Ecole(
                chemin.stem, f["nom"], f["idee"], f.get("limites", ""), f["ordre"],
                {k: profil(v, k) for k, v in f["leviers"].items()}, age(f["age"]),
                emissions_evitees(f["emissions"]),
                revue()["reaction_taux"]["valeurs"][lecture]["valeur"], lecture,
            )
        )  # fmt: skip
    return {e.code: e for e in sorted(sortie, key=lambda e: e.ordre)}
