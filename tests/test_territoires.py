from pathlib import Path

import pytest

from modules.equilibre.modele import Choc
from modules.etages.essai import membres
from modules.menages.effets import Part
from modules.territoires.collectivites import ETAGES, depuis_dotations, depuis_etage, depuis_reforme, lieux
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
    sens_de_l_activite,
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
    "options",
    [
        ["bidule=1"],
        ["rendu"],
        ["liste"],
        ["tva=x"],
        ["tva:aises=1"],
        ["controles", "tva=1"],
        ["reforme=x.toml"],
        ["emploi=-1", "etage=x"],
    ],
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
        ["emploi=-1"],
        ["etage=scenarios/etages/tva-moins-10.toml"],
        ["dotations=scenarios/dotations/fr-500-millions-vers-la-perequation.toml"],
        ["reforme=reformes/investir-par-l-impot-des-aises.toml"],
    ],
)
def test_every_view_prints(options, capsys, monkeypatch):
    monkeypatch.chdir(RACINE)
    assert lancer_territoires(options) == 0
    assert len(capsys.readouterr().out) > 60


def test_jobs_lost_by_the_country_are_all_lost_somewhere():
    for x in (-1.0, 0.5):
        e = effets([0.0] * 96, Choc(), x)
        assert sum(y.emplois for y in e) == pytest.approx(x / 100 * sum(y.emplois_depart for y in e))
        assert all(y.emplois * x > 0 for y in e)
    perte = par_nom(effets([0.0] * 96, Choc(), -1.0))
    assert perte["Vendée"].part_des_emplois < -1.2 < -0.9 < perte["Paris"].part_des_emplois  # factories against offices


def test_the_total_of_the_country_tells_where_jobs_went():
    recession, reprise, dernier = sens_de_l_activite()
    assert recession.correlation > 0.5 and reprise.correlation > 0.3 and dernier.correlation > 0.2


def test_every_local_authority_of_mainland_france_finds_its_department():
    metropole = {d.code for d in lire_departements()}
    for etage in ETAGES:
        perdus = [m.nom for m in membres(etage) if not lieux(etage, m)]
        outre_mer = {"Guadeloupe", "Reunion", "Mayotte"}
        assert all(n in outre_mer or n.split()[-1] in {"101", "102", "103", "104", "106"} for n in perdus), etage
        trouves = {c for m in membres(etage) for c in lieux(etage, m)}
        assert metropole - trouves <= {"2A", "2B", "75"}


def test_what_one_level_loses_is_what_its_departments_lose():
    perdu, _ = depuis_etage(RACINE / "scenarios/etages/departements-tva-moins-10.toml")
    avant = [m for m in membres("fr/etages/departements") if lieux("fr/etages/departements", m)]
    assert sum(perdu.values()) == pytest.approx(-0.1 * sum(m.recus["tva"] for m in avant) / 1e6)


def test_moving_grants_moves_little_money_in_all():
    soldes, _ = depuis_dotations(RACINE / "scenarios/dotations/fr-500-millions-vers-la-perequation.toml")
    assert abs(sum(soldes.values())) < 25  # what leaves for overseas
    assert max(soldes.values()) > 5 > -5 > min(soldes.values())


def test_a_reform_of_vat_reaches_local_budgets_and_one_without_it_barely():
    hausse, sans = (
        depuis_reforme(RACINE / f"reformes/{x}.toml") for x in ("cotisations-contre-tva", "investir-par-l-impot-des-aises")
    )
    assert sum(hausse.values()) > 4000
    assert abs(sum(sans.values())) < 500
