"""From a granted request to the money: payments, late news, overpayments and the budget line they land on."""

import tomllib
from dataclasses import replace
from datetime import date

import pytest

from modules.demarches.dossier import ACCORD, Dossier, lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite
from modules.versements.exemple import VERSEMENTS, derouler, foyer, ouvrir
from modules.versements.suivi import Suivi, ajouter, flux, lire_versement
from tests.test_droits_sociaux import chomeur, locataire

DEMANDE, DECISION = date(2026, 10, 5), date(2026, 10, 20)


def le(annee, mois, jour=5):
    return date(annee, mois, jour)


def prime(salaire=1900):
    return ouvrir("fr-prime-activite", foyer(salaire), DEMANDE, DECISION)


def avec_trop_percu():
    """Paid October and November; the raise of November is told on 10 December."""
    s = prime()
    s.payer(le(2026, 11))
    s.payer(le(2026, 12))
    s.declarer(le(2026, 12, 10), foyer(2300), depuis=le(2026, 11))
    return s, s.evenements[-1]["montant"]


def test_a_month_is_paid_once_and_on_its_day():
    s = prime()
    assert s.payer(le(2026, 11, 4)) == []
    (v,) = s.payer(le(2026, 11, 5))
    assert v["net"] == s.du(le(2026, 10, 1)) == s.decision["montant"]
    assert s.payer(le(2026, 11, 6)) == []


def test_a_late_decision_pays_the_months_it_owes():
    s = ouvrir("fr-prime-activite", foyer(1900), DEMANDE, date(2026, 12, 20))
    assert [next(iter(v["mois"])) for v in s.payer(le(2026, 12, 20))] == [le(2026, 10, 1), le(2026, 11, 1)]


def test_nothing_is_paid_without_a_grant():
    regles = lire_versement(VERSEMENTS / "fr-prime-activite.toml")
    dossier = Dossier(lire_demarche(RACINE / "regles/demarches/fr-prime-activite.toml"), "fr/caisse", "personne inventée")
    dossier.deposer(DEMANDE, foyer(1900), ["identite"])
    with pytest.raises(Irregularite, match="décision d'accord"):
        Suivi(regles, dossier)


def test_payments_wait_for_a_new_declaration_then_catch_up():
    s = prime()
    for i in range(4):
        s.payer(ajouter(le(2026, 11, 1), i).replace(day=5))
    assert s.attendue(le(2027, 2)) == le(2027, 1, 1)
    assert len(s._tous("versement")) == 3
    s.declarer(le(2027, 2, 6), foyer(1900), depuis=le(2027, 1))
    assert s.attendue(le(2027, 2, 6)) is None
    assert len(s.payer(le(2027, 2, 6))) == 1


def test_a_late_raise_becomes_an_overpayment_held_back_after_the_delay():
    s, trop = avec_trop_percu()
    assert trop == round(s.decision["montant"] - s.du(le(2026, 11, 1)), 2) > 0
    (v,) = s.payer(le(2027, 1))
    assert v["retenues"] == {"TP-1": trop} and s.reste("TP-1") == 0
    s, trop = avec_trop_percu()
    s.regles = replace(s.regles, avant_retenue={"jours": 60})
    assert s.payer(le(2027, 1))[0]["retenues"] == {}


def test_a_late_fall_in_wages_is_paid_on_top():
    s = prime()
    s.payer(le(2026, 11))
    e = s.declarer(le(2026, 11, 20), foyer(1700), depuis=le(2026, 10))
    assert e["genre"] == "rappel" and e["net"] == round(s.du(le(2026, 10, 1)) - s.decision["montant"], 2) > 0
    assert s.declarer(le(2026, 11, 21), foyer(1700), depuis=le(2026, 10)) is None


def test_the_time_limit_protects_old_months():
    s = prime()
    s.regles = replace(s.regles, prescription={"mois": 1})
    s.payer(le(2026, 11))
    s.payer(le(2026, 12))
    e = s.declarer(le(2026, 12, 10), foyer(2300), depuis=le(2026, 10))
    assert list(e["mois"]) == [le(2026, 11, 1)]


def test_contesting_stops_the_deductions_until_the_answer():
    s, trop = avec_trop_percu()
    s.contester(le(2026, 12, 15), "TP-1", "La hausse date de décembre")
    with pytest.raises(Irregularite, match="déjà contesté"):
        s.contester(le(2026, 12, 15), "TP-1", "encore")
    assert s.payer(le(2027, 1))[0]["retenues"] == {}
    s.repondre(le(2027, 1, 20), "TP-1", 20, "Une partie n'était pas due", "Une agente")
    assert s.payer(le(2027, 2))[0]["retenues"] == {"TP-1": round(trop - 20, 2)}


def test_waiving_giving_back_and_agreeing_on_a_monthly_amount():
    s, trop = avec_trop_percu()
    with pytest.raises(Irregularite, match="pourquoi"):
        s.remettre(le(2026, 12, 11), "TP-1", 10, " ", "Une agente")
    with pytest.raises(Irregularite, match="Il reste"):
        s.rembourser(le(2026, 12, 11), "TP-1", trop + 1)
    s.remettre(le(2026, 12, 11), "TP-1", 10, "Ressources trop faibles", "Une agente")
    s.rembourser(le(2026, 12, 12), "TP-1", 5)
    s.convenir(le(2026, 12, 13), 25, "Une agente")
    assert s.payer(le(2027, 1))[0]["retenues"] == {"TP-1": 25}
    assert s.reste("TP-1") == round(trop - 40, 2)


def test_the_end_of_the_right_reclaims_the_months_after_it():
    s = prime()
    s.payer(le(2026, 11))
    s.payer(le(2026, 12))
    e = s.arreter(le(2026, 12, 6), le(2026, 11), "Départ à l'étranger")
    assert e["montant"] == s.decision["montant"] and s.payer(le(2027, 6)) == []


def test_a_person_who_departs_from_the_calculation_is_followed_until_new_answers():
    regles = lire_versement(VERSEMENTS / "fr-prime-activite.toml")
    dossier = Dossier(lire_demarche(RACINE / "regles/demarches/fr-prime-activite.toml"), "fr/caisse", "personne inventée")
    dossier.deposer(DEMANDE, foyer(1900), ["identite"])
    dossier.decider(DECISION, ACCORD, "Erreur de la caisse reconnue", "Une agente", montant=500)
    s = Suivi(regles, dossier)
    assert s.payer(le(2026, 11))[0]["net"] == 500
    s.declarer(le(2026, 11, 10), foyer(1900), depuis=le(2026, 11))
    assert s.payer(le(2026, 12))[0]["net"] != 500


def test_unemployment_benefit_stops_when_its_days_run_out():
    reponses = chomeur(2000)
    s = ouvrir("fr-chomage", reponses, date(2026, 7, 1), date(2026, 7, 10), ("identite", "attestation"))
    s.regles = replace(s.regles, declaration=None)
    jours = [s._jours(ajouter(s.debut, i)) for i in range(40)]
    assert sum(jours) == 548 and jours[18] == 8 and jours[19] == 0
    plein, dernier = s.du(ajouter(s.debut, 17)), s.du(ajouter(s.debut, 18))
    assert dernier == pytest.approx(plein * 8 / 30, abs=0.01)
    assert s.du(ajouter(s.debut, 19)) == 0
    # Each month waits for the monthly declaration.
    s = ouvrir("fr-chomage", reponses, date(2026, 7, 1), date(2026, 7, 10), ("identite", "attestation"))
    assert len(s.payer(le(2026, 9))) == 1 and s.attendue(le(2026, 9)) == le(2026, 8, 1)


def test_a_pension_starts_on_the_day_asked_and_housing_aid_the_month_after():
    reponses = {"depart": date(2027, 2, 1), "naissance": date(1963, 2, 1), "salaire_moyen": 38400, "autres_pensions": 500}
    reponses |= {"trimestres_regime": 170, "trimestres_tous": 170}
    s = ouvrir("fr-retraite", reponses, date(2026, 10, 1), DECISION, ("identite", "releve"))
    assert s.payer(le(2027, 3, 8)) == [] and len(s.payer(le(2027, 3, 9))) == 1
    s = ouvrir("fr-aide-au-logement", locataire(500, 2, 9000), DEMANDE, DECISION, ("identite", "bail"))
    assert s.debut == le(2026, 11, 1) and s.payer(le(2026, 12))[0]["net"] > 0


def test_every_file_names_a_payer_the_country_pack_knows():
    codes = str(tomllib.loads((RACINE / "packs/fr/institutions.toml").read_text("utf-8")))
    codes += str(tomllib.loads((RACINE / "packs/fr/social/branches.toml").read_text("utf-8")))
    fichiers = sorted(VERSEMENTS.glob("*.toml"))
    assert len(fichiers) == 5
    for f in fichiers:
        r = lire_versement(f)
        assert f"'{r.payeur}'" in codes, f.name
        assert (RACINE / "regles/demarches" / f"{r.demarche}.toml").exists()


def test_the_ledger_receives_what_really_moved():
    s = derouler()
    entrees = flux([s, s])
    assert {(x.annee, x.de, x.vers, x.operation, x.programme) for x in entrees} == {
        (2026, "etat", "S1M", "D62", "304"),
        (2027, "etat", "S1M", "D62", "304"),
    }
    assert sum(x.montant for x in entrees) * 1e6 == pytest.approx(2 * sum(m for _, m in s.mouvements()))


def test_what_moved_plus_what_is_held_back_is_what_was_due():
    s = derouler()
    mois = [ajouter(s.debut, i) for i in range(8)]
    assert sum(m for _, m in s.mouvements()) == pytest.approx(sum(s.du(m) for m in mois))
