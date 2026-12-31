"""Debt, rates and activity answer each other, and nothing else of the circuit moves."""

from itertools import pairwise

import pytest

from modules.circuit.boucle import Lien, boucler, lien
from modules.circuit.calage import lire_comportements
from modules.circuit.economie import lire_economie
from modules.circuit.modele import simuler

ECO, C = lire_economie("fr"), lire_comportements()


def etats(mesure="impot_societes", montant=1.0, annees=10):
    return simuler(ECO, C, {mesure: (montant,)}, annees)


def test_without_a_reaction_the_circuit_is_left_as_it_was():
    vus = etats()
    for e, r in zip(vus, boucler("fr", vus, lien("bas")), strict=True):
        assert (r.pib, r.taux, r.frein) == (e.pib, 0, 0)


def test_a_debt_that_grows_costs_more_and_holds_activity_back():
    vus = etats()
    sans, avec, fort = (boucler("fr", vus, lien(cas)) for cas in ("bas", "central", "haut"))
    assert avec[0] == sans[0]  # lenders look at last year's debt
    for avant, r in pairwise(avec):
        assert r.taux == pytest.approx(0.03 * avant.dette)
    assert fort[-1].pib < avec[-1].pib < sans[-1].pib
    assert fort[-1].dette > avec[-1].dette > sans[-1].dette


def test_a_debt_that_falls_does_the_opposite():
    fin = boucler("fr", etats(montant=-1.0))[-1]
    assert fin.dette < 0 and fin.taux < 0 and fin.frein > 0


def test_the_drag_is_the_one_the_banque_de_france_publishes():
    """One point more on the long rate from the second year on takes away 0.04, 0.10, 0.16 then 0.19 % of GDP."""
    vus = etats("prestations", annees=8)
    sans = boucler("fr", vus, lien("bas"))
    # A reaction so small that debt does not move: the drag is then linear in it.
    x = Lien(1e-6, lien().frein)
    taux = [r.taux for r in boucler("fr", vus, x)]
    attendu = [-sum((taux[j] - taux[j - 1]) * x.frein[min(i - j, 3)] for j in range(1, i + 1)) for i in range(8)]
    assert [r.frein for r in boucler("fr", vus, x)] == pytest.approx(attendu, rel=1e-9)
    assert taux[1:] == pytest.approx([1e-6 * r.dette for r in sans[:-1]], rel=1e-4)
    assert x.frein == pytest.approx((0.04, 0.10, 0.16, 0.19))
