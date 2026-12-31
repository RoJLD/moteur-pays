"""Firms that buy, borrow and fail: accounts of the sample, reactions to shocks, and published figures found or shown as missed."""

import pytest

from modules.faillites.commande import lancer_faillites, lire_options
from modules.faillites.lecture import controles, effets, jouer, moyenne
from modules.faillites.modele import (
    SANS_CHOC,
    Choc,
    _peupler,
    debouches,
    lire_choix,
    lire_fiche,
    lire_reactions,
    simuler,
)

C = lire_choix()
PEU = (1, 2, 3)


def _an(choc, c=C, annee=0):
    return moyenne(jouer("fr", c, choc, 3, PEU))[annee]


def test_the_sample_adds_up_to_the_published_totals():
    fiche, firmes = lire_fiche("fr"), _peupler("fr", C, 1)
    for k, s in fiche["secteurs"].items():
        membres = [e for e in firmes if e.secteur == k]
        assert sum(e.poids * e.va for e in membres) == pytest.approx(1472.7e3 * s["va"] / 100 * sum(s["parts_va"]) / 100)
        assert sum(e.poids * e.emplois for e in membres) == pytest.approx(
            15866.8 * s["emploi"] / 100 * sum(s["parts_emploi"]) / 100
        )
        micro = sum(e.poids for e in membres if e.taille == 0)
        assert micro == pytest.approx(1000 * s["nombre"] * s["parts_nombre"][0] / 100)


def test_sales_go_somewhere_and_only_once():
    for ventes in debouches("fr").values():
        assert 0 < sum(ventes.values()) < 1
    for i, e in enumerate(_peupler("fr", C, 1)):
        assert e.autres_ventes + sum(x for _, x in e.clients) == pytest.approx(1)
        assert all(j != i for j, _ in e.clients)


def test_the_same_draw_gives_the_same_run_and_another_draw_does_not():
    un, deux, autre = (simuler("fr", C, SANS_CHOC, 4, g) for g in (1, 1, 2))
    assert un == deux != autre


def test_an_ordinary_year_stays_ordinary():
    a = [_an(SANS_CHOC, annee=i) for i in range(3)]
    assert max(x.defaillances for x in a) < 1.15 * min(x.defaillances for x in a)
    assert all(99 < x.activite < 100.01 for x in a)


def test_more_firms_fail_when_demand_falls_and_more_again_when_it_falls_further():
    normale, moins, bien_moins = (_an(x).defaillances for x in (SANS_CHOC, Choc({"tous": (-3.0,)}), Choc({"tous": (-10.0,)})))
    assert normale < moins < bien_moins


def test_dearer_loans_and_weaker_banks_make_firms_fail():
    normale = _an(SANS_CHOC, annee=1).defaillances
    assert _an(Choc(taux=2.0), annee=1).defaillances > normale
    banques = _an(Choc(banques=1.0))
    assert banques.defaillances > _an(SANS_CHOC).defaillances
    assert banques.solidite < _an(SANS_CHOC).solidite - 0.9


def test_a_sector_carries_its_suppliers_with_it():
    choc, sans = Choc({"construction": (-10.0,)}), SANS_CHOC
    final = 1 - sum(debouches("fr")["construction"].values())
    pertes = _an(sans, annee=1).activite - _an(choc, annee=1).activite
    assert (
        pertes > 1.2 * 10 * final * 7.8 / 94.3
    )  # more than what construction itself no longer sells to households and the State
    choc, sans = _an(choc), _an(sans)  # the first year: later, builders have cut their staff
    assert choc.secteurs["construction"] > 1.1 * sans.secteurs["construction"]


def test_without_chains_suppliers_lose_nothing():
    q = simuler("fr", C, Choc(chaines=False), 4)
    assert all(t.impayes == 0 for t in q)
    assert _an(Choc(chaines=False)).defaillances < _an(SANS_CHOC).defaillances


def test_unpaid_bills_cost_less_when_more_is_recovered():
    tout = lire_choix({"factures_recuperees": 0.3})
    assert _an(SANS_CHOC, tout).impayes < _an(SANS_CHOC).impayes


def test_effects_come_with_their_spread():
    e = effets("fr", C, Choc({"tous": (-3.0,)}), 3, PEU)[0]
    assert e.bornes[0] <= e.defaillances <= e.bornes[1]
    assert e.activite == pytest.approx(-3, abs=0.6)


def test_what_is_found_and_what_is_missed():
    tous = controles()
    assert all(x.tenu for x in tous if x.cale)
    libres = {x.nom: x.tenu for x in tous if not x.cale}
    assert len(libres) == 4
    assert [k for k, tenu in libres.items() if not tenu] == ["Part des crédits portés par les entreprises défaillantes"]


def test_choices_state_their_origin_and_stay_in_their_range():
    for r in lire_reactions().values():
        assert r.origine in {"étude", "calée", "choix"} and r.source
        assert r.plage[0] <= r.valeur <= r.plage[1]


def test_worlds_and_reforms_are_read_as_shocks():
    _, choc, _, titre = lire_options("fr", ["monde=recession"])
    assert choc.demande["tous"][::4] == (-5.0, -4.0, -3.0) and "2028" in titre
    assert lire_options("fr", ["monde=choc-de-taux"])[1].taux == pytest.approx(2.0)
    _, choc, _, _ = lire_options("fr", ["reforme=reformes/tva-contre-prime.toml"])
    assert len(choc.demande["tous"]) == len(choc.travail) == len(choc.prix) == 12
    assert set(choc.impot) == {0.0}
    _, choc, _, titre = lire_options("fr", ["reforme=reformes/cotisations-contre-tva.toml"])
    assert choc.travail[0] < choc.prix[0] < 0 and "Coût du travail" in titre  # firms keep part of the cut at first


def test_cheaper_work_saves_firms_and_lower_prices_take_it_back():
    normale = _an(SANS_CHOC, annee=1).defaillances
    assert _an(Choc(travail=(-2.0,)), annee=1).defaillances < normale
    assert _an(Choc(prix=(-2.0,)), annee=1).defaillances > normale
    assert _an(Choc(travail=(0.0,), prix=(0.0,), impot=(0.0,))) == _an(SANS_CHOC)


def test_a_cut_of_corporate_tax_hardly_reaches_firms_that_fail():
    normale = _an(SANS_CHOC, annee=1).defaillances
    assert _an(Choc(impot=(-20.0,)), annee=1).defaillances == pytest.approx(normale, rel=0.03)


@pytest.mark.parametrize("options", [["choix"], ["controles"]])
def test_the_command_answers(options, capsys):
    assert lancer_faillites(options) == 0
    assert len(capsys.readouterr().out.splitlines()) > 10


@pytest.mark.parametrize(
    "options",
    [["inconnu"], ["demande:lune=1"], ["demande=x"], ["monde=calme"], ["monde=mars"], ["choix", "taux=1"], ["monde=recession", "taux=1"], ["reforme=nulle-part.toml"]],
)  # fmt: skip
def test_the_command_refuses_what_it_does_not_know(options):
    assert lancer_faillites(options) == 2
