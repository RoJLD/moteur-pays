"""What every country pack does the same way: freeze extracts, refuse altered ones, read its parameter files.

Drawn from the French pack when the second and third countries were added. Nothing here names a country or a source.
"""

import csv
import hashlib
import io
import json
import tomllib
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path


class Dossier:
    """One pack's folder: `extraits/` with its `manifeste.json`, and the TOML files beside it."""

    def __init__(self, racine: Path):
        self.racine = racine

    def manifeste(self) -> dict:
        return json.loads((self.racine / "extraits" / "manifeste.json").read_text(encoding="utf-8"))

    def toml(self, nom: str) -> dict:
        return tomllib.loads((self.racine / nom).read_text(encoding="utf-8"))

    def lire_table(self, nom: str) -> list[dict[str, str]]:
        """Read one extract as it is and refuse it if it no longer matches its digest."""
        octets = (self.racine / "extraits" / f"{nom}.csv").read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(octets).hexdigest() != self.manifeste()[nom]["sha256"]:
            raise ValueError(f"{nom}.csv does not match the digest in manifeste.json")
        return list(csv.DictReader(io.StringIO(octets.decode("utf-8"), newline="")))

    def lire(self, nom: str) -> list[dict]:
        """Read one extract of observations, with typed years and values."""
        return [
            {
                "cle": x["KEY"],
                "periode": x["TIME_PERIOD"],
                "annee": int(x["TIME_PERIOD"][:4]),
                "valeur": float(x["OBS_VALUE"]) if x["OBS_VALUE"] else None,
            }
            for x in self.lire_table(nom)
        ]

    def figer(self, nom: str, observations: Iterable[tuple[str, str, str]], fiche: dict) -> dict:
        """Write (key, period, value) rows as published, and return the extract's entry for the manifest."""
        return self.figer_table(nom, ("KEY", "TIME_PERIOD", "OBS_VALUE"), sorted(observations, key=lambda x: x[:2]), fiche)

    def figer_table(self, nom: str, champs: Iterable[str], lignes: list[tuple[str, ...]], fiche: dict) -> dict:
        """Write rows as published, in the given order, and return the extract's entry for the manifest."""
        if not lignes:
            raise RuntimeError(f"{nom}: the source returned no observation")
        tampon = io.StringIO()
        csv.writer(tampon, lineterminator="\n").writerows([tuple(champs), *lignes])
        texte = tampon.getvalue()
        (self.racine / "extraits").mkdir(exist_ok=True)
        (self.racine / "extraits" / f"{nom}.csv").write_text(texte, encoding="utf-8", newline="\n")
        return {
            **fiche,
            "extrait_le": datetime.now(UTC).date().isoformat(),
            "observations": len(lignes),
            "sha256": hashlib.sha256(texte.encode()).hexdigest(),
        }

    def ecrire_manifeste(self, fiches: dict) -> None:
        texte = json.dumps(fiches, ensure_ascii=False, indent=2) + "\n"
        (self.racine / "extraits" / "manifeste.json").write_text(texte, encoding="utf-8", newline="\n")
