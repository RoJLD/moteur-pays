import pytest

from packs.format import ICI, lire_pack

# Published results, in billions: the bill approving the accounts of 2025, and annex 3 of the bill for 2026.
SOLDES = {
    ("sociale_2025", 2025): (-15.9, -0.2, -7.1, 1.2, 0.1),
    ("sociale_2026", 2026): (-12.5, -1.0, -3.0, 0.7, -1.7),
}
BRANCHES = ("maladie", "accidents_travail", "vieillesse", "famille", "autonomie")


@pytest.mark.parametrize("cle", SOLDES)
def test_each_branch_gives_back_its_published_result(cle):
    jeu = lire_pack(ICI / "fr").jeux[cle[0]]
    for branche, solde in zip(BRANCHES, SOLDES[cle], strict=True):
        assert jeu.solde({f"branche_{branche}"}, cle[1]) / 1e3 == pytest.approx(solde, abs=0.11), branche
