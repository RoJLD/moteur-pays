import pytest

from modules.dette_publique.scenarios import charger_pack
from packs.structure import FONCTIONS, IMPOTS, INDICATEURS, PAYS, structure

CODES = sorted(PAYS)


@pytest.mark.parametrize("code", CODES)
def test_functions_add_up_to_public_spending(code):
    apu = charger_pack(code).charger().apu
    # Japan's two OECD tables disagree, by 2.6 % in 2020 and under 1 % in other years. Not explained.
    tolerance = 0.026 if code == "jp" else 0.003
    for annee, d in structure(code).depenses().items():
        assert sum(d.get(f, 0.0) for f in FONCTIONS) == pytest.approx(d["_T"], rel=1e-5)
        if annee in apu:
            assert d["_T"] == pytest.approx(apu[annee].depenses, rel=tolerance), annee


@pytest.mark.parametrize("code", CODES)
def test_taxes_add_up_and_stay_below_public_revenue(code):
    apu = charger_pack(code).charger().apu
    for annee, x in structure(code).impots().items():
        assert sum(x.get(i, 0.0) for i in IMPOTS) == pytest.approx(x["_T"], rel=1e-5)
        if annee in apu:
            assert 0.5 < x["_T"] / apu[annee].recettes < 1


@pytest.mark.parametrize("code", CODES)
def test_age_groups_cover_everyone_until_2040(code):
    population = structure(code).population()
    assert set(range(2010, 2041)) <= set(population)
    for p in population.values():
        assert p["Y_LT20"] + p["Y20T64"] + p["Y_GE65"] == pytest.approx(p["_T"], rel=1e-4)


@pytest.mark.parametrize("code", CODES)
def test_every_indicator_has_a_recent_value(code):
    tableau = structure(code).tableau_de_bord()
    assert set(tableau) == set(INDICATEURS)
    assert all(max(serie) >= 2021 for serie in tableau.values())


def test_france_in_known_orders_of_magnitude():
    fr = structure("fr")
    pib = charger_pack("fr").charger().apu[2024].pib
    assert fr.depenses()[2024]["GF10"] / pib == pytest.approx(0.236, abs=0.005)
    assert fr.impots()[2024]["_T"] / pib == pytest.approx(0.435, abs=0.01)
    assert fr.tableau_de_bord()["chomage"][2025] == pytest.approx(7.7, abs=0.1)
