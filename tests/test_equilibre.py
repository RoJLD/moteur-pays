from dataclasses import replace
from pathlib import Path

import pytest

from modules.branches.modele import Modele
from modules.branches.prix import repercuter
from modules.equilibre.commande import lancer_equilibre, lire_options
from modules.equilibre.lecture import comparaisons, deplaces, depuis_reforme, depuis_scenario, essayer
from modules.equilibre.modele import Choc, _Etat, _Marches, lire_choix, lire_economie, lire_reactions, resoudre
from packs.ocde_branches import MENAGES, charger, emissions

RACINE = Path(__file__).parents[1]
CHOIX = lire_choix()


def branche(q, champ, code):
    return getattr(q, champ)[q.economie.branches.index(code)]


@pytest.mark.parametrize("pays", ["fr", "us", "de", "it"])
def test_without_a_shock_nothing_moves(pays):
    q = essayer(pays, CHOIX, Choc())
    assert q.essais == 1
    assert all(x == pytest.approx(1, abs=1e-7) for x in (*q.production, *q.emplois, *q.prix, q.pib, q.consommation))
    assert q.recettes == 0


@pytest.mark.parametrize("pays", ["fr", "us", "de", "it"])
def test_the_starting_year_is_the_table(pays):
    e = lire_economie(pays, CHOIX.combustion)
    t, tonnes = charger(pays, e.annee), emissions(pays, e.annee)
    for b, x, n, k in zip(e.branches, e.production, e.travail, e.capital, strict=True):
        assert x == pytest.approx(t.comptes[b].production, rel=0.02), b
        assert n + k == pytest.approx(t.comptes[b].valeur_ajoutee, rel=0.02, abs=5), b
    q = resoudre(e, CHOIX)
    gaz = tonnes.get("GHG", tonnes["CO2"])
    assert q.emissions_depart == pytest.approx(sum(gaz.get(b, 0) for b in e.branches) + gaz[MENAGES], rel=0.005)


@pytest.mark.parametrize(
    "choc",
    [
        Choc(carbone=100),
        Choc(carbone=100, recettes="travail"),
        Choc(droits={"CL": 0.5}, prix_mondiaux={"BZ": 1.0}),
        Choc(productivite={"HZ": 0.1}, depense=2, investissement=-1),
        Choc(consommation={"CD": 0.4}, production={"AZ": 0.1}, demande_mondiale={"CL": -0.5}),
    ],
)
def test_the_market_left_out_clears_too(choc):
    # Trade is never asked to balance: it does only if every sale is someone's purchase and every euro is spent once.
    for tout_de_suite in (True, False):
        q = essayer("fr", lire_choix(tout_de_suite=tout_de_suite), choc)
        assert abs(q.solde) < 1e-7
        assert sum(n * x for n, x in zip(q.economie.travail, q.emplois, strict=True)) == pytest.approx(sum(q.economie.travail))


def test_when_nobody_reacts_prices_are_those_of_the_fixed_recipes():
    reactions = ("energies", "achats", "fabrication", "machines", "consommation", "importations")
    e, prix = lire_economie("fr", CHOIX.combustion), {"CE": 0.1, "BZ": 0.2}
    # `branches` leaves taxes on products as amounts. Here they are rates, so they are counted as a fixed cost for this test.
    taxes = [sum(a.total) * a.taxe for a in e.entreprises]
    e = replace(
        e,
        entreprises=[replace(a, taxe=0.0) for a in e.entreprises],
        capital=[k + t for k, t in zip(e.capital, taxes, strict=True)],
    )
    m = _Marches(e, lire_choix(dict.fromkeys(reactions, 0.0)), Choc(prix_mondiaux=prix))
    un = [1.0] * len(e.branches)
    x = _Etat(un, e.production, un, un)
    for _ in range(200):  # pay and output are held
        x.prix = m.tour(x)[0].prix
    attendu = repercuter(Modele(charger("fr", e.annee)), prix).prix
    for b, p in zip(e.branches, x.prix, strict=True):
        assert p - 1 == pytest.approx(attendu[b], rel=0.001, abs=1e-5), b


def test_a_carbon_tax_hits_branches_that_emit_and_cuts_emissions():
    q = essayer("fr", CHOIX, Choc(carbone=100))
    assert q.emissions < 0.95 * q.emissions_depart
    assert q.recettes == pytest.approx(100 * q.emissions / 1e6, rel=1e-6)
    assert max(branche(q, "production", b) for b in ("CD", "AZ", "CG")) < min(
        branche(q, "production", b) for b in ("JC", "QA", "MA")
    )
    tot = essayer("fr", lire_choix(tout_de_suite=True), Choc(carbone=100))
    assert tot.emissions > q.emissions


def test_an_exempt_branch_loses_less():
    plein, exempt = (essayer("fr", CHOIX, Choc(carbone=100, exonerees=x)) for x in ((), ("AZ",)))
    assert branche(exempt, "production", "AZ") > branche(plein, "production", "AZ") + 0.05
    assert exempt.recettes < plein.recettes


def test_public_purchases_take_workers_from_other_branches():
    q = essayer("fr", CHOIX, Choc(depense=1))
    assert branche(q, "emplois", "OZ") > 1.01
    assert branche(q, "emplois", "IZ") < 1
    assert q.consommation < 1
    assert deplaces(q) > 0.3


def test_who_gets_the_revenue_changes_pay_and_nothing_else_when_work_is_given():
    foyers, travail = (essayer("fr", CHOIX, Choc(carbone=100, recettes=r)) for r in ("menages", "travail"))
    assert travail.salaire_moyen > foyers.salaire_moyen + 0.01
    assert travail.production == pytest.approx(foyers.production, abs=1e-6)
    offre = lire_choix({"offre": 0.3})
    foyers, travail = (essayer("fr", offre, Choc(carbone=100, recettes=r)) for r in ("menages", "travail"))
    assert travail.pib > foyers.pib


def test_what_moves_more_easily_moves_more():
    lent, vif = (deplaces(essayer("fr", lire_choix({"travail": x}), Choc(carbone=100))) for x in (0.5, 10))
    assert vif > lent


def test_published_results_are_found_or_shown_as_missed():
    tous = comparaisons()
    assert len(tous) == 12
    assert all(x.obtenu * x.publie > 0 for x in tous)
    # The misses told in the module's README: if one is found some day, the README has to change.
    assert [(x.source[:3], x.nom) for x in tous if not x.tenu] == [
        ("Ban", "Revenus du travail et des machines"),
        ("Ban", "Revenus du travail et des machines"),
        ("Ban", "Consommation des ménages"),
        ("Ban", "Importations"),
        ("CAE", "Production du raffinage"),
        ("CAE", "Émissions"),
    ]


def test_a_branch_scenario_is_read_with_its_tax():
    choc, _, annee = depuis_scenario(RACINE / "scenarios/branches/taxe-carbone-100-euros.toml", "fr")
    assert choc == Choc(carbone=100) and annee is None
    choc, _, annee = depuis_scenario(RACINE / "scenarios/branches/petrole-plus-10-euros.toml", "fr")
    assert set(choc.prix_mondiaux) == {"BZ", "CD"} and annee == 2021
    with pytest.raises(ValueError, match="demand"):
        depuis_scenario(RACINE / "scenarios/branches/plan-construction.toml", "fr")


def test_a_reform_is_read_through_what_the_state_buys():
    choc, _, autres = depuis_reforme(RACINE / "reformes/investir-par-l-impot-des-aises.toml")
    assert choc.investissement > 0 and choc.depense == 0 and autres
    choc, _, autres = depuis_reforme(RACINE / "reformes/tva-contre-prime.toml")
    assert choc == Choc() and autres


def test_every_choice_has_a_source_and_sits_in_its_range():
    for r in lire_reactions().values():
        assert r.source and r.plage[0] <= r.valeur <= r.plage[1]


@pytest.mark.parametrize(
    "options", [["prix:ZZ=3"], ["carbone=x"], ["bidule=3"], ["recettes=dette"], ["taxe:AZ=100"], ["choix", "carbone=1"]]
)
def test_a_wrong_option_is_refused(options, capsys):
    assert lancer_equilibre(options) == 2
    assert capsys.readouterr().out


def test_an_impossible_shock_says_so_instead_of_giving_a_figure(capsys):
    assert lancer_equilibre(["productivite:DZ=-99"]) in (0, 2)
    assert "Traceback" not in capsys.readouterr().out


def test_options_are_read_in_percent():
    _, choc, changes, _, annee = lire_options(
        "fr", ["droits:CL=10", "carbone=50", "exoneration:AZ", "energies=1.2", "annee=2022"]
    )
    assert choc == Choc(droits={"CL": 0.1}, carbone=50, exonerees=("AZ",))
    assert changes == {"energies": 1.2} and annee == 2022


@pytest.mark.parametrize(
    "options", [[], ["carbone=100"], ["choix"], ["controles"], ["sensibilites"], ["reforme=reformes/tva-contre-prime.toml"]]
)
def test_every_view_prints(options, capsys, monkeypatch):
    monkeypatch.chdir(RACINE)
    assert lancer_equilibre(options) == 0
    assert len(capsys.readouterr().out) > 100
