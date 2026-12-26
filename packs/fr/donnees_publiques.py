"""Download from the State's open data sites that share one software: the ministry of finance, the public directory."""

import csv
import gzip
import io
import time
import urllib.parse
import urllib.request

SITE = "https://data.economie.gouv.fr"
LICENCE = "Licence Ouverte 2.0"


def telecharger(url: str) -> bytes:
    for essai in range(5):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                octets = r.read()
            break
        except OSError:
            if essai == 4:
                raise
            time.sleep(2 * (essai + 1))
    return gzip.decompress(octets) if octets[:2] == b"\x1f\x8b" else octets  # some answers come compressed, asked or not


def lire_csv(octets: bytes, encodage: str = "utf-8-sig") -> list[dict[str, str]]:
    csv.field_size_limit(10**8)  # the directory holds whole texts in one cell
    return list(csv.DictReader(io.StringIO(octets.decode(encodage), newline=""), delimiter=";"))


def exporter(jeu: str, site: str = SITE, **criteres: str) -> list[dict[str, str]]:
    """A dataset's rows, filtered and grouped by the site when `select`, `where` or `group_by` are given."""
    url = f"{site}/api/explore/v2.1/catalog/datasets/{jeu}/exports/csv?"
    return lire_csv(telecharger(url + urllib.parse.urlencode({"delimiter": ";", **criteres})))


def fiche(jeu: str, site: str = SITE) -> dict:
    return {"titre": jeu, "source": f"{site}/explore/dataset/{jeu}/", "licence": LICENCE}
