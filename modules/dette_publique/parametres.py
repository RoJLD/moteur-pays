"""What a trial changes in the countries themselves: how debt is defined, and any assumption of their calibration.

A file in `parametres/` holds `nom`, `raison`, an optional `perimetre`, and sections that replace those of
`calibrage.toml`: `[tous.placements]` for every country, `[kr.placements]` for one. The country's own section wins.
"""

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

SECTIONS = {"deficit_vise", "croissance_nominale", "taux_long", "taux_court", "placements"}
PERIMETRES = {
    "maastricht": "dépôts, titres et crédits",
    "large": "tout ce que doivent les administrations, sauf leurs engagements de retraite",
}


@dataclass(frozen=True)
class Parametres:
    nom: str = "Réglages d'origine de chaque pays"
    raison: str = ""
    perimetre: str | None = None  # None keeps the definition each country uses
    sections: dict[str, dict[str, dict]] = field(default_factory=dict)

    def disponible(self, pack: ModuleType) -> bool:
        """Whether the country publishes its debt the way these settings count it."""
        return self.perimetre is None or self.perimetre in pack.PERIMETRES

    def perimetre_de(self, pack: ModuleType) -> str:
        choisi = self.perimetre or pack.PERIMETRES[0]
        if choisi not in pack.PERIMETRES:
            raise ValueError(f"{pack.NOM}: debt is not published as « {choisi} », only as {', '.join(pack.PERIMETRES)}")
        return choisi

    def calibrage(self, code: str, pack: ModuleType) -> dict:
        """The country's calibration with the replaced sections. A section is replaced whole, source included."""
        return pack.toml("calibrage.toml") | self.sections.get("tous", {}) | self.sections.get(code, {})


ORIGINE = Parametres()


def lire_parametres(chemin: Path, codes: list[str]) -> Parametres:
    fiche = tomllib.loads(chemin.read_text(encoding="utf-8"))
    nom, raison, perimetre = fiche.pop("nom", ""), fiche.pop("raison", ""), fiche.pop("perimetre", None)
    if not nom or not raison:
        raise ValueError(f"{chemin.name}: `nom` and `raison` are needed")
    if perimetre not in (None, *PERIMETRES):
        raise ValueError(f"{chemin.name}: unknown `perimetre`, choose among {', '.join(PERIMETRES)}")
    if inconnus := set(fiche) - {"tous", *codes}:
        raise ValueError(f"{chemin.name}: unknown settings or countries: {', '.join(sorted(inconnus))}")
    for code, sections in fiche.items():
        for section, valeurs in sections.items():
            if section not in SECTIONS:
                raise ValueError(f"{chemin.name}: unknown section {code}.{section}")
            if "source" not in valeurs or not any(a.isdigit() or a.endswith("_gardes") for a in valeurs):
                raise ValueError(f"{chemin.name}: {code}.{section} needs a `source` and at least one year")
    return Parametres(nom, raison, perimetre, fiche)
