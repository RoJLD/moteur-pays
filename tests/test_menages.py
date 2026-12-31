"""Forty groups of households: they add up to the published totals, and a reform's amounts are found again in them."""

import pytest

from modules.circuit.calage import lire_comportements
from modules.circuit.economie import lire_economie
from modules.circuit.modele import simuler
from modules.menages.commande import lancer_menages
from modules.menages.controles import controler
from modules.menages.effets import Part, apres_reactions, au_depart, perdants, pib, resumer
from modules.menages.population import AGES, ajuster, construire
from packs.menages import QUINTILES, TYPES, charger

POP, MARGES = construire("fr"), charger("fr")


def moyenne(quintile, mesure):
    groupes = [g for g in POP.groupes if g.quintile == quintile]
    return sum(mesure(g) for g in groupes) / sum(g.unites for g in groupes)


def points(effets, quoi="argent"):
    return 100 * sum(getattr(e, quoi) for e in effets) / pib(POP)


def test_two_totals_are_reconciled():
    x = ajuster({(q, t): 1.0 for q in "ab" for t in "cd"}, {"a": 30.0, "b": 70.0}, {"c": 40.0, "d": 60.0})
    assert x["a", "c"] == pytest.approx(12) and x["b", "d"] == pytest.approx(42)


def test_every_group_exists_and_has_households():
    assert len(POP.groupes) == len(QUINTILES) * len(TYPES)
    assert all(g.menages > 0 and g.unites >= g.menages and g.revenu > 0 for g in POP.groupes)


def test_published_totals_are_found_again():
    assert controler("fr")[0].etat == "ok"
    for q, total in MARGES.quintile["B6G"].items():
        assert sum(g.revenu for g in POP.groupes if g.quintile == q) == pytest.approx(total, abs=1)
        assert sum(g.unites for g in POP.groupes if g.quintile == q) == pytest.approx(MARGES.unites[q])


def test_a_family_is_richer_in_a_richer_fifth():
    for t in TYPES:
        revenus = [g.revenu / g.unites for g in POP.groupes if g.type == t]
        assert revenus == sorted(revenus)


def test_retired_people_live_on_benefits():
    for g in POP.groupes:
        if g.type in AGES:
            assert g.montants["D62"] > 4 * g.montants["D1"]


def test_the_comparison_with_insee_shows_its_gap():
    lignes = controler("fr")[1].lignes
    assert [x.etat for x in lignes].count("echec") == 1
    assert next(x for x in lignes if x.etat == "echec").objet == "Part des impôts directs, les 20 % les plus aisés"


@pytest.mark.parametrize("mesure", ["prestations", "impot_menages", "tva"])
def test_households_receive_exactly_what_the_measure_costs(mesure):
    assert points(au_depart(POP, [Part(mesure, 1.0)])) == pytest.approx(1)


@pytest.mark.parametrize("cle", ["actuelle", "uniforme", "modestes", "aises", "revenu", "retraites", "patrimoine"])
def test_the_share_moves_money_without_creating_any(cle):
    assert points(au_depart(POP, [Part("prestations", 0.5, cle)])) == pytest.approx(0.5)


def test_a_tax_that_spares_wages_acts_like_a_benefit():
    assert [Part("impot_menages", 1.0, c).circuit for c in ("actuelle", "aises", "patrimoine", "retraites")] == [
        "impot_menages", "impot_menages", "prestations", "prestations",
    ]  # fmt: skip


def test_what_goes_to_firms_reaches_no_household_on_day_one():
    assert all(e.argent == 0 for e in au_depart(POP, [Part("cotisations_employeurs", 1.0), Part("impot_societes", 1.0)]))


def test_public_services_are_counted_apart_from_money():
    effets = au_depart(POP, [Part("fonctionnement", 1.0)])
    assert points(effets) == 0 and points(effets, "services") == pytest.approx(1)


def test_a_flat_amount_weighs_more_at_the_bottom_and_vat_too():
    for part in (Part("prestations", 1.0, "uniforme"), Part("tva", 1.0)):
        parts = [x for _, x in resumer(au_depart(POP, [part]), "quintile").values()]
        assert parts == sorted(parts, reverse=True)


def test_income_tax_weighs_more_at_the_top():
    parts = [x for _, x in resumer(au_depart(POP, [Part("impot_menages", 1.0)]), "quintile").values()]
    assert parts == sorted(parts)


@pytest.mark.parametrize("mesures", [{"tva": -1.0}, {"prestations": 1.0}, {"cotisations_employeurs": 1.0}])
def test_after_reactions_groups_share_exactly_what_the_circuit_gives_households(mesures):
    eco = lire_economie("fr")
    etat = simuler(eco, lire_comportements(), {k: (v,) for k, v in mesures.items()}, 5)[-1]
    achats = ("consommation", "logements neufs")
    revenu = sum(x if vers == "S1M" else -x for de, vers, quoi, x in etat.flux if "S1M" in (de, vers) and quoi not in achats)
    attendu = revenu - eco.uses["menages"] * etat.prix_consommation
    assert points(apres_reactions(POP, eco, etat, [Part(k, v) for k, v in mesures.items()])) == pytest.approx(attendu)


def test_winners_and_losers_never_exceed_everyone():
    gagne, perd = perdants(au_depart(POP, [Part("tva", -0.5), Part("prestations", 0.5, "modestes")]))
    assert gagne > 0 and perd > 0 and gagne + perd <= 100.0001


def test_a_share_that_makes_no_sense_is_refused():
    with pytest.raises(ValueError, match="cannot be chosen"):
        Part("tva", 1.0, "modestes")
    with pytest.raises(ValueError, match="unknown share"):
        Part("prestations", 1.0, "mes_amis")
    with pytest.raises(ValueError, match="only for fr"):
        charger("jp")


def test_the_command_answers_in_french(capsys):
    assert lancer_menages([]) == 0
    assert "Parent seul avec enfants" in capsys.readouterr().out
    assert lancer_menages(["tva=-0,5", "prestations:modestes=0.5"]) == 0
    assert "Perdent le plus" in capsys.readouterr().out
    assert lancer_menages(["tva:modestes=1"]) == 2
    assert lancer_menages(["bidule"]) == 2
