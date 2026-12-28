"""One file describes a reform, and every model reads the same amounts in it."""

from pathlib import Path

import pytest

from modules.menages.effets import total
from modules.plans.hypotheses import RACINE
from modules.reformes.commande import lancer_reforme
from modules.reformes.reforme import CORRESPONDANCES, activite, lire_reforme, reformes, selon_les_ecoles

ENTETE = 'nom = "Essai"\nhypothese = "Rien"\necrite_le = 2026-12-26\n'


def ecrire(tmp_path: Path, texte: str) -> Path:
    chemin = tmp_path / "essai.toml"
    chemin.write_text(ENTETE + texte, encoding="utf-8")
    return chemin


def test_every_reform_of_the_repository_runs():
    assert len(reformes()) >= 3
    for r in reformes().values():
        annees, etats = activite(r)
        assert len(annees) == len(etats)


def test_a_recovery_plan_is_a_reform():
    r = lire_reforme(RACINE / "plans" / "effort-recettes.toml")
    assert r.montants(2035) and all(p.montant < 0 for p in r.montants(2035))


def test_amounts_follow_the_calendar_and_change_sign(tmp_path):
    r = lire_reforme(ecrire(tmp_path, '[[mesures]]\nlevier = "tva"\nmontant = 1.0\ndebut = 2027\nannees = 2\nfin = 2029\n'))
    assert [total(r.montants(a), "tva") for a in (2026, 2027, 2028, 2029, 2030)] == pytest.approx([0, -0.5, -1, -1, 0])


def test_pensions_go_to_retired_households_unless_told_otherwise(tmp_path):
    mesure = '[[mesures]]\nlevier = "pensions"\nmontant = -0.5\ndebut = 2027\n'
    assert lire_reforme(ecrire(tmp_path, mesure)).parts == ("retraites",)
    assert lire_reforme(ecrire(tmp_path, mesure + 'part = "modestes"\n')).parts == ("modestes",)


def test_every_measure_of_a_plan_is_placed_except_those_read_by_study_alone():
    from modules.plans.hypotheses import leviers

    assert set(leviers()) - set(CORRESPONDANCES) == {"age", "taxe_carbone", "aide_industrie"}


@pytest.mark.parametrize(
    ("texte", "message"),
    [
        ('[[mesures]]\nlevier = "age"\nmontant = 1.0\ndebut = 2027\n', "not in the circuit"),
        ('[[mesures]]\nlevier = "tva"\nmontant = 1.0\ndebut = 2027\npart = "modestes"\n', "cannot be chosen"),
        ('[[mesures]]\nlevier = "pensions"\nmontant = 99.0\ndebut = 2027\n', "which weighs"),
        ("[reactions]\noptimisme = 1.0\n", "unknown reactions"),
        ("budget = 3\n", "unknown settings"),
    ],
)
def test_a_reform_that_makes_no_sense_is_refused(tmp_path, texte, message):
    with pytest.raises(ValueError, match=message):
        lire_reforme(ecrire(tmp_path, texte))


def test_a_reform_can_change_a_reaction(tmp_path):
    mesure = '[[mesures]]\nlevier = "prestations"\nmontant = -1.0\ndebut = 2027\n'
    avant = activite(lire_reforme(ecrire(tmp_path, mesure)))[1][-1].pib
    apres = activite(lire_reforme(ecrire(tmp_path, mesure + "[reactions]\nrevenu_consommation = 0.8\n")))[1][-1].pib
    assert apres < avant


def test_an_empty_reform_changes_nothing_anywhere(tmp_path):
    r = lire_reforme(ecrire(tmp_path, ""))
    assert activite(r)[1][-1].pib == pytest.approx(0)
    assert all(x == pytest.approx(0) for points in selon_les_ecoles(r).values() for x in points)


def test_the_command_reads_one_file_with_its_typical_case(tmp_path, capsys):
    cas = RACINE / "tests" / "regles" / "cas.toml"
    chemin = ecrire(tmp_path, f'cas = ["{cas}"]\n[[mesures]]\nlevier = "tva"\nmontant = 0.5\ndebut = 2027\n')
    assert lancer_reforme([str(chemin)]) == 0
    sortie = capsys.readouterr().out
    assert "Hausse de TVA : rapporte" in sortie and "Cas type" in sortie and "Post-keynésienne" in sortie


def test_the_command_compares_every_reform(capsys):
    assert lancer_reforme([]) == 0
    assert "Investir" in capsys.readouterr().out
    assert lancer_reforme(["a", "b"]) == 2
