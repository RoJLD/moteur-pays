from pathlib import Path

import pytest

from modules.biens_communs.essai import DEFAUT, DOSSIER, lancer, lire_essai
from modules.biens_communs.reserve import Effort, cumul, epuisement, total, trajectoire
from modules.monde.commerce import RESTE
from packs.monde import donnees

ANNEES = (2000, 2001, 2002, 2003)


def lire(nom: str):
    return lancer(lire_essai(DOSSIER / f"{nom}.toml"))


def test_use_is_held_at_its_level_until_an_effort_cuts_it_every_year():
    assert trajectoire(100.0, ANNEES) == (100.0,) * 4
    assert trajectoire(100.0, ANNEES, Effort(2002, 0.1)) == pytest.approx((100.0, 100.0, 90.0, 81.0))


def test_a_reserve_runs_out_part_way_through_a_year_or_lasts():
    assert epuisement(250.0, ANNEES, (100.0,) * 4) == 2002.5
    assert epuisement(400.0, ANNEES, (100.0,) * 4) is None  # exactly used up is not crossed
    assert total({"a": (1.0, 2.0), "b": (3.0, 4.0)}) == (4.0, 6.0)
    assert cumul(ANNEES, (100.0,) * 4, 2002.5) == 250.0 and cumul(ANNEES, (100.0,) * 4, None) == 400.0


def test_the_layer_names_no_good_and_no_country():
    texte = (Path(__file__).parent.parent / "modules" / "biens_communs" / "reserve.py").read_text(encoding="utf-8").lower()
    assert not any(mot in texte for mot in ("co2", "climat", "carbon", "france", "pays", *donnees.biens_communs()))


def test_users_and_the_rest_of_the_world_add_up_to_the_world():
    x = lire("climat-six-pays")
    monde = donnees.usages("climat", [])[x.observee][donnees.MONDE]
    assert x.observee == 2025 and sum(x.niveaux.values()) == pytest.approx(monde)
    assert 0.8 < x.niveaux[RESTE] / monde < 0.85


def test_held_emissions_give_the_years_the_source_publishes():
    x = lire_essai(DEFAUT)
    dates = lancer(x).dates(lancer(x).sans)
    for seuil, fiche in donnees.biens_communs()["climat"]["seuils"].items():
        # The source says "roughly": the same figure once rounded, or the one just under.
        assert dates[seuil] - 2026 == pytest.approx(fiche["annees_publiees"], abs=0.75)


def test_france_alone_moves_the_two_degree_date_by_days():
    x = lire("climat-france-seule")
    gagne = x.dates(x.avec)["2 °C"] - x.dates(x.sans)["2 °C"]
    assert 0 < gagne < 1 / 12  # written before the run: under a month


def test_the_six_gain_two_years_on_two_degrees_and_days_on_one_and_a_half():
    x = lire("climat-six-pays")
    sans, avec = x.dates(x.sans), x.dates(x.avec)
    assert 1.5 < avec["2 °C"] - sans["2 °C"] < 3  # written before: under 3 years
    assert avec["1,5 °C"] - sans["1,5 °C"] < 2 / 12  # written before: under 2 months


def test_everyone_cutting_keeps_two_degrees_and_still_crosses_the_others():
    x = lire("climat-tous")
    avec = x.dates(x.avec)
    # Written before: not before 2100, between 2040 and 2046, before 2031.
    assert avec["2 °C"] is None and 2040 < avec["1,7 °C"] < 2046 and avec["1,5 °C"] < 2031
    assert set(lire_essai(DOSSIER / "climat-tous.toml").efforts) == set(x.niveaux)


def test_a_scenario_needs_its_hypothesis_a_known_good_and_users_of_its_own(tmp_path):
    texte = DEFAUT.read_text(encoding="utf-8")
    for avant, apres, message in (
        ('bien = "climat"', 'bien = "lune"', "biens_communs.toml"),
        ("[effort.fr]", "[effort.br]", "user of the scenario"),
        ("baisse_an = 5.0", "baisse_an = 100.0", "cannot cut"),
        ("horizon = 2100", "horizon = 2100\ncouleur = 1", "unknown settings"),
        ('hypothese = "Si', 'hypothese = ""  # "Si', "write the hypothesis"),
    ):
        faux = tmp_path / "faux.toml"
        faux.write_text(texte.replace(avant, apres, 1), encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            lire_essai(faux)
