from dataclasses import replace
from pathlib import Path

import pytest

from modules.aide_commerce.aide import bilan, est_un_pays, premiers_receveurs
from modules.aide_commerce.commande import lancer_aide_commerce
from modules.aide_commerce.controles import controler
from modules.aide_commerce.episodes import Episode, constater, episodes
from modules.aide_commerce.mesures import Mesure, achats, choc, lire_mesure, reactions, suites, variantes, ventes
from modules.equilibre.modele import lire_choix
from packs.aide_commerce.donnees import BIENS, DONATEURS

ESSAIS = Path(__file__).parents[1] / "scenarios" / "commerce"
VIDE = Mesure("vide", "aucune", "fr", ("USA",), 2024)


def test_aid_is_what_the_oecd_publishes():
    b = bilan("fr", 2025)
    # Wide enough for the OECD's usual revisions, which the automatic refresh brings in.
    assert b.total == pytest.approx(12828, rel=0.05) and b.part_revenu == pytest.approx(0.42, abs=0.03)
    assert b.total + b.manque(0.7) == pytest.approx(0.007 * b.revenu)
    assert bilan("de", 2017).part_revenu == pytest.approx(0.667, abs=0.03)  # net payments before 2018


@pytest.mark.parametrize("pays", DONATEURS)
def test_recipients_are_countries(pays):
    lus = premiers_receveurs(pays, 2024)
    assert len(lus) == 10 and lus == sorted(lus, key=lambda r: -r.aide)
    assert not {r.code for r in lus} & {"LDC", "ACP"} and not est_un_pays("ALLR")


def test_nothing_changes_nothing():
    a, v = achats(VIDE), ventes(VIDE)
    assert v.variation == 0 and a.surcout == pytest.approx(0, abs=1e-6)
    s = suites(VIDE)
    assert s.activite == 0 and s.ensuite.pib == pytest.approx(1, abs=1e-6)


def test_a_partner_that_sells_little_is_cheap_to_replace():
    """Mix of suppliers: dropping a share s costs (1 - s) ** (1 / (1 - elasticity))."""
    a = achats(replace(VIDE, achats_interdits={"BZ": 1.0}))
    assert a.prix["BZ"] == pytest.approx(1 / (1 - a.part["BZ"]) - 1)  # elasticity of 2
    assert a.droits["BZ"] == 0 and a.prix["CL"] == pytest.approx(0)


def test_a_tariff_costs_more_than_it_brings():
    a = achats(replace(VIDE, droits_chez_nous={"CL": (0.0, 0.2)}))
    assert 0 < a.prix["CL"] < 0.2 * a.part["CL"]
    assert 0 < a.droits["CL"] < a.prix["CL"] and a.etranger["CL"] > 0


def test_lifting_a_tariff_undoes_it():
    monte = achats(replace(VIDE, droits_chez_nous={"CL": (0.0, 0.2)}))
    baisse = achats(replace(VIDE, droits_chez_nous={"CL": (0.2, 0.0)}))
    assert baisse.prix["CL"] < 0 and baisse.droits["CL"] < 0 < monte.droits["CL"]
    v = ventes(replace(VIDE, droits_chez_eux={"CL": (0.2, 0.0)}))
    assert v.apres["CL"] == pytest.approx(v.avant["CL"] * 1.2 ** reactions()["ventes"].valeur)


def test_dearer_suppliers_do_not_help_our_exporters():
    c = lire_choix()
    k = choc(replace(VIDE, achats_interdits={"BZ": 1.0}), c)
    aide = (1 + k.prix_mondiaux["BZ"]) ** c.exportations
    assert (1 + k.demande_mondiale["BZ"]) * aide == pytest.approx(1)


@pytest.mark.parametrize("chemin", sorted(ESSAIS.glob("*.toml")), ids=lambda p: p.stem)
def test_every_measure_is_solved(chemin):
    m = lire_mesure(chemin)
    s = suites(m)
    assert abs(s.ensuite.solde) < 1e-4 and 0.95 < s.ensuite.pib < 1.05
    peu, beaucoup = variantes(m).values()
    assert abs(ventes(peu).variation) <= abs(ventes(beaucoup).variation)


@pytest.mark.parametrize(
    "faute",
    [
        {"partenaires": ()},
        {"partenaires": ("FRA",)},
        {"partenaires": ("USA", "USA")},
        {"partenaires": ("XXX",)},
        {"annee_commerce": 2020},
        {"pays": "zz"},
        {"ventes_interdites": {"KZ": 1.0}},
        {"ventes_interdites": {"CL": 1.5}},
        {"droits_chez_eux": {"CL": (0.0, -0.1)}},
        {"reactions": {"inconnue": 1.0}},
        {"achats_interdits": {"CL": 1.0}, "reactions": {"fournisseurs": 1.0}},
    ],
)
def test_a_wrong_measure_is_refused(faute):
    with pytest.raises(ValueError):
        replace(VIDE, **faute)


def test_a_file_that_tries_nothing_is_refused(tmp_path):
    f = tmp_path / "x.toml"
    f.write_text('nom="x"\nhypothese="y"\npays="fr"\npartenaires=["USA"]\nannee_commerce=2024\n', encoding="utf-8")
    with pytest.raises(ValueError, match="nothing to try"):
        lire_mesure(f)


def test_trade_with_russia_collapsed_and_neighbours_gained():
    c = constater(episodes()["russie"], "fr")
    assert c.ecart < -0.7 and 0 < c.detours < -c.perdu


def test_an_episode_must_lie_between_its_years():
    e = episodes()["russie"]
    with pytest.raises(ValueError):
        Episode(e.nom, e.date, "RUS", 2023, 2025, "baisse", "")


def test_checks_say_what_is_found_and_what_is_not():
    tous = controler()
    assert all(c.tenu for c in tous if c.nature == "source")
    calculs = [c for c in tous if c.nature == "calcul"]
    # The README quotes 6 of 14: if revised trade figures change it, say so there.
    assert len(calculs) == 14 and 5 <= sum(c.tenu for c in calculs) < 14


@pytest.mark.parametrize(
    "options",
    [[], ["jp", "annee=2015"], ["partenaire=RUS"], ["embargo=RUS+KAZ", "annee=2021"], ["droits=USA:15", "riposte=20"],
     ["de", "embargo=RUS"], ["kr", "embargo=RUS"], ["episodes"], ["controles"], [str(ESSAIS / "mercosur.toml")]],
)  # fmt: skip
def test_the_command_answers(options, capsys):
    assert lancer_aide_commerce(options) == 0
    assert "nan" not in capsys.readouterr().out


@pytest.mark.parametrize("options", [["br"], ["embargo=ZZZ"], ["riposte=5"], ["annee=1900"], ["rien"], ["droits=USA:x"]])
def test_the_command_refuses(options):
    assert lancer_aide_commerce(options) == 1


def test_goods_have_a_name():
    from socle.branches import BRANCHES

    assert set(BIENS) <= set(BRANCHES)
