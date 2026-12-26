import pytest

from modules.dette_publique.scenarios import RACINE, charger_pack
from modules.regalien.cible import viser
from modules.regalien.commande import lancer_regalien
from modules.regalien.extraire import NIVEAUX, OCDE
from modules.regalien.lecture import (
    ENSEMBLE,
    ORDRE,
    FichePays,
    budgets,
    depenses,
    derniere_annee,
    domaines,
    emplois,
    fiche_pays,
    niveaux,
    organisation,
    pack,
    part_du_pib,
    pays_couverts,
    services,
)
from packs.structure import PAYS, structure

CODES = pays_couverts()


def test_every_country_covered_has_a_pack_and_the_oecd_ones_are_all_in():
    assert set(CODES) <= {p.parent.name for p in (RACINE / "packs").glob("*/pack.py")}
    assert set(OCDE) == set(CODES)


@pytest.mark.parametrize("pays", sorted(set(CODES) & set(PAYS)))
def test_the_total_is_the_one_already_in_the_packs(pays):
    ailleurs = structure(pays).depenses()
    for annee, x in depenses(pays).items():
        for f in ("GF02", ORDRE):
            if f in x[ENSEMBLE] and f in ailleurs.get(annee, {}):
                assert x[ENSEMBLE][f] == pytest.approx(ailleurs[annee][f], rel=0.01), (annee, f)


@pytest.mark.parametrize("pays", CODES)
def test_levels_cover_the_whole(pays):
    """Transfers between levels are counted twice, so their sum is never clearly under the total."""
    annee = derniere_annee(pays)
    for f in ("GF02", ORDRE):
        x = depenses(pays)[annee]
        assert sum(x[n].get(f, 0.0) for n in NIVEAUX if n in x) >= 0.98 * x[ENSEMBLE][f]
        assert sum(niveaux(pays, (f,), annee).values()) == pytest.approx(1)


@pytest.mark.parametrize("pays", CODES)
def test_the_parts_of_public_order_stay_within_it(pays):
    annee = derniere_annee(pays)
    parts = [part_du_pib(pays, d.fonctions, annee) for c, d in domaines().items() if c != "defense" and d.fonctions]
    if None not in parts:
        assert 0.8 * part_du_pib(pays, (ORDRE,), annee) <= sum(parts) <= part_du_pib(pays, (ORDRE,), annee) + 1e-9


def test_programmes_and_powers_named_by_a_country_exist():
    for pays in CODES:
        fiche = fiche_pays(pays)
        for x in fiche.domaines.values():
            assert all(p in pack(pays).programmes for p in x.programmes), pays
            assert all(c in pack(pays).institutions.competences for c in x.competences), pays


def test_the_budget_stays_under_the_national_accounts():
    """Same year, State only: the budget leaves out employer pension contributions."""
    for code in ("defense", "securite", "justice", "prisons"):
        execute = next(b for b in budgets("fr", code) if b.annee == 2024)
        comptes = sum(depenses("fr")[2024]["S1311"][f] for f in domaines()[code].fonctions)
        assert 0.6 * comptes < execute.total < comptes, code


def test_france_is_described_down_to_its_operators():
    asile = organisation("fr", "asile")
    assert "ministere_interieur" in asile.responsables and any("OFPRA" in n for n, _ in asile.operateurs)
    assert emplois("fr", "defense") > 250_000 and emplois("us", "defense") is None
    assert any("police nationale" in x for x in services("fr", "ministere_interieur"))
    assert niveaux("fr", ("GF0302",), 2024)["S1313"] > 0.8  # firefighters are paid locally


def test_a_programme_is_counted_once():
    with pytest.raises(ValueError, match="two domains"):
        FichePays(domaines={"justice": {"programmes": ["107"]}, "prisons": {"programmes": ["107"]}})
    with pytest.raises(ValueError, match="unknown domains"):
        FichePays(domaines={"marine": {}})


def test_a_target_is_reached_in_equal_steps_then_held():
    t = viser("fr", "defense", 3.0, 2030, depart=2.0)
    assert [t.points[a] for a in (2027, 2028, 2030, 2035)] == pytest.approx([2.25, 2.5, 3.0, 3.0])
    pib = charger_pack("fr").charger().apu[2025].pib
    assert t.montants[2030] > 0.01 * pib and t.dettes.haut[1] > 0 and t.annee_depart is None


def test_staying_put_costs_nothing_and_cutting_brings_money_in():
    assert all(abs(x) < 1e-6 for x in viser("kr", "defense", 2.0, 2030, depart=2.0).montants.values())
    assert viser("us", "defense", 2.0, 2030).montants[2030] < 0
    assert viser("de", "defense", 3.5, 2035).dettes is None  # plans do not run there yet


def test_a_target_needs_a_known_start_and_a_year_within_reach():
    with pytest.raises(ValueError, match="depart"):
        viser("fr", "asile", 1.0, 2030)
    with pytest.raises(ValueError, match="projection"):
        viser("fr", "defense", 3.5, 2050)


@pytest.mark.parametrize(
    "options, code",
    [([], 0), (["fr"], 0), (["us"], 0), (["de"], 0), (["cible", "defense", "3.5", "2035", "depart=2.1"], 0), (["cible", "x", "1", "2030"], 2),
     (["es"], 2), (["cible"], 2)],
)  # fmt: skip
def test_the_command_answers(options, code, capsys):
    assert lancer_regalien(options) == code and capsys.readouterr().out
