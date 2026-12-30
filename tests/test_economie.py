from collections import defaultdict

import pytest

from packs.fr import economie
from packs.fr.economie import comptes, niveau_economie


@pytest.fixture(scope="module")
def niveau():
    return niveau_economie()


def test_each_sector_receives_what_it_pays_and_lends(niveau):
    """What a sector lends or borrows is published apart: the lines we chose must meet it, so none is missing or counted twice."""
    for annee, flux in niveau["flux"].items():
        solde = defaultdict(float)
        for de, vers, _, montant, *_ in flux:
            solde[vers] += montant
            solde[de] -= montant
        for s in economie._fiche()["secteurs"]:
            assert solde[s] == pytest.approx(0, abs=0.01), (annee, s)


def test_what_households_buy_adds_up_to_their_spending(niveau):
    for annee, flux in niveau["flux"].items():
        detail = sum(m if vers.startswith("s_conso_CP") else 0 for _, vers, _, m, *_ in flux)
        net = sum(m if de == "S14" else -m for de, vers, op, m, *_ in flux if op == "P3" and "S14" in (de, vers))
        assert net == pytest.approx(comptes()[annee, "S14", "D", "P3"], abs=0.01)
        assert detail > net * 0.9, "the purposes are published for every year"


def test_every_purpose_published_has_a_name_and_a_family(niveau):
    noeuds = {c: n for c, n in niveau["noeuds"].items() if c.startswith("s_conso_CP")}
    assert len(noeuds) > 40
    for code, n in noeuds.items():
        assert code not in n["nom"] and n["parent"] != "s_g_conso", code


def test_a_purpose_without_a_name_does_not_stop_the_map(monkeypatch):
    fiche = economie._fiche()
    sans = fiche | {"consommation": fiche["consommation"] | {"postes": {}, "familles": {}}}
    monkeypatch.setattr(economie, "_fiche", lambda: sans)
    assert niveau_economie()["noeuds"]["s_conso_CP011"]["nom"] == "Autres achats (CP011)"


def test_the_two_missing_sides_of_wages_are_the_state_and_abroad(niveau):
    """Households receive what private employers, government and foreign employers pay, less what goes to workers abroad."""
    v = comptes()
    verses = sum(v.get((2025, s, "D", "D1"), 0) for s in economie._fiche()["secteurs"])
    assert 0 < v[2025, "S14", "C", "D1"] - verses < 500
