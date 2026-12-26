from datetime import date
from pathlib import Path

import pytest

from modules.regles.calcul import Calcul, appliquer, comparer, lire_situation
from modules.regles.commande import lancer_regles, lire_cas
from modules.regles.formules import arrondi, lire_formule, tronque
from modules.regles.legislation import lire_legislation

ICI = Path(__file__).parent / "regles"
PAYS, REFORME, CAS = ICI / "pays.toml", ICI / "reforme.toml", ICI / "cas.toml"
JOUR = date(2026, 3, 1)


def calcul(jour=JOUR, fichiers=(PAYS,), cas=None):
    loi = lire_legislation(*fichiers)
    return Calcul(loi, lire_situation(loi, cas or lire_cas(CAS)["cas"]), jour)


def essayer(tmp_path, texte):
    (tmp_path / "essai.toml").write_text(texte, encoding="utf-8")
    return lire_legislation(PAYS, tmp_path / "essai.toml")


def test_a_case_worked_out_by_hand():
    c = calcul()
    assert c.valeur("revenu", "maison") == 72000  # (60,000 + 20,000) less 10 %
    assert c.valeur("parts", "maison") == 2.5
    assert c.valeur("impot_du", "maison") == 4700  # 28,800 a share: 10 % above 10,000, times 2.5
    assert c.valeur("part_du_revenu", "alice") == pytest.approx(0.75)
    assert sum(c.valeur("part_du_revenu", x) for x in ("alice", "bruno", "chloe")) == pytest.approx(1)


def test_the_version_in_force_that_day_applies():
    cas = {"personne": {"dana": {"salaire": 20000}}, "foyer": {"studio": {"membres": ["dana"], "loyer": 9000}}}
    assert calcul(date(2025, 12, 31), cas=cas).valeur("aide", "studio") == 1200
    assert calcul(date(2026, 1, 1), cas=cas).valeur("aide", "studio") == 1500
    assert calcul(date(2022, 6, 30), cas=cas).valeur("aide", "studio") == 0  # the benefit starts the next day


def test_a_figure_missing_on_a_day_is_refused(tmp_path):
    loi = essayer(tmp_path, '[[regles.revenu.versions]]\nformule = "somme(salaire) * abattement"\n')  # the figure starts in 2020
    with pytest.raises(ValueError, match="parametres.abattement: nothing in force on 2019-01-01"):
        Calcul(loi, lire_situation(loi, lire_cas(CAS)["cas"]), date(2019, 1, 1)).valeur("revenu", "maison")


@pytest.mark.parametrize(("jour", "impot"), [(date(2025, 6, 1), 4700), (JOUR, 11300), (date(2028, 1, 1), 4700)])
def test_a_reform_applies_during_its_own_dates_only(jour, impot):
    assert calcul(jour, (PAYS, REFORME)).valeur("impot_du", "maison") == impot


def test_a_reform_changes_only_what_it_repeats():
    assert comparer(calcul(), calcul(fichiers=(PAYS, REFORME))) == [("impot_du", "maison", 4700, 11300)]


def test_scale_and_roundings():
    tranches = ((0.0, 0.0), (10000.0, 0.1), (30000.0, 0.3))
    assert [appliquer(tranches, x) for x in (-5, 0, 10000, 30000, 40000)] == [0, 0, 0, 2000, pytest.approx(5000)]
    assert (arrondi(2.5), arrondi(3.5), arrondi(0.1 + 0.2, 0.1), arrondi(-2.5)) == (3, 4, 0.3, -3)
    assert (tronque(2.99), tronque(1234, 100), tronque(0.1 * 3, 0.1)) == (2, 1200, 0.3)


@pytest.mark.parametrize(
    "texte",
    [
        "__import__('os')",
        "open(x)",
        "x.__class__.y",
        "[1, 2]",
        "x ** 9",
        "lambda: 1",
        "'a'",
        "bareme(x + 1, 2)",
        "nombre(x)",
        "1 +",
    ],
)
def test_a_formula_is_never_run_as_python(texte):
    with pytest.raises(ValueError, match="formula"):
        lire_formule(texte)


REGLE = '[regles.x]\nnom = "X"\nentite = "{}"\n[[regles.x.versions]]\nformule = "{}"\n'


@pytest.mark.parametrize(
    ("texte", "message"),
    [
        (REGLE.format("foyer", "revenus"), "`revenus` is not known for foyer"),
        (REGLE.format("foyer", "salaire"), "`salaire` is not known for foyer"),
        (REGLE.format("personne", "somme(salaire)"), "not known for the members"),
        (REGLE.format("personne", "bareme(tva, salaire)"), "unknown scale"),
        (REGLE.format("personne", "foyer.salaire"), "cannot be read"),
        (REGLE.format("ville", "1"), "unknown entity"),
        ('[regles.x]\nnom = "X"\n', "needs `nom`, `entite`"),
        ('[impots.x]\nnom = "X"\n', "unknown sections"),
        ('[donnees.revenu]\nnom = "X"\nentite = "foyer"\n', "both in"),
        ("[[parametres.abattement.versions]]\nvaleur = 1\n[[parametres.abattement.versions]]\nvaleur = 2\n", "overlap"),
        ("[[parametres.abattement.versions]]\nvaleurs = 1\n", "unknown fields"),
        ("[[parametres.abattement.versions]]\ndebut = 2020-01-01\n", "needs `valeur`"),
        ("[[baremes.impot.versions]]\ntranches = [[10, 0.1], [0, 0]]\n", "must rise"),
        ("[[baremes.impot.versions]]\ntranches = [0, 10]\n", "list of"),
    ],
)
def test_a_wrong_file_is_refused(tmp_path, texte, message):
    with pytest.raises(ValueError, match=message):
        essayer(tmp_path, texte)


def test_rules_that_depend_on_each_other_are_refused(tmp_path):
    loi = essayer(tmp_path, '[[regles.parts.versions]]\nformule = "impot_du + 1"\n')
    with pytest.raises(ValueError, match="impot_du > parts > impot_du"):
        Calcul(loi, lire_situation(loi, lire_cas(CAS)["cas"]), JOUR).valeur("impot_du", "maison")


@pytest.mark.parametrize(
    ("cas", "message"),
    [
        ({"ville": {}}, "unknown entity"),
        ({"personne": {"a": {"loyer": 1}}}, "not a piece of data of personne"),
        ({"personne": {"a": {"salaire": "beaucoup"}}}, "must be a number"),
        ({"foyer": {"f": {"membres": ["a"]}}}, "is not a personne"),
        ({"personne": {"a": {}}, "foyer": {"f": {"membres": ["a"]}, "g": {"membres": ["a"]}}}, "both f and g"),
        ({"personne": {"a": {}}, "foyer": {"a": {}}}, "described twice"),
    ],
)
def test_a_wrong_case_is_refused(cas, message):
    with pytest.raises(ValueError, match=message):
        lire_situation(lire_legislation(PAYS), cas)


def test_missing_data_without_a_default_is_refused():
    cas = {"personne": {"a": {}}, "foyer": {"f": {"membres": ["a"]}}}
    with pytest.raises(ValueError, match="`loyer` is needed"):
        calcul(cas=cas).valeur("aide", "f")


def test_versions_without_a_source_are_listed(tmp_path):
    assert lire_legislation(PAYS, REFORME).lacunes() == []
    loi = essayer(tmp_path, "[[parametres.abattement.versions]]\ndebut = 2027-01-01\nvaleur = 0.2\n")
    assert loi.lacunes() == ["parametres.abattement, version of 2027-01-01 in essai.toml: no source"]


def test_the_command_explains_each_result(capsys):
    assert lancer_regles([str(CAS)]) == 0
    sortie = capsys.readouterr().out
    assert "Impôt dû, maison : 4 700" in sortie
    assert "[Code fictif, art. 2]" in sortie
    assert "4 700 puis 11 300, soit +6 600" in sortie
    assert lancer_regles([]) == 2
