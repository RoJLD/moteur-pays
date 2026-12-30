import pytest

from ecran.niveau_monde import ANNEES, POSTES_SERVICES, PRIVE, PUBLIC, niveau_monde, poste
from packs import flux_publics
from packs.fr.exterieur import SERVICES

STATUTS = {"publie", "calcule", "estime", "inconnu"}


@pytest.fixture(scope="module")
def niveau():
    return niveau_monde()


def _totaux(niveau, annee, garder=lambda code: True):
    flux = niveau["flux"][annee]
    entre = sum(x[3] for x in flux if x[1] in (PUBLIC, PRIVE) and garder(x[0]))
    sort = sum(x[3] for x in flux if x[0] in (PUBLIC, PRIVE) and garder(x[1]))
    return entre, sort


@pytest.mark.parametrize("annee", ANNEES)
def test_everything_that_comes_in_goes_out_once_placements_are_counted(niveau, annee):
    entre, sort = _totaux(niveau, annee)
    assert entre == pytest.approx(sort, abs=0.02)


@pytest.mark.parametrize("annee", ANNEES)
def test_trade_income_and_transfers_add_up_to_the_published_current_and_capital_accounts(niveau, annee):
    def hors_placements(code):
        return niveau["noeuds"][code].get("parent", code)[2:] in ("biens", "services", "revenus", "transferts")

    for total, sens in zip(_totaux(niveau, annee, hors_placements), "CD", strict=True):
        publie = sum(poste(f"S1.S1.T.{sens}.{compte}._Z._Z._Z", annee) for compte in ("CA", "KA"))
        assert total == pytest.approx(publie, abs=0.02)


def test_every_flow_can_be_drawn(niveau):
    noeuds = niveau["noeuds"]
    for flux in niveau["flux"].values():
        for de, vers, _, montant, statut, source in flux:
            assert montant > 0 and statut in STATUTS
            assert set(source.split("+")) <= set(niveau["sources"])
            assert noeuds[de]["colonne"] + 1 == noeuds[vers]["colonne"]
    assert all(n.get("parent", c) in noeuds for c, n in noeuds.items())


@pytest.mark.parametrize("annee", ANNEES)
def test_what_goes_to_the_union_is_the_figure_of_the_public_accounts(niveau, annee):
    (carte,) = [x[3] for x in niveau["flux"][annee] if x[1] == "s_contribution_union"]
    comptes = sum(x.montant for x in flux_publics.charger("fr").ecritures if x.annee == annee and x.operation == "D76")
    assert carte == pytest.approx(comptes / 1e3, abs=1e-3)


@pytest.mark.parametrize("annee", ANNEES)
def test_what_remains_of_public_transfers_is_never_negative(niveau, annee):
    # The contribution comes from another source than the total it is taken from: a mismatch would show here.
    assert not [x for x in niveau["flux"][annee] if "retrait_transferts" in x[0] + x[1]]


def test_the_interest_paid_abroad_stays_within_all_public_interest(niveau):
    for x in niveau["details"]["dette_publique"].values():
        assert 0 < x["interets_etranger"] < x["interets"] and 0 < x["etranger"] < x["total"]
        assert sum(montant for _, montant in x["pays"]) < x["etranger"]


def test_partners_add_up_to_the_world(niveau):
    # The rest of the world is a difference: below zero, a country would be counted twice.
    for lignes in niveau["details"]["partenaires"].values():
        assert lignes[-1][0] == "Autres pays" and min(x for x in lignes[-1][1:] if x is not None) >= 0


def test_no_service_is_left_out():
    assert sorted(SERVICES.split("+")) == sorted(c for _, codes in POSTES_SERVICES.values() for c in codes)


def test_the_quarterly_share_held_abroad_is_close_to_the_yearly_one():
    """Two measures of the same thing: securities at market price every quarter, the whole debt at face value once a year."""
    from ecran.niveau_monde import dette_publique, titres_publics

    trimestres = {t: part for t, part, *_ in titres_publics()}
    assert len(trimestres) >= 46
    for annee, x in dette_publique().items():
        assert trimestres[f"{annee}-Q4"] == pytest.approx(100 * x["etranger"] / x["total"], abs=6), annee
