import pytest

from modules.dotations.commande import DEFAUT, chercher, controler, lancer_dotations, lire_essai
from modules.dotations.repartition import Beneficiaire, combien_font_la_moitie, deplacer, par_taille
from packs.fr.dotations_communes import beneficiaires, ecartes

A = Beneficiaire("a", "A", 100, 1000.0, {"x": 30.0, "y": 0.0})
B = Beneficiaire("b", "B", 300, 2000.0, {"x": 10.0, "y": 20.0})


def test_an_envelope_moves_in_proportion_to_what_each_gets():
    assert deplacer([A, B], {"x": -8.0, "y": 8.0}) == {"a": -6.0, "b": 6.0}
    with pytest.raises(ValueError, match="cannot move"):
        deplacer([A, B], {"y": -21.0})
    with pytest.raises(ValueError, match="cannot move"):
        deplacer([A], {"y": 5.0})


def test_sizes_keep_everyone_and_count_losers():
    petits, grands = par_taille([A, B], {"a": -6.0, "b": 6.0}, [0, 300])
    assert (petits.nombre, petits.perdants, petits.solde, petits.a) == (1, 1, -6.0, 300)
    assert (grands.nombre, grands.perdants, grands.habitants, grands.a) == (1, 0, 300, None)
    assert combien_font_la_moitie([5.0, 3.0, 3.0, -11.0]) == 2 and combien_font_la_moitie([-1.0]) == 0


def test_communes_one_by_one_add_up_to_the_total_already_frozen():
    assert [c.etat for c in controler(lire_essai(DEFAUT))] == ["ok", "ok", "ok"]
    assert len(beneficiaires()) > 34_000 and ecartes()[1] < 2e6


def test_moving_money_to_equalising_grants_takes_from_the_largest_and_the_smallest():
    tous, essai = beneficiaires(), lire_essai(DEFAUT)
    soldes = deplacer(tous, essai["variation"])
    groupes = par_taille(tous, soldes, [0, 2000, 10000, 100000])
    assert [round(g.solde / 1e6) for g in groupes] == [-4, 11, 20, -27]
    assert sum(m < 0 for m in soldes.values()) / len(tous) == pytest.approx(0.556, abs=0.002)
    assert combien_font_la_moitie(list(soldes.values())) == 131


def test_one_commune_is_found_by_name_or_code_and_a_scenario_needs_its_hypothesis(tmp_path, capsys):
    tous = beneficiaires()
    assert chercher(tous, "angers") == chercher(tous, "049007") and len(chercher(tous, "Angers")) == 1
    assert lancer_dotations(["commune=Angers"]) == 0 and "160830 habitants" in capsys.readouterr().out
    x = tmp_path / "x.toml"
    x.write_text('nom = "x"\nniveau = "fr/dotations"\n[variation]\nforfaitaire = 1\n', encoding="utf-8")
    with pytest.raises(ValueError, match="hypothesis"):
        lire_essai(x)
    x.write_text('nom = "x"\nhypothese = "h"\nniveau = "fr/dotations"\n[variation]\ninconnue = 1\n', encoding="utf-8")
    with pytest.raises(ValueError, match="no grant called"):
        lire_essai(x)
