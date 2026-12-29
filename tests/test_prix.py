"""The part of interest that follows prices, against what Insee publishes and against ten past years."""

from dataclasses import replace
from statistics import mean

import pytest

from modules.attentes import comptes
from modules.dette_publique.dynamique import Depart, Trajectoire, projeter
from modules.dette_publique.scenarios import base
from modules.plans.hypotheses import revue
from packs.fr import pack, prix

APU = pack.charger().apu
CALIBRAGE = pack.toml("calibrage.toml")["prix_indexation"]
PART = CALIBRAGE["part_indexee"] / 100
# bn EUR, indexation of the State's bonds in the general accounts that the national accounts take up. 2022 and 2023: Insee,
# complements to the accounts of 2023; 2024: complements to those of 2024, https://www.insee.fr/fr/statistiques/8574703
PUBLIE = {2022: 23.0, 2023: 8.5, 2024: 4.7}
# Overnight rate, mean of the year, in %: EONIA then the euro short-term rate, orders of magnitude.
COURT = {2015: -0.11, 2016: -0.32, 2017: -0.36, 2018: -0.36, 2019: -0.4, 2020: -0.55,
         2021: -0.57, 2022: -0.02, 2023: 3.2, 2024: 3.64, 2025: 2.17}  # fmt: skip


def ajout(annee: int) -> float:
    return PART * prix.hausse(annee) * APU[annee - 1].dette


@pytest.mark.parametrize(("annee", "publie"), PUBLIE.items())
def test_prices_add_about_what_insee_publishes(annee, publie):
    assert ajout(annee) / 1e3 == pytest.approx(publie, rel=0.2)


def test_the_calibration_repeats_the_extract():
    for a in (2025, 2026):
        assert CALIBRAGE[str(a)] == pytest.approx(100 * prix.hausse(a), abs=0.05)
    assert CALIBRAGE["part_indexee"] == revue()["part_indexee"]["central"]


def test_a_year_not_out_yet_has_no_rise():
    assert prix.hausse(2099) is None


def erreur(annee: int, avec_prix: bool) -> float:
    """bn EUR: the interest published, less the engine's when it is given all the rest of the year."""
    x, avant, p = APU[annee - 1], APU[annee - 2], APU[annee]
    depart = Depart(
        annee - 1, x.pib, x.dette, x.interets, avant.dette, *pack.maturites(annee - 1), COURT[annee - 1] / 100, x.recettes / x.pib,
        ajout(annee - 1) if avec_prix else 0.0,
    )  # fmt: skip
    t = Trajectoire(
        (annee,), (p.pib / x.pib - 1,), (comptes._taux("taux", annee),), (COURT[annee] / 100,), (-p.solde / p.pib,),
        ((p.dette - x.dette + p.solde) / p.pib,), (PART * prix.hausse(annee),) if avec_prix else (),
    )  # fmt: skip
    return (p.interets - projeter(depart, t)[0].interets) / 1e3


def test_following_prices_brings_interest_closer_over_ten_years():
    sans, avec = (mean(abs(erreur(a, x)) for a in range(2016, 2026)) for x in (False, True))
    assert (round(sans, 1), round(avec, 1)) == (4.2, 3.0)


def test_a_rise_in_prices_does_not_last():
    """Twice the rise in 2026 alone: more interest that year, then only the interest on what it added."""
    depart, t = base("fr")
    t = replace(t, deficit_vise=(0.05,) + (None,) * (len(t.annees) - 1))
    haut = replace(t, indexation=(2 * t.indexation[0], *t.indexation[1:]))
    a, b = projeter(depart, t), projeter(depart, haut)
    assert b[0].interets - a[0].interets == pytest.approx(t.indexation[0] * depart.dette)
    assert abs(b[1].interets - a[1].interets) < 0.05 * (b[0].interets - a[0].interets)


def test_the_message_separates_prices_from_the_engines_own_error():
    attente = comptes.lire(comptes.chemin(2026))
    a = attente.attendu
    p = comptes.Publie(
        a.pib, a.dette, a.deficit, a.interets + 7_000, attente.depart.dette, attente.depart.pib, attente.depart.interets,
        attente.trajectoire.taux_long[0], attente.trajectoire.taux_court[0], (0.018, 0.04), True,
    )  # fmt: skip
    c = comptes.causes_interets(attente, p)
    assert c["prix"] == pytest.approx(7_000, abs=700)
    assert abs(c["calcul"]) < 700
    assert "prix qui relèvent la dette indexée" in comptes.message(attente, p)


def test_what_is_frozen_from_now_on_keeps_the_prices():
    x = comptes.lire(comptes.texte(2026, comptes.date(2026, 12, 29), {}, ""))
    assert x.trajectoire.indexation[0] == pytest.approx(PART * 0.04)
    assert x.depart.indexation == pytest.approx(PART * 0.018 * APU[2024].dette)
