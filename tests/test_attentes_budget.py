from dataclasses import replace
from datetime import date

import pytest

from modules import attentes
from modules.attentes import budget
from packs.fr import budget_mensuel as source

SOLDE = source.totaux()[source.SOLDE]
NOVEMBRE = budget.lire(budget.chemin("2026-11"))
PASSE = "2025-10"


def attente_passee() -> budget.Attente:
    """October 2025 as the rule foresaw it from September, line by line."""
    postes = {k: budget.attendre(v, PASSE, "2025-09") for k, v in source.postes().items()}
    return budget.Attente(PASSE, date(2025, 10, 10), "2025-09", budget.attendre(SOLDE, PASSE, "2025-09"), 5.0, postes)


@pytest.fixture
def dossier(tmp_path, monkeypatch):
    monkeypatch.setattr(budget, "DOSSIER", tmp_path)
    return tmp_path


def test_the_totals_add_up_but_for_one_month_at_the_source():
    t = source.totaux()
    ecarts = {m: v - t[source.RECETTES][m] + t[source.DEPENSES][m] - t[source.COMPTES_SPECIAUX][m] for m, v in SOLDE.items()}
    # Insee's own four figures for April 2019 are 1.6 bn apart. They are kept as published.
    assert {m for m, e in ecarts.items() if abs(e) > 0.01} == {"2019-04"}


def test_the_lines_add_up_to_the_balance():
    postes = source.postes()
    for m in postes["TVA"]:
        assert sum(budget.SIGNES[k] * v[m] for k, v in postes.items()) == pytest.approx(SOLDE[m], abs=0.01)


def test_a_line_that_disappears_is_refused():
    with pytest.raises(RuntimeError, match="lines not found"):
        source.lire_postes([{"ligne_d_information": "Impôt sur le revenu", "31_01_2026": "1"}])


def test_two_columns_for_one_month_are_refused():
    lignes = [{"ligne_d_information": n, "30_01_2026": "1", "31_01_2026": "1"} for n in source.POSTES]
    with pytest.raises(RuntimeError, match="two columns"):
        source.lire_postes(lignes)


def test_the_expectations_frozen_in_december_2026():
    assert (NOVEMBRE.connu, NOVEMBRE.solde, NOVEMBRE.marge) == ("2026-10", -153.4, 6.4)
    for x in (NOVEMBRE, budget.lire(budget.chemin("2026-12"))):
        assert sum(budget.SIGNES[k] * v for k, v in x.postes.items()) == pytest.approx(x.solde, abs=0.15)


def test_the_rule_adds_this_years_lead_to_last_years_total():
    serie = {"2025-03": 10.0, "2025-04": 14.0, "2026-03": 12.0, "2025-12": 40.0, "2026-01": 3.0}
    assert budget.attendre(serie, "2026-04", "2026-03") == 16
    assert budget.attendre({"2025-01": 5.0, "2025-12": 40.0}, "2026-01", "2025-12") == 5  # a new year starts from nothing
    assert budget.suivant("2026-12") == "2027-01"


def test_the_margin_only_uses_years_before():
    serie = {f"{a}-{m:02}": float(m) for a in range(2013, 2027) for m in range(1, 13)}
    assert budget.marge_de(serie | {"2026-11": 999.0}, "2026-11", "2026-10") == 0


def test_the_message_explains_a_published_month():
    x = attente_passee()
    ecart = SOLDE[PASSE] - x.solde
    assert sum(budget.causes(x).values()) == pytest.approx(ecart, abs=0.01)
    texte = budget.message(x)
    assert "à fin octobre 2025" in texte
    assert "D'où vient l'écart" in texte
    assert "charge de la dette atteint" in texte
    assert "Si cet écart tient jusqu'à décembre" in texte
    assert "hors de la marge" in budget.message(replace(x, solde=x.solde - 50))


def test_the_totals_are_told_without_waiting_for_the_detail(monkeypatch):
    partiel = {k: {m: v for m, v in s.items() if m < PASSE} for k, s in source.postes().items()}
    monkeypatch.setattr(source, "postes", lambda: partiel)
    texte = budget.message(attente_passee())
    assert "Le détail par poste n'est pas encore publié" in texte
    assert "Publié" in texte


def test_the_next_month_is_frozen_once_and_only_with_its_detail(dossier, monkeypatch):
    connu = max(SOLDE)
    postes = source.postes()
    with monkeypatch.context() as m:
        m.setattr(source, "postes", lambda: {k: {p: v for p, v in s.items() if p < connu} for k, s in postes.items()})
        assert budget.figer_suivant() is None
    chemin = budget.figer_suivant()
    assert chemin == dossier / f"budget-{budget.suivant(connu)}.toml"
    assert budget.lire(chemin).connu == connu
    assert budget.figer_suivant() is None


def test_a_month_already_published_cannot_be_expected(dossier):
    with pytest.raises(ValueError, match="already published"):
        budget.figer(max(SOLDE))


def test_every_expectation_has_its_message():
    messages = attentes.messages()
    assert "comptes-2026" in messages
    assert any(k.startswith("budget-") for k in messages)
