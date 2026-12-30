import json
import shutil
import subprocess
from dataclasses import asdict, replace

import pytest

from ecran.construire import ICI
from modules.dette_publique.dynamique import Reglages, projeter
from modules.dette_publique.scenarios import base
from modules.plans.branches import filieres, lire, poids_des_usages, prix_de_la_tonne
from modules.plans.hypotheses import ecoles, etudes, interpoler, leviers, mesures_de, profil, profils, revue
from modules.plans.lecture import comparer_aux_modeles, dette, poids
from modules.plans.plan import (
    CALME,
    SERIES,
    Mesure,
    Monde,
    Plan,
    assiettes,
    effets,
    lire_plan,
    mondes,
    plans,
    reglages,
    simuler,
    vieillissement,
)  # fmt: skip

DEPART, T = base("fr")
E = ecoles()
MESANGE = E["neo-keynesienne"]


def test_every_value_has_a_study_and_every_measure_several():
    for nom, e in etudes().items():
        if nom != "age":
            assert e["url"].startswith("https://") and e["titre"]
            assert all(profil(nom, levier) for levier in mesures_de(nom))
    assert all(len(profils(levier)) >= 3 for levier in leviers() if levier != "age")
    assert all(v["source"] for v in revue()["reaction_taux"]["valeurs"].values())


def test_the_two_schools_that_read_branches_and_carbon_say_what_they_leave_out():
    assert len(E) == 7
    assert "climat" in E["ecologique"].limites and "filière" in E["politique-industrielle"].limites
    assert not any("Incomplète" in e.limites for e in E.values())


def test_a_carbon_tax_cuts_emissions_as_the_study_of_each_school_says():
    p = Plan("taxe", "x", (Mesure("taxe_carbone", 1.0, 2028),))
    for e in E.values():
        lu = lire(p, e, T.annees)
        assert lu.emissions[T.annees.index(2027)] == 0
        assert lu.emissions[T.annees.index(2028)] == -e.emissions.valeurs[0]
        assert lu.emissions[T.annees.index(2032)] == -e.emissions.a(5)


def test_one_point_of_carbon_tax_costs_per_tonne_what_the_treasury_says():
    """62.5 EUR per tonne in its working paper 2026/1; here from the emissions and the accounts of the branches."""
    assert prix_de_la_tonne("fr") == pytest.approx(62.5, rel=0.05)


def test_the_uses_of_a_country_weigh_on_industry_and_emissions_as_a_whole():
    p = poids_des_usages("fr")
    assert p["fonctionnement"].emissions < p["investissement"].emissions < 1 < p["tva"].emissions
    assert p["aide_industrie"].industrie > 3 and p["age"].industrie == p["age"].emissions == 1


def test_helping_industry_works_late_or_not_at_all():
    p = Plan("aide", "x", (Mesure("aide_industrie", -0.5, 2027),))
    fins = {c: lire(p, e, T.annees).industrie for c, e in E.items()}
    assert fins["politique-industrielle"][T.annees.index(2030)] == 0 < fins["politique-industrielle"][-1]
    assert fins["orthodoxie"][-1] < 0


def test_branches_that_keep_little_income_at_home_are_told_apart():
    f = {x.code: x for x in filieres("fr")}
    assert len(f) == 13 and all(0 < x.reste_ici < 100 for x in f.values())
    assert min(f.values(), key=lambda x: x.reste_ici).code == "CD"  # refining sells imported crude


def test_interpolation_is_flat_outside_the_known_years():
    assert [interpoler((1, 3), (2.0, 4.0), n) for n in (0, 1, 2, 3, 9)] == [2, 2, 3, 4, 4]


def test_a_plan_without_measures_in_a_quiet_world_is_the_existing_baseline():
    calme = replace(MESANGE, reaction_taux=0.0)
    ici = simuler(Plan("rien", "x"), calme, age="aucun")
    assert [a.dette for a in ici] == pytest.approx([a.dette for a in projeter(DEPART, T)])


def test_a_measure_reaches_gdp_by_its_age():
    """One point at once in 2028: GDP loses what the study says one, two and five years later."""
    _, activite = effets(Plan("un", "x", (Mesure("fonctionnement", 1.0, 2028),)), MESANGE, DEPART, T.annees)
    assert activite[T.annees.index(2027)] == 0
    assert [100 * activite[T.annees.index(a)] for a in (2028, 2029, 2032)] == pytest.approx([-1.07, -1.15, -0.93])


@pytest.mark.parametrize("code", E)
def test_a_school_that_spends_like_its_study_finds_the_published_effect(code):
    e = E[code]
    m = etudes()[e.leviers["fonctionnement"].etude].get("melange")
    if m is None:
        return
    assert all(e.leviers[k].etude == etude for k, etude in m["avec"].items())
    trouve = [sum(part * e.leviers[k].a(n) for k, part in m["parts"].items()) for n in e.leviers["fonctionnement"].annees]
    assert trouve == pytest.approx(m["effet"], abs=0.005)


def test_public_services_act_more_at_first_than_the_mix_that_holds_benefits():
    for etude in ("mesange_2026", "threeme_2026"):
        assert profil(etude, "fonctionnement").valeurs[0] > etudes()[etude]["melange"]["effet"][0]


def test_a_temporary_measure_leaves_no_balance_behind():
    solde, _ = effets(Plan("t", "x", (Mesure("tva", 1.0, 2027, 2, 2030),)), MESANGE, DEPART, T.annees)
    assert [100 * s for s in solde[:6]] == pytest.approx([0, 0.5, 1, 1, 1, 0])


@pytest.mark.parametrize("code", E)
def test_a_later_retirement_gives_back_the_published_balance(code):
    solde, activite = effets(Plan("age", "x", (Mesure("age", 1.0, 2027),)), E[code], DEPART, T.annees)
    for n, publie in zip(E[code].age.annees, E[code].age.solde, strict=True):
        if 2026 + n <= T.annees[-1]:
            i = T.annees.index(2026 + n)
            assert 100 * (solde[i] + DEPART.recettes * activite[i]) == pytest.approx(publie)


def test_a_cut_larger_than_the_spending_is_refused():
    with pytest.raises(ValueError, match="points taken"):
        simuler(Plan("trop", "x", (Mesure("investissement", 3, 2027), Mesure("investissement", 3, 2028))), MESANGE)
    assert assiettes("fr")["pensions"] == pytest.approx(13.4, abs=0.1)


def test_rates_that_follow_the_debt_make_it_run_faster():
    ratios = [100 * projeter(DEPART, T, Reglages(reaction_taux=r))[-1].ratio for r in (0, 0.03, 0.06)]
    assert ratios[1] - ratios[0] > 0 and ratios[2] - ratios[1] > ratios[1] - ratios[0]


def test_one_point_of_inflation_costs_what_the_budget_says():
    """Fipeco: 3.1 bn EUR of indexation in 2027 for one more point of prices."""
    prix = (0.0, 0.01) + (0.0,) * (len(T.annees) - 2)
    x = Reglages(prix_an=prix, repercussion_prix=0.0)
    avec, sans = (projeter(DEPART, T, replace(x, part_indexee=p))[1].interets for p in (0.0907, 0.0))
    assert (avec - sans) / 1e3 == pytest.approx(3.1, abs=0.4)


def test_spending_cash_reserves_lowers_the_debt_once():
    x = Reglages(emprunts_an=(0.0, -0.01) + (0.0,) * (len(T.annees) - 2))
    ecart = [100 * (b.ratio - a.ratio) for a, b in zip(projeter(DEPART, T), projeter(DEPART, T, x), strict=True)]
    assert ecart[0] == 0 and ecart[1] == pytest.approx(-1, abs=0.05)


def test_ageing_follows_the_published_points_and_the_population():
    annees = (2025, 2030, 2045, 2050)
    publie = vieillissement("fr", "publie", annees)
    assert publie["retraites"] == [0, 0, pytest.approx(0.1), pytest.approx(0.1)]
    assert sum(v[3] for v in publie.values()) == pytest.approx(0.9)  # the source says about 1 point, pensions at +0.2
    seule = vieillissement("fr", "demographie", annees)
    assert seule["retraites"][1] == pytest.approx(1.3, abs=0.3) and seule["sante"] == publie["sante"]
    assert vieillissement("fr", "aucun", annees) == {}


def test_every_plan_and_world_runs_under_every_school():
    assert {"fil-de-leau", "effort-depense", "effort-recettes", "investissement-dabord"} <= set(plans())
    assert {"calme", "choc-de-taux", "recession", "crise-de-dette", "hyperinflation"} == set(mondes())
    for p in plans().values():
        for m in mondes().values():
            f = dette(p, monde=m)
            assert set(f.par_ecole) == set(E) and 0 < f.bas[1] <= f.haut[1] < 250


def test_the_same_effort_costs_the_same_before_any_effect_on_activity():
    totaux = {n: sum(m.montant for m in plans()[n].mesures) for n in ("effort-depense", "effort-recettes")}
    assert set(totaux.values()) == {3.0}


def test_schools_disagree_on_spending_and_on_taxes():
    depense, recettes = (dette(plans()[n]).par_ecole for n in ("effort-depense", "effort-recettes"))
    assert depense["orthodoxie"] < recettes["orthodoxie"]
    assert depense["post-keynesienne"] > recettes["post-keynesienne"]


def test_what_weighs_most_comes_first():
    p = poids(plans()["effort-depense"], MESANGE)
    ecarts = [haut - bas for _, bas, haut in p]
    assert ecarts == sorted(ecarts, reverse=True) and min(ecarts) > 0


def test_the_gap_with_official_models_is_known():
    """Not a tolerance: the gaps found on 2026-12-26. If they move, the model or the data moved."""
    ecarts = {(c.nom, c.etude.split("modèle ")[-1][:7]): round(c.ecart, 1) for c in comparer_aux_modeles()}
    assert [ecarts[("Dépense publique de toute nature", m)] for m in ("Mésange", "ThreeME")] == [0.1, 0.1]
    assert [ecarts[("Taxe carbone", m)] for m in ("Mésange", "ThreeME")] == [0.3, 0.3]
    assert ecarts[("TVA", "Mésange")] == 0.3 and ecarts[("TVA", "ThreeME")] == 0.1


def test_a_plan_file_must_be_complete(tmp_path):
    f = tmp_path / "p.toml"
    f.write_text('nom = "x"\necrite_le = 2026-12-26\n', encoding="utf-8")
    with pytest.raises(ValueError, match="hypothese"):
        lire_plan(f)
    with pytest.raises(ValueError, match="unknown measure"):
        Mesure("magie", 1.0, 2027)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
@pytest.mark.parametrize("monde", [CALME, mondes()["crise-de-dette"], mondes()["hyperinflation"]], ids=lambda m: m.code)
def test_the_browser_plans_match_python(monde):
    from ecran.construire import ecole_js, monde_js

    p = Plan("tout", "x", (Mesure("age", 2, 2028, 8), Mesure("tva", 1, 2027, 3, 2032), Mesure("investissement", -1, 2027, 2),
                             Mesure("taxe_carbone", 1, 2028, 5), Mesure("aide_industrie", -0.5, 2027, 3, 2033)))  # fmt: skip
    vieux = [sum(v) / 100 for v in zip(*vieillissement("fr", "publie", T.annees).values(), strict=True)]
    code = (ICI / "moteur.js").read_text(encoding="utf-8") + (ICI / "plans.js").read_text(encoding="utf-8")
    entree = [[asdict(m) for m in p.mesures], [ecole_js(e) for e in E.values()], monde_js(monde, T.annees), vieux]
    code += f"\nconst [m,E,w,v]={json.dumps(entree)},d={json.dumps(asdict(DEPART))},t={json.dumps(asdict(T))};"
    code += f"const P={json.dumps({k: asdict(x) for k, x in poids_des_usages('fr').items()})};"
    code += "\nconsole.log(JSON.stringify([E.map(e=>projeter(d,t,reglagesDuPlan(m,e,w,v,t.annees,d.recettes))),"
    code += "E.map(e=>empreinteDuPlan(m,e,P,t.annees))]))"
    js, empreintes = json.loads(subprocess.run(["node", "-"], input=code, capture_output=True, text=True, check=True).stdout)
    for e, x in zip(E.values(), empreintes, strict=True):
        assert [x["emissions"], x["industrie"]] == [pytest.approx(y) for y in asdict(lire(p, e, T.annees)).values()]
    for e, trajectoire in zip(E.values(), js, strict=True):
        for a, b in zip(simuler(p, e, monde), trajectoire, strict=True):
            assert [b["dette"], b["interets"], b["ratio"], b["deficit"], b["pib"]] == pytest.approx(
                [a.dette, a.interets, a.ratio, a.deficit, a.pib], rel=1e-12
            )
    assert set(monde_js(Monde(), T.annees)) >= set(SERIES) and reglages(p, MESANGE, DEPART, T.annees).solde_an
