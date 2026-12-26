import tomllib

import pytest

from ecran.atlas import PAYS, construire, donnees
from packs.flux_publics import totaux_publies
from packs.format import ICI, pays


def test_the_atlas_page_is_complete():
    assert "/*DONNEES*/" not in construire().read_text(encoding="utf-8")


def test_the_atlas_holds_every_country_and_its_institutions():
    d = donnees()["pays"]
    assert set(PAYS) == set(pays()) == set(d)
    for code, x in d.items():
        decrit = "institutions" in tomllib.loads((ICI / code / "pack.toml").read_text(encoding="utf-8"))
        assert (x["institutions"] is not None) == decrit


def test_the_atlas_shows_the_published_spending_of_france():
    fr = donnees()["pays"]["fr"]
    dedans = set(fr["niveaux"]) | {"S13"}
    verse = sum(x[3] for x in fr["flux"][2024] if x[0] in dedans and x[1] not in dedans)
    assert verse == pytest.approx(totaux_publies("fr")[2024, "S13", "D"] / 1e3, abs=0.02)
