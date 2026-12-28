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


def test_an_envelope_is_shared_by_weight_between_a_floor_and_a_ceiling():
    from modules.dotations.partage import EnveloppeImpossible, partager

    assert partager(100, {"a": 1, "b": 3}).montants == {"a": 25, "b": 75}
    p = partager(100, {"a": 1, "b": 1, "c": 1}, {"a": 10, "b": 60}, 0.9, 1.2)
    assert p.montants == pytest.approx({"a": 12, "b": 54, "c": 34}) and p.valeur == pytest.approx(34)
    assert partager(50, {"a": 1, "b": 1}, au_plus={"a": 5}).montants == pytest.approx({"a": 5, "b": 45})
    with pytest.raises(EnveloppeImpossible, match="ceilings"):
        partager(50, {"a": 1}, au_plus={"a": 5})
    with pytest.raises(EnveloppeImpossible, match="floors"):
        partager(50, {"a": 1}, {"a": 100}, 0.9, 1.2)
    with pytest.raises(ValueError, match="nobody"):
        partager(50, {})


@pytest.fixture(scope="module")
def legal():
    from modules.dotations.formule import lire_regles
    from packs.fr.dgf import calculer, communes

    regles = lire_regles("fr-dgf-2025")
    return regles, calculer(regles, communes())


def test_the_legal_formula_finds_what_each_commune_was_paid(legal):
    from modules.dotations.formule import ecarts
    from packs.fr.dgf import PARTS, verses

    _, c = legal
    loin = {p: len(ecarts(c.montants[p], verses()[p], 0.01)) for p in PARTS}
    assert loin.pop("dsu") == 11 and loin.pop("forfaitaire") <= 21
    assert loin.pop("perequation") <= 6 and max(loin.values()) <= 4 and loin["bourg_centre"] == loin["nationale"] == 0
    assert not ecarts(c.montants["bourg_centre"], verses()["bourg_centre"], 0.0)


def test_the_value_of_a_point_comes_out_of_the_envelope_alone(legal):
    from modules.dotations.formule import points_publies

    regles, c = legal
    for k, publie in points_publies(regles).items():
        assert c.points[k] == pytest.approx(publie, rel=3e-3 if k.startswith("progression") else 1e-5), k


def test_the_law_lets_through_300_million_but_not_500(capsys):
    from modules.dotations.formule import DEFAUT as TROIS_CENTS
    from modules.dotations.formule import essayer, lancer_formule, lire_essai

    tous, soldes, avant, apres = essayer(lire_essai(TROIS_CENTS))
    groupes = par_taille(tous, soldes, [0, 2000, 10000])
    assert [round(g.solde / 1e6) for g in groupes] == [25, 8, -33]
    assert min(soldes[b.code] / b.recettes for b in tous) > -0.01
    assert apres.points["ecretement"] > 15 * avant.points["ecretement"]
    assert lancer_formule([str(TROIS_CENTS.with_name("fr-500-millions-par-la-formule.toml"))]) == 0
    assert "n'en laissent passer que 456" in capsys.readouterr().out


def test_one_commune_computed_against_paid(capsys):
    assert lancer_dotations(["formule", "commune=Angers"]) == 0
    dit = capsys.readouterr().out
    assert "29 510 360    29 510 360" in dit and "750 653       750 653" in dit
