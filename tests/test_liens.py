import pytest

from modules.liens import commande
from modules.liens.releve import (
    ATTENDUS,
    FAMILLES,
    Attendus,
    Lien,
    fausses_preuves,
    lire_attendus,
    modules,
    non_decrits,
    pages,
    tableau_des_pays,
)


def test_every_declared_link_is_still_in_the_code():
    assert fausses_preuves(lire_attendus()) == []


def test_every_engine_named_exists():
    assert set(lire_attendus().moteurs) <= set(modules())


def test_a_proof_that_no_longer_holds_is_named():
    perdu = Lien("circuit", ("branches",), "Rien", preuve=("modules/circuit/economie.py", "modules.branches.modele", "Disparu"))
    assert "Disparu" in fausses_preuves(Attendus(frozenset(), ("circuit", "branches"), (perdu,)))[0]


def test_a_link_made_without_being_declared_is_found():
    connus = lire_attendus()
    sans = Attendus(connus.outils, connus.moteurs, tuple(li for li in connus.liens if li.lit != "prospective"))
    assert any("prospective lit projeter" in x for x in non_decrits(sans))


def test_a_missing_link_needs_a_reason(tmp_path):
    fichier = tmp_path / "attendus.toml"
    fichier.write_text('outils = []\nmoteurs = ["a", "b"]\n[[liens]]\nlit = "a"\nde = ["b"]\nquoi = "x"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="pourquoi"):
        lire_attendus(fichier)
    assert lire_attendus(ATTENDUS).liens


def test_a_module_shown_by_the_app_is_not_called_hidden():
    caches = {x.quoi.split(" : ")[0] for x in pages()}
    assert "versements" not in caches and "circuit" not in caches


def test_the_table_of_countries_knows_who_has_branches():
    assert {"fr", "us"} <= set(tableau_des_pays()["branches"])


@pytest.mark.parametrize("options", [[], *([f] for f in FAMILLES)])
def test_every_view_prints(options, capsys):
    assert commande.lancer_liens(options) == 0
    assert "## " in capsys.readouterr().out


def test_an_unknown_family_is_refused(capsys):
    assert commande.lancer_liens(["autre"]) == 2
    assert "Familles" in capsys.readouterr().out
