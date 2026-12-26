"""Opening a business, being inspected, merging, protecting a name, and counting without telling on anyone."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from modules.dette_publique.scenarios import RACINE
from modules.entreprises.concurrence import Partie, limite, lire_concurrence, seuils_franchis
from modules.entreprises.exemple import DEBUT, RESTAURANT, creances, registre
from modules.entreprises.guichet import Formalite, au_plus_tot, lire_guichet, preparer
from modules.entreprises.inspection import AMENDE, AVERTISSEMENT, Controle, Sanction, lire_inspection
from modules.entreprises.propriete import Titre, lire_propriete
from modules.entreprises.statistique import Case, Secret, tableau
from modules.reglement import Calendrier, Delai, Irregularite
from modules.versements.creance import Creance, ReglesCreance, recettes

REGLES = RACINE / "regles" / "entreprises"
GUICHET = lire_guichet(REGLES / "fr-ouvrir.toml")
INSPECTION = lire_inspection(REGLES / "fr-inspection-du-travail.toml")
CONCURRENCE = lire_concurrence(REGLES / "fr-concentrations.toml")
PROPRIETE = lire_propriete(REGLES / "fr-propriete-industrielle.toml")


# --- Opening


def codes(**reponses):
    return {e.formalite.code: e for e in preparer(GUICHET, RESTAURANT | reponses, date(2027, 4, 1))}


def test_the_licence_is_declared_fifteen_days_ahead_and_after_the_training():
    etapes = codes()
    assert etapes["licence"].finir == date(2027, 3, 17)
    assert etapes["permis"].finir <= etapes["licence"].commencer
    assert etapes["annonce"].finir <= etapes["immatriculation"].commencer
    assert "acre" not in etapes


def test_answers_choose_the_formalities():
    assert set(codes(forme="micro-entreprise", alcool="aucun", aide_creation=True)) == {"declaration", "acre"}
    assert codes(forme="micro-entreprise", aide_creation=True)["acre"].finir == date(2027, 5, 31)
    assert set(codes(sur_place=False)) >= {"licence_a_emporter"} and "permis" not in codes(sur_place=False)


@pytest.mark.parametrize("interdit", [{"alcool": "plus de 18 degrés", "repas": False}, {"majeur": False}])
def test_what_the_law_forbids_is_said_at_once(interdit):
    with pytest.raises(Irregularite):
        codes(**interdit)


def test_the_first_day_one_can_open():
    ouverture = au_plus_tot(GUICHET, RESTAURANT, DEBUT)
    assert min(e.commencer for e in preparer(GUICHET, RESTAURANT, ouverture)) == DEBUT
    veille = preparer(GUICHET, RESTAURANT, ouverture - timedelta(days=1))
    assert min(e.commencer for e in veille) < DEBUT
    simple = {"forme": "micro-entreprise", "alcool": "aucun", "aide_creation": True}
    assert au_plus_tot(GUICHET, RESTAURANT | simple, DEBUT) == DEBUT + timedelta(days=15)


def test_a_formality_cannot_wait_for_a_later_one():
    f = Formalite("a", "A", "x", "s", {}, demande=("b",))
    with pytest.raises(ValueError, match="before it"):
        replace(GUICHET, formalites=(f, Formalite("b", "B", "x", "s", {})))


# --- Inspection


def controle(anterieures=(), commis=date(2027, 5, 3)):
    return Controle(INSPECTION, "Le Tilleul", "repos", 3, commis, commis, "agent-4", anterieures)


def test_the_ceiling_rises_after_a_like_breach():
    assert controle().plafond == 12000
    amende, avertissement = (Sanction(g, "repos", date(2026, 5, 3)) for g in (AMENDE, AVERTISSEMENT))
    assert controle([amende]).plafond == 24000
    assert controle([avertissement]).plafond == 18000
    assert controle([amende], commis=date(2028, 5, 4)).plafond == 12000
    assert controle([replace(amende, manquement="salaire minimum")]).plafond == 12000


def test_the_business_answers_before_anyone_decides():
    c = controle()
    with pytest.raises(Irregularite, match="d'abord"):
        c.decider(date(2027, 6, 1), 100, "x", "direction")
    assert c.envisager(date(2027, 6, 1), 3000) == date(2027, 7, 1)
    with pytest.raises(Irregularite, match="peut répondre"):
        c.decider(date(2027, 7, 1), 3000, "x", "direction")
    with pytest.raises(Irregularite, match="autre personne"):
        c.decider(date(2027, 7, 2), 3000, "x", "agent-4")
    with pytest.raises(Irregularite, match="annoncée"):
        c.decider(date(2027, 7, 2), 3001, "x", "direction")
    assert c.decider(date(2027, 7, 2), 0, "Corrigé depuis", "direction").genre == AVERTISSEMENT


def test_an_old_breach_is_not_sanctioned():
    c = controle()
    c.envisager(date(2029, 4, 20), 100)
    with pytest.raises(Irregularite, match="ne peut plus"):
        c.decider(date(2029, 5, 21), 100, "x", "direction")
    with pytest.raises(Irregularite, match="dépasse pas"):
        controle().envisager(date(2027, 6, 1), 12001)


# --- What is owed


def creance(suspensif=True):
    delai = Delai(mois=1)
    return Creance(ReglesCreance("etat", "S11", "D75", delai, delai, suspensif), "Amende", 100, date(2027, 1, 10))


def test_contesting_stops_the_time_to_pay_only_where_the_law_says_so():
    for suspensif in (True, False):
        c = creance(suspensif)
        assert not c.en_retard(date(2027, 2, 10)) and c.en_retard(date(2027, 2, 11))
        c.contester(date(2027, 2, 1), "x")
        assert c.en_retard(date(2027, 3, 1)) is not suspensif
        c.repondre(date(2027, 3, 5), 0, "Fondée", "tribunal")
        assert c.en_retard(date(2027, 3, 20)) is not suspensif
    with pytest.raises(Irregularite, match="pris fin"):
        creance().contester(date(2027, 2, 11), "x")


def test_what_was_paid_and_not_owed_is_given_back():
    c = creance()
    c.payer(date(2027, 1, 20), 100)
    c.contester(date(2027, 2, 1), "x")
    c.repondre(date(2027, 3, 1), 60, "Trop élevée", "tribunal")
    assert c.restituer(date(2027, 3, 2)) == 60 and c.reste == 0
    (x,) = recettes([c])
    assert (x.de, x.vers, round(x.montant * 1e6)) == ("S11", "etat", 40)
    with pytest.raises(Irregularite):
        c.payer(date(2027, 3, 3), 1)


def test_fees_and_fines_reach_the_right_institution():
    lignes = {x.vers: x for x in recettes(creances())}
    assert round(lignes["inpi"].montant * 1e6) == 230 and lignes["inpi"].operation == "P131"
    assert round(lignes["etat"].montant * 1e6) == 1500 and lignes["etat"].operation == "D75"


# --- Mergers


@pytest.mark.parametrize(
    "jour, mondial, national, attendu",
    [
        (date(2026, 8, 31), 100e6, 60e6, True),
        (date(2026, 9, 1), 100e6, 60e6, False),
        (date(2026, 9, 1), 130e6, 81e6, True),
        (date(2026, 9, 1), 125e6, 81e6, False),  # the threshold must be exceeded, not reached
    ],
)
def test_the_thresholds_changed_in_september_2026(jour, mondial, national, attendu):
    parties = [Partie("A", mondial, national), Partie("B", mondial, national)]
    assert bool(seuils_franchis(CONCURRENCE, jour, parties)) is attendu


def test_retail_has_its_own_thresholds():
    parties = [Partie("A", 60e6, 30e6, 25e6), Partie("B", 60e6, 30e6, 25e6)]
    assert seuils_franchis(CONCURRENCE, date(2027, 1, 1), parties) == ["Commerce de détail"]
    assert not seuils_franchis(CONCURRENCE, date(2027, 1, 1), [parties[0], replace(parties[1], detail=0)])


def test_working_days_skip_weekends_and_holidays():
    assert limite(CONCURRENCE, date(2027, 1, 4)) == date(2027, 2, 8)
    ferie = Calendrier(feries=frozenset({date(2027, 1, 5)}))
    assert limite(CONCURRENCE, date(2027, 1, 4), calendrier=ferie) == date(2027, 2, 9)
    assert limite(CONCURRENCE, date(2027, 1, 4), 2) > limite(CONCURRENCE, date(2027, 1, 4))


# --- Trademarks and patents


def test_a_trademark_lasts_ten_years_and_renews():
    t = Titre(PROPRIETE, "marque", date(2027, 2, 1), unites=3)
    assert t.a_payer(renouvellements=1) == [(date(2027, 2, 1), "Dépôt", 270), (date(2037, 2, 1), "Renouvellement 1", 370)]
    assert t.protege_jusquau(1) == date(2047, 2, 1)


def test_a_patent_costs_more_each_year_and_does_not_renew():
    entier, reduit = (Titre(PROPRIETE, "brevet", date(2027, 2, 1), reduit=r) for r in (False, True))
    assert len(entier.regle.annuites) == 19
    lignes = entier.a_payer()
    assert lignes[2] == (date(2028, 2, 1), "2e année", 38) and lignes[-1] == (date(2046, 2, 1), "20e année", 800)
    assert sum(m for *_, m in reduit.a_payer()) < sum(m for *_, m in lignes)
    with pytest.raises(Irregularite, match="ne se renouvelle pas"):
        entier.a_payer(renouvellements=1)
    with pytest.raises(Irregularite, match="seul"):
        Titre(PROPRIETE, "brevet", date(2027, 2, 1), unites=2)


# --- Statistics


def test_a_lone_business_is_hidden_and_cannot_be_found_by_subtraction():
    fiches = registre().fiches("entreprises", DEBUT).values()
    cases, total = tableau(((f["activite"], f["ventes"]) for f in fiches), Secret())
    assert cases["imprimerie"] is None and cases["menuiserie"] is None  # hidden with it, or the total would tell
    assert cases["restaurant"] == Case(4, 1_350_000) and total == Case(8, 2_460_000)


def test_one_that_weighs_almost_everything_is_hidden():
    secret = Secret()
    assert not secret.protege([85, 10, 5]) and secret.protege([84, 10, 6])
    cases, total = tableau([("a", 1), ("a", 1)], secret)
    assert cases == {"a": None} and total is None
