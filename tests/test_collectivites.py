"""Communes together: seats, consultations, the money that follows, and the prefecture that reads their acts."""

import copy
from datetime import date
from types import SimpleNamespace

import pytest

from modules.collectivites.exemple import (
    BUREAU,
    MEMBRES,
    PRESIDENCE,
    annee,
    avis,
    controle,
    deliberer,
    former,
    lancer_collectivites,
    voter,
)
from modules.collectivites.groupement import ACCEPTEE, CHARGES, EN_COURS, REFUSEE, TRANSFERT, Groupement, lire_regles_groupement
from modules.collectivites.legalite import CONFIRME, DEFERE, INCOMPLET, OBSERVE, RECU, RETIRE, alertes_budget
from modules.collectivites.sieges import Seuils, accord, repartir
from modules.reglement import Irregularite

REGLES = lire_regles_groupement("fr-communaute-de-communes")
DEPART, ANNEE = former(), annee()


def d(mois, jour=1, an=2026):
    return date(an, mois, jour)


@pytest.fixture
def depart():
    return copy.deepcopy(DEPART)


@pytest.fixture
def apres():
    return copy.deepcopy(ANNEE)


# --- Seats


def test_seats_give_the_total_of_the_published_example():
    habitants = {f"grande-{i}": 1000 - i for i in range(8)} | {f"petite-{i}": 199 - i % 3 for i in range(40)}
    sieges = repartir(REGLES.sieges, habitants)
    assert sum(sieges.values()) == 26 + 40 + 6 and min(sieges.values()) == 1


def test_no_commune_holds_more_than_half_nor_more_seats_than_councillors():
    assert repartir(REGLES.sieges, {"a": 3000, "b": 700, "c": 250}) == {"a": 9, "b": 7, "c": 2}
    sieges = repartir(REGLES.sieges, {"a": 1500, "b": 1400, "c": 100}, {"a": 4, "b": 15, "c": 7})
    assert sieges["a"] <= 4 and sieges["c"] >= 1 and sum(sieges.values()) < 16


@pytest.mark.parametrize("habitants, attendu", [(3499, 16), (3500, 18), (1_000_000, 100), (1_000_001, 130)])
def test_the_table_is_read_at_its_edges(habitants, attendu):
    assert REGLES.sieges.de_reference(habitants) == attendu


def test_enough_communes_means_both_their_number_and_their_inhabitants():
    regles = REGLES.consultations[TRANSFERT]
    habitants = {"a": 480, "b": 300, "c": 150}
    dit = lambda *pour: accord(regles.majorites, habitants, pour, regles.accord_plus_peuplee)
    assert dit("a", "c") and dit("a", "b") and not dit("a")
    assert not dit("b", "c")  # the largest holds over a quarter and says no
    assert not accord([Seuils("2/3", "1/2", True)], {"a": 100, "b": 50, "c": 50}, ["b", "c"])  # half is not more than half
    assert accord([Seuils("2/3", "1/2")], {"a": 100, "b": 50, "c": 50}, ["b", "c"])


# --- Consultations


def test_delegates_match_the_seats_and_sit_for_one_commune(depart):
    _, g = depart
    with pytest.raises(Irregularite, match="siège"):
        g.designer(d(4, 25), "clairiere", ["x"], PRESIDENCE)
    with pytest.raises(Irregularite, match="autre commune"):
        g.designer(d(4, 25), "clairiere", ["x", "aubepine/elu-01"], PRESIDENCE)


def test_silence_agrees_to_a_transfer_once_time_is_over_and_not_before(depart):
    _, g = depart
    n = voter(g, d(5, 4), d(5, 12), TRANSFERT, "piscine")
    assert g.issue(n, d(8, 12)) == EN_COURS and g.issue(n, d(8, 13)) == ACCEPTEE
    with pytest.raises(Irregularite, match="en cours"):
        g.appliquer(d(6, 1), n, PRESIDENCE, "Arrêté")
    with pytest.raises(Irregularite, match="arrêté"):
        g.appliquer(d(8, 20), n, PRESIDENCE)


def test_the_largest_commune_can_stop_a_transfer_and_silence_does_not_approve_charges(depart):
    communes, g = depart
    n = voter(g, d(5, 4), d(5, 12), TRANSFERT, "piscine")
    (acte,) = deliberer(communes["aubepine"], d(6, 5), d(6, 12), [avis("Transfert", "Non.")])
    g.repondre(d(6, 12), n, "aubepine", communes["aubepine"].actes, acte, False, PRESIDENCE)
    assert g.issue(n, d(6, 12)) == REFUSEE
    m = voter(g, d(6, 15), d(6, 23), CHARGES, "voirie", dict.fromkeys(MEMBRES, 0))
    assert g.issue(m, d(9, 23)) == EN_COURS and g.issue(m, d(9, 24)) == REFUSEE


def test_an_answer_is_a_binding_act_of_the_commune_s_own_register(depart):
    communes, g = depart
    n = voter(g, d(5, 4), d(5, 12), TRANSFERT, "piscine")
    (acte,) = deliberer(communes["bruyere"], d(6, 5), d(6, 12), [avis("Transfert", "Oui.")])
    registre = communes["bruyere"].actes
    with pytest.raises(Irregularite, match="pas celui"):
        g.repondre(d(6, 12), n, "aubepine", registre, acte, True, PRESIDENCE)
    with pytest.raises(Irregularite, match="exécutoire"):
        g.repondre(d(6, 12), n, "bruyere", registre, "DEL-2026-099", True, PRESIDENCE)
    faux = copy.deepcopy(registre)
    faux.entrees[0]["contenu"]["objet"] = "Autre"
    with pytest.raises(Irregularite, match="modifié"):
        g.repondre(d(6, 12), n, "bruyere", faux, acte, True, PRESIDENCE)
    g.repondre(d(6, 12), n, "bruyere", registre, acte, True, PRESIDENCE)
    with pytest.raises(Irregularite, match="déjà répondu"):
        g.repondre(d(6, 13), n, "bruyere", registre, acte, True, PRESIDENCE)


def test_the_register_refuses_figures_that_were_not_the_ones_voted(depart):
    _, g = depart
    montants = {"aubepine": 1, "bruyere": 2, "clairiere": 3}
    s = g.ouvrir_seance(d(5, 12), d(5, 4), {"p": g.texte(CHARGES, "piscine", montants)}, g.conseil()[0])
    s.arriver(*g.conseil())
    s.voter("p", dict.fromkeys(g.conseil(), "pour"))
    with pytest.raises(Irregularite, match="pas celui qui a été voté"):
        g.consulter(d(5, 12), CHARGES, "piscine", s.lever(), "p", "Camille", PRESIDENCE, montants | {"aubepine": 9})


def test_the_compensation_falls_by_the_charges_and_can_turn_round(apres):
    _, g, _, dits = apres
    assert dits == {"au 22/06": EN_COURS, "au 13/08": ACCEPTEE}
    assert g.etat.competences == {"piscine": d(9, 1)}
    assert g.compensations() == {"aubepine": 38000, "bruyere": -3000, "clairiere": 1000}
    assert g.a_faire(d(10, 1)) == [] and g.verifier() == []


def test_a_grouping_is_read_back_from_its_file(apres, tmp_path):
    _, g, _, _ = apres
    g.ecrire(tmp_path / "g.json")
    relu = Groupement(REGLES, g.institution)
    relu.relire(tmp_path / "g.json")
    assert relu.compensations() == g.compensations() and relu.etat == g.etat


# --- The prefecture


def club(p, institution):
    return next(k for k, x in p.dossiers.items() if x.institution == institution and "club" in x.objet)


def test_time_runs_from_reception_stops_for_a_document_and_restarts_once_after_observations(apres):
    _, _, p, _ = apres
    k = club(p, "fr/aubepine")
    assert p.limite(k, d(10, 6)) == d(12, 7)  # received 5 October; two clear months end on Sunday the 6th
    p.demander_pieces(d(10, 6), k, "Procès-verbal", BUREAU)
    assert p.etat(k, d(10, 6)) == INCOMPLET and p.limite(k, d(10, 6)) is None
    p.completer(d(10, 20), k, BUREAU)
    assert p.limite(k, d(10, 20)) == d(12, 21)
    assert p.observer(d(11, 2), k, "Illégal", BUREAU) == d(1, 2, 2027)
    assert p.etat(k, d(1, 2, 2027)) == OBSERVE and p.etat(k, d(1, 3, 2027)) == RECU
    assert p.limite(k, d(1, 3, 2027)) == d(3, 3, 2027)
    with pytest.raises(Irregularite, match="qu'une fois"):
        p.observer(d(1, 4, 2027), k, "Encore", BUREAU)
    with pytest.raises(Irregularite, match="délai a pris fin"):
        p.deferer(d(3, 4, 2027), k, "Illégal", BUREAU)


def test_the_authority_withdraws_and_the_court_cancels_never_the_prefecture(apres):
    communes, _, p, _ = apres
    controle(communes, p)
    a, b = club(p, "fr/aubepine"), club(p, "fr/bruyere")
    assert p.dossiers[a].etat == RETIRE and p.dossiers[b].etat == DEFERE
    assert communes["bruyere"].actes.en_vigueur_le(p.dossiers[b].numero) is not None  # still in force until judged
    p.noter_jugement(d(12, 30), b, False, "Jugement inventé", BUREAU)
    assert p.dossiers[b].etat == CONFIRME and p.bilan(d(12, 31))["hors délai"] == 8 and p.verifier() == []


def test_only_acts_that_were_sent_come_in_and_only_once(apres):
    communes, _, p, _ = apres
    c = communes["clairiere"]
    assert p.relever(d(10, 6), c.actes, BUREAU) == []
    c.decider(d(10, 7), "Arrêté de voirie", ["Rue fermée."], c.maire(d(10, 7)))
    numero = list(c.actes.actes())[-1]
    with pytest.raises(Irregularite, match="pas été transmis"):
        p.recevoir(d(10, 7), c.actes, numero, BUREAU)


def test_a_budget_not_voted_in_time_shows_and_one_sent_in_time_does_not(apres):
    communes, _, p, _ = apres
    dit = {k: alertes_budget(p.regles, c.comptes, c.actes, 2026, 400, d(10, 6)) for k, c in communes.items()}
    assert dit == {"aubepine": [], "bruyere": [], "clairiere": ["Budget 2026 non voté au 30/04/2026"]}
    a, tard = communes["aubepine"], copy.deepcopy(communes["aubepine"].actes)
    tard.entrees = [e for e in tard.entrees if e["genre"] != "formalité"]
    assert alertes_budget(p.regles, a.comptes, tard, 2026, 400, d(10, 6)) == ["Budget 2026 non transmis au 15/05/2026"]
    assert alertes_budget(p.regles, communes["clairiere"].comptes, communes["clairiere"].actes, 2026, 400, d(4, 30)) == []
    assert (p.regles.budget.seuil(19_999), p.regles.budget.seuil(20_000)) == (
        p.regles.budget.deficit[0][1],
        p.regles.budget.deficit_au_dela,
    )


def test_accounts_closed_with_a_large_deficit_show_and_the_threshold_falls_with_size(apres):
    communes, _, p, _ = apres
    regles = communes["aubepine"].comptes.regles
    assert regles.sections[next(iter(regles.sections))].nom.casefold().startswith("fonctionnement")
    chapitre = next(k for k, v in regles.chapitres.items() if v.section == next(iter(regles.sections)))
    x = SimpleNamespace(limite_vote=None, vote=None, clos=d(3, 1, 2027), execute={("recette", chapitre, "x"): 1000})
    for deficit, habitants, vu in ((99, 400, 0), (100, 400, 1), (50, 20_000, 1), (49, 20_000, 0)):
        resultats = {"f": -deficit - 10, "i": 10}
        comptes = SimpleNamespace(regles=regles, exercice=lambda a: x, resultats_budget=lambda a, r=resultats: r)
        assert len(alertes_budget(p.regles, comptes, None, 2026, habitants, d(4, 1, 2027))) == vu


def test_the_example_runs(capsys):
    assert lancer_collectivites([]) == 0
    assert "Aubépine 8, Bruyère 6, Clairière 2" in capsys.readouterr().out
