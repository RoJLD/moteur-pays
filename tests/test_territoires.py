from pathlib import Path

import pytest

from modules.equilibre.modele import Choc
from modules.menages.effets import Part
from modules.territoires.commande import lancer_territoires
from modules.territoires.lecture import (
    argent,
    carbone,
    comptes_regionaux,
    depuis_fichier,
    effets,
    fossiles_paris,
    grouper,
    periodes,
    region,
)
from modules.territoires.modele import annees_emplois, emplois, lire_departements, masse, par_cinquiemes, partager
from packs.ocde_branches import MENAGES, annee_des_emissions, emissions

RACINE = Path(__file__).parents[1]


def par_nom(tous):
    return {e.nom: e for e in tous}


def test_the_departments_are_the_metropolitan_ones():
    d = lire_departements()
    assert len(d) == 96 and len({x.region for x in d}) == 13
    assert sum(x.personnes for x in d) == pytest.approx(64.4e6, rel=0.01)  # census 2022, people in ordinary households
    assert sum(x.tonnes for x in d) == pytest.approx(emissions("fr", annee_des_emissions("fr"))["GHG"][MENAGES])


def test_national_fifths_are_fifths():
    d = lire_departements()
    n = sum(x.personnes for x in d)
    for i in range(5):
        assert sum(x.personnes * x.cinquiemes[i] for x in d) / n == pytest.approx(0.2, abs=1e-6)
    assert all(sum(x.cinquiemes) == pytest.approx(1) and min(x.cinquiemes) > 0 for x in d)


def test_incomes_of_a_department_add_up_to_what_it_has_left():
    for d in lire_departements():
        p = d.postes
        assert sum(p.values()) - 2 * p["impots"] == pytest.approx(1, abs=0.005), d.nom


def test_every_euro_shared_out_is_a_euro_of_the_measure():
    parts = [Part("prestations", 0.5, "modestes"), Part("tva", -0.5)]
    assert sum(argent(parts)) == pytest.approx(0, abs=1e-3)
    seul = sum(argent(parts[:1]))
    assert seul == pytest.approx(sum(argent([Part("prestations", 0.5)])))
    assert sum(partager(12.0, masse("impots"))) == pytest.approx(12)


def test_the_same_for_everyone_is_the_same_everywhere():
    poids = par_cinquiemes([1.0] * 5)
    assert poids == pytest.approx([d.personnes for d in lire_departements()])


def test_a_cut_in_pensions_weighs_where_retired_people_live():
    e = par_nom(effets(argent([Part("prestations", -0.5, "retraites")]), Choc()))
    assert e["Creuse"].part_du_revenu < 1.5 * e["Yvelines"].part_du_revenu < 0


def test_help_to_the_poorest_goes_first_to_the_poorest_department():
    e = effets(argent([Part("prestations", 0.5, "modestes")]), Choc())
    assert max(e, key=lambda x: x.part_du_revenu).nom == "Seine-Saint-Denis"


def test_a_carbon_tax_given_back_helps_those_who_burn_less():
    paye, rendu = (carbone(100, x) for x in (False, True))
    assert all(x < 0 for x in paye)
    assert sum(rendu) == pytest.approx(0, abs=1e-6)
    e = par_nom(effets(rendu, Choc()))
    assert e["Paris"].argent > 0 > e["Meuse"].argent


def test_jobs_move_and_the_total_stays():
    e = effets([0.0] * 96, Choc(depense=-1))
    assert sum(x.emplois for x in e) == pytest.approx(0, abs=1e-3)
    assert par_nom(e)["Creuse"].emplois < 0 < par_nom(e)["Hauts-de-Seine"].emplois
    assert sum(abs(x.emplois) for x in e) > 1000


def test_grouping_loses_nothing():
    tous = effets(carbone(100, False), Choc())
    groupes = grouper(tous, region)
    assert len(groupes) == 13
    for champ in ("personnes", "argent", "revenu", "emplois_depart"):
        assert sum(getattr(x, champ) for x in groupes) == pytest.approx(sum(getattr(x, champ) for x in tous))


def test_the_regional_accounts_are_found_but_for_corsica():
    for r in comptes_regionaux():
        assert r.tenues >= 12
        assert {k for k, x in r.ecarts.items() if abs(x) > 10} <= {"Corse"}


def test_paris_burns_what_insee_publishes():
    publie, obtenu, _ = fossiles_paris()
    assert obtenu == pytest.approx(publie, abs=0.05)


def test_past_jobs_went_the_way_branches_announced_more_often_than_not():
    assert annees_emplois() == [2007, 2009, 2019, 2023]
    for p in periodes():
        assert p.bon_sens > 0.65 * p.departements
        assert 0.4 < p.correlation < 0.6


def test_a_year_without_jobs_is_refused():
    with pytest.raises(ValueError, match="2019"):
        emplois(2015)


def test_a_reform_is_read_with_its_measures():
    parts, choc, _ = depuis_fichier(RACINE / "reformes/tva-contre-prime.toml")
    assert {p.mesure for p in parts} == {"tva", "prestations"} and choc == Choc()


@pytest.mark.parametrize(
    "options", [["bidule=1"], ["rendu"], ["liste"], ["tva=x"], ["tva:aises=1"], ["controles", "tva=1"], ["reforme=x.toml"]]
)
def test_a_wrong_option_is_refused(options, capsys):
    assert lancer_territoires(options) == 2
    assert capsys.readouterr().out


@pytest.mark.parametrize(
    "options",
    [
        [],
        ["controles"],
        ["carbone=100"],
        ["carbone=100", "rendu", "liste"],
        ["fonctionnement=-1"],
        ["cotisations_employeurs=1"],
        ["reforme=reformes/investir-par-l-impot-des-aises.toml"],
    ],
)
def test_every_view_prints(options, capsys, monkeypatch):
    monkeypatch.chdir(RACINE)
    assert lancer_territoires(options) == 0
    assert len(capsys.readouterr().out) > 60
