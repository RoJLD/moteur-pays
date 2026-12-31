from dataclasses import replace
from itertools import pairwise

import pytest

from modules.dette_publique.controles import bilan, controler, mention, sur_perimetre
from modules.dette_publique.dynamique import Reglages, projeter, ratio_suivant
from modules.dette_publique.parametres import Parametres
from modules.dette_publique.rejeu import rejouer
from modules.dette_publique.scenarios import (
    RACINE,
    au_taux_du_marche,
    avoirs,
    base,
    charger_pack,
    emprunts_du_plan,
    lancer,
    lire_reglages,
)
from packs.fr import pack

PAYS = ("fr", "de", "it", "us", "jp", "kr", "br")
DEPART, TRAJECTOIRE = base("fr")
REFERENCE = projeter(DEPART, TRAJECTOIRE)


def test_checks_never_fail():
    etats = {c.nom: c.etat for c in controler()}
    assert "echec" not in etats.values(), etats


@pytest.mark.parametrize("pays", PAYS)
@pytest.mark.parametrize(
    "x", [Reglages(), Reglages(2027, 0.01, -0.005, 2028, 0.005, 6, 1.7)], ids=["baseline", "everything at once"]
)
def test_every_year_follows_the_debt_identity(pays, x):
    depart, t = base(pays)
    d, dette = depart.dette / depart.pib, depart.dette
    pib_reference = depart.pib
    for i, a in enumerate(projeter(depart, t, x)):
        pib_reference *= 1 + t.croissance[i] + (x.croissance if a.annee >= x.debut else 0)
        place = (t.placements[i] if t.placements else 0) * pib_reference
        assert a.dette == pytest.approx(dette + a.interets - a.solde_primaire + place)
        assert a.ratio == pytest.approx(ratio_suivant(d, a.taux_moyen, a.croissance, a.solde_primaire / a.pib, place / a.pib))
        d, dette = a.ratio, a.dette


@pytest.mark.parametrize("pays", PAYS)
def test_the_baseline_hits_every_targeted_deficit(pays):
    depart, t = base(pays)
    vises = [(a.deficit, v) for a, v in zip(projeter(depart, t), t.deficit_vise, strict=True) if v is not None]
    assert [d for d, _ in vises] == pytest.approx([v for _, v in vises])


def test_a_surplus_put_aside_repays_no_debt():
    n = len(TRAJECTOIRE.annees)
    avec = projeter(DEPART, replace(TRAJECTOIRE, placements=(0.01,) * n))
    assert avec[0].dette - REFERENCE[0].dette == pytest.approx(0.01 * REFERENCE[0].pib)
    assert avec[0].deficit == pytest.approx(REFERENCE[0].deficit)


@pytest.mark.parametrize(
    ("pays", "echecs"),
    [
        # What is known not to match. A change here means that the data or the model moved: explain it, then update.
        # Out of the list since the first version: the American rate rise, now measured on the debt the CBO counts, and the
        # Korean ratio of 2025, now that the government's other claims are added to the pension surplus.
        ("us", {"Somme des soldes des cinq secteurs", "Somme des soldes financiers", "Total possédé et total dû, par instrument",
                "Dette publique brute 2025", "Déficit public 2025",
                "Dette 2031 au fil de l'eau"}),
        ("jp", {"Somme des soldes des cinq secteurs", "Dette publique brute 2024", "Écart maximal au ratio publié, une année quelconque",
                "Effet de 1,0 point de taux dès 2027, en 2029", "Dette 2031 au fil de l'eau"}),
        ("de", {"Somme des soldes financiers"}),
        ("it", set()),
        ("kr", {"Écart maximal au ratio publié, une année quelconque", "Dette 2031 au fil de l'eau"}),
        ("br", {"Dette publique par détenteur", "Écart maximal au ratio publié, une année quelconque", "Ratio de 2023",
                "Dette 2031 au fil de l'eau"}),
    ],
)  # fmt: skip
def test_known_mismatches_are_the_only_ones(pays, echecs):
    controles = controler(pays)
    assert {x.objet for c in controles for x in c.lignes if x.etat == "echec"} == echecs
    assert ("non validée" in mention(controles)) == (pays not in ("fr", "it"))


def test_the_french_rate_shock_exceeds_the_senates_by_the_interest_on_interest():
    """The note beside the Senate's 40 bn says 38 once the extra interest is not itself borrowed."""
    depart, t = base("fr", 2035)
    avant, soldes = projeter(depart, t), [0.0] * len(t.annees)
    for _ in range(60):  # the primary effort that pays each year's extra interest, so that the debt stays on its path
        apres = projeter(depart, t, Reglages(debut=2027, taux=0.01, solde_an=tuple(soldes)))
        soldes = [s + b.deficit - a.deficit for s, a, b in zip(soldes, avant, apres, strict=True)]
    assert apres[-1].dette == pytest.approx(avant[-1].dette, rel=1e-6)
    assert (apres[-1].interets - avant[-1].interets) / 1e3 == pytest.approx(38, abs=0.5)


def test_the_japanese_rate_shock_is_early_rather_than_too_strong():
    """The ministry's three years, in bn JPY: the gap is there at once and does not widen."""
    ministere = {2027: 800, 2028: 2100, 2029: 3800}
    depart, t = sur_perimetre(*base("jp"), {"dette": 1_080_000})
    paires = zip(projeter(depart, t), projeter(depart, t, Reglages(debut=2027, taux=0.01)), strict=True)
    ecarts = {a.annee: (b.interets - a.interets) / 1e3 - ministere[a.annee] for a, b in paires if a.annee in ministere}
    assert all(900 < e < 1400 for e in ecarts.values())
    assert ecarts[2029] <= ecarts[2027]


def test_italy_pays_its_old_tax_credits_beyond_its_deficit():
    depart, t = base("it")
    sans = projeter(depart, replace(t, placements=()))
    assert t.placements[:5] == pytest.approx((0.021, 0.013, -0.001, -0.001, 0.0))
    ecart = {a.annee: 100 * (a.ratio - b.ratio) for a, b in zip(projeter(depart, t), sans, strict=True)}
    assert ecart[2026] == pytest.approx(2.1, abs=0.05)
    assert 2.5 < ecart[2031] < 3.2  # growth wears it down


def test_a_narrower_debt_follows_the_path_it_was_given():
    depart, t = base("us")
    chemin = projeter(*sur_perimetre(depart, t, {"ratios": [100.6, 120.2]}))
    assert [100 * chemin[0].ratio, 100 * chemin[-1].ratio] == pytest.approx([100.6, 120.2])
    reduit, _ = sur_perimetre(*base("jp"), {"dette": 1_080_000})
    assert reduit.dette == pytest.approx(1_080_000e3)
    assert reduit.interets / reduit.dette == pytest.approx(base("jp")[0].interets / base("jp")[0].dette)


@pytest.mark.parametrize("pays", PAYS)
def test_a_check_says_whether_it_judges_the_accounts_or_the_model(pays):
    controles = controler(pays)
    origines = {c.nom.split(" de 2015")[0]: c.origine for c in controles}
    assert origines["Les comptes s'équilibrent"] == origines["Les chiffres publiés sont retrouvés"] == "source"
    assert origines["Les ordres de grandeur extérieurs sont respectés"] == "calcul"
    assert origines["Le passé est rejoué"] == ("calcul" if charger_pack(pays).AJUSTEMENT_EXACT else "source")
    assert ("Aucun écart" == bilan(controles)) == (pays in ("fr", "it"))


@pytest.mark.parametrize("pays", ["de", "it", "us", "kr", "jp", "br"])
def test_the_calibration_matches_its_extracts(pays):
    pack_pays = charger_pack(pays)
    p, k = getattr(pack_pays, "OCDE", pack_pays.PACK), pack_pays.toml("calibrage.toml")
    ocde = {m: p._serie("perspectives", MEASURE=m) for m in ("GDP", "IRL", "IRS")}
    fmi = {m: p._serie("fmi", MEASURE=m) for m in ("GGXCNL_NGDP", "PPPGDP", "PPPEX")}
    fin, debut_, fin_ = max(ocde["GDP"]), *(fmi["PPPGDP"][a] * fmi["PPPEX"][a] for a in (max(ocde["GDP"]), max(fmi["PPPGDP"])))
    attendu = {
        "deficit_vise": {a: -v for a, v in fmi["GGXCNL_NGDP"].items()},
        "croissance_nominale": {a: 100 * (ocde["GDP"][a] / ocde["GDP"][a - 1] - 1) for a in ocde["GDP"] if a - 1 in ocde["GDP"]}
        | {fin + 1: 100 * ((fin_ / debut_) ** (1 / (max(fmi["PPPGDP"]) - fin)) - 1)},
        "taux_long": ocde["IRL"],
        "taux_court": ocde["IRS"],
    }
    if pays == "br":  # the OECD forecasts no long rate for Brazil: the current one, then its gap with the short rate
        assert ocde["IRL"] == {}
        ecart = k["taux_long"]["2026"] - ocde["IRS"][2026]
        attendu["taux_long"] = {a: v + ecart for a, v in ocde["IRS"].items()}
    for nom, serie in attendu.items():
        for a, v in k[nom].items():
            if a.isdigit():
                assert v == pytest.approx(serie[int(a)], abs=0.0501), (nom, a)


@pytest.mark.parametrize("pays", ["de", "it", "us", "kr", "jp", "br"])
def test_the_imfs_gdp_in_value_grows_like_the_published_one(pays):
    """The two factors of the IMF's GDP find the growth the OECD publishes; volume plus consumer prices misses it by more."""
    pack_pays = charger_pack(pays)
    p = getattr(pack_pays, "OCDE", pack_pays.PACK)
    pib = p._serie("perspectives", MEASURE="GDP")
    dollars, taux, volume, prix = (p._serie("fmi", MEASURE=m) for m in ("PPPGDP", "PPPEX", "NGDP_RPCH", "PCPIPCH"))
    annees = range(2011, 2026)
    publiee = [100 * (pib[a] / pib[a - 1] - 1) for a in annees]
    rebatie = [100 * (dollars[a] * taux[a] / (dollars[a - 1] * taux[a - 1]) - 1) for a in annees]
    ancienne = [volume[a] + prix[a] for a in annees]
    ecart, ancien = (sum(abs(x - y) for x, y in zip(s, publiee, strict=True)) / len(publiee) for s in (rebatie, ancienne))
    assert ecart < 0.2 < ancien


def test_baseline_hits_the_targeted_deficits():
    assert [a.deficit for a in REFERENCE[:2]] == pytest.approx([0.054, 0.05])


def test_steady_rate_gives_the_textbook_result():
    """At one rate for old and new debt alike, interest is that rate on the year's mean debt."""
    d = replace(DEPART, dette_precedente=DEPART.dette, interets=0.03 * DEPART.dette, taux_court=0.03, indexation=0.0)
    n = len(TRAJECTOIRE.annees)
    t = replace(TRAJECTOIRE, taux_long=(0.03,) * n, taux_court=(0.03,) * n, indexation=())
    dette = d.dette
    for a in projeter(d, t):
        assert a.interets == pytest.approx(0.03 * (dette + a.dette) / 2)
        dette = a.dette


def test_a_rate_rise_bites_slowly():
    choc = projeter(DEPART, TRAJECTOIRE, Reglages(debut=2027, taux=0.01))
    surcout = [b.interets - a.interets for a, b in zip(REFERENCE, choc, strict=True)]
    assert surcout[0] == 0
    assert all(b > a for a, b in pairwise(surcout))
    assert surcout[1] < 0.002 * DEPART.dette  # far from the full point the first year


def test_a_stronger_multiplier_makes_the_effort_pay_less():
    r = lancer(RACINE / "scenarios" / "effort-primaire.toml").par_multiplicateur
    assert r["faible"][-1].ratio < r["central"][-1].ratio < r["fort"][-1].ratio


def test_replay_needs_the_published_adjustment():
    annees = rejouer(pack.charger().apu, 2015, 2025)
    assert [a.avec_ajustement for a in annees] == pytest.approx([a.observe for a in annees], abs=1e-4)
    assert max(abs(a.sans_ajustement - a.observe) for a in annees) > 0.01


@pytest.mark.parametrize("choc", [{"tauxx": 1}, {"taux": 1}, {"effort": 1, "annees": 3}])
def test_an_incomplete_shock_is_refused(choc):
    with pytest.raises(ValueError):
        lire_reglages(choc)


def test_a_scenario_without_a_hypothesis_is_refused(tmp_path):
    f = tmp_path / "x.toml"
    f.write_text('nom = "x"\npack = "fr"\n')
    with pytest.raises(ValueError, match="hypothesis"):
        lancer(f)


def test_the_baseline_is_also_told_at_the_markets_rate():
    """The reference keeps the Government's rate; the other path takes the extract's last month, and meets the same targets."""
    depart, t = base("fr")
    m = au_taux_du_marche("fr")
    dernier = max(charger_pack("fr").lire("taux"), key=lambda x: x["periode"])
    assert (m.mois, 100 * m.taux) == (dernier["periode"], pytest.approx(dernier["valeur"]))
    assert replace(m.trajectoire, taux_long=t.taux_long) == t
    assert m.trajectoire.taux_long == (t.taux_long[0], *[m.taux] * (len(t.annees) - 1))
    reference, marche = projeter(depart, t), projeter(depart, m.trajectoire)
    assert [a.deficit for a in marche[:2]] == pytest.approx([a.deficit for a in reference[:2]])
    assert (marche[-1].ratio > reference[-1].ratio) == (m.taux > t.taux_long[-1])
    assert au_taux_du_marche("it") is None


def test_a_cash_cushion_adds_what_keeps_its_weight():
    _, t = base("br")
    connus = avoirs("br", "F2")
    part = connus[max(connus)]
    assert t.placements == pytest.approx([part * g / (1 + g) for g in t.croissance])
    moitie = Parametres(sections={"br": {"placements": {"depots_gardes": 50, "source": "a"}}})
    assert base("br", p=moitie)[1].placements == pytest.approx([x / 2 for x in t.placements])
    ecrit = Parametres(sections={"br": {"placements": {"depots_gardes": 100, "2026": 1.0, "source": "a"}}})
    assert base("br", p=ecrit)[1].placements == pytest.approx([x + 0.01 for x in t.placements])


def test_a_plan_gives_what_it_borrows_beyond_its_deficit():
    """100 more of debt for a deficit of 60 and a surplus of 20 elsewhere: 40 were borrowed for something else, and 20 invested."""
    plan = {
        "dette": {"2025": 1000, "2026": 1100, "2027": 1150},
        "deficit_hors_social": {"2026": 60, "2027": 50},
        "excedent_social": {"2026": 20},
    }
    assert emprunts_du_plan(plan) == {2026: 60e3, 2027: 20e3}


def test_koreas_plan_replaces_the_rest_while_it_lasts():
    depart, t = base("kr")
    prevus = emprunts_du_plan(charger_pack("kr").toml("plan_budgetaire.toml"))
    pib = {a.annee: a.pib for a in projeter(depart, t)}
    for a, x in zip(t.annees, t.placements, strict=True):
        if a in prevus:
            assert x == pytest.approx(prevus[a] / pib[a])
    regles = charger_pack("kr").toml("calibrage.toml")["placements"]
    sans = base("kr", p=Parametres(sections={"kr": {"placements": {**regles, "plan": False}}}))[1]
    assert sans.placements[len(prevus) :] == t.placements[len(prevus) :]
    assert sans.placements[1] < t.placements[1]


def test_ageing_is_shown_beside_the_baseline_and_never_inside():
    from modules.dette_publique.vieillissement import avec_vieillissement

    reference, vieux = projeter(*base("fr")), avec_vieillissement("fr")
    assert [a.ratio for a in vieux if a.annee <= 2027] == [a.ratio for a in reference if a.annee <= 2027]
    assert 0.01 < vieux[-1].ratio - reference[-1].ratio < 0.04
    assert avec_vieillissement("us") is None
