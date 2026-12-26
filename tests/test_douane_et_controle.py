"""Goods that enter, whom to check, and who checks the administration."""

from datetime import date

import pytest

from modules.dette_publique.scenarios import RACINE
from modules.fiscalite.commande import population
from modules.fiscalite.compte import Compte
from modules.fiscalite.controle import CONTROLES, auditer, bilan, choisir, lire_ciblage, mesurer
from modules.fiscalite.douane import (
    CADEAU,
    COMMERCE,
    DISTANCE,
    DOUANE,
    Importation,
    Marchandise,
    echeances,
    flux,
    liquider,
    lire_douane,
    pour_la_tva,
)
from modules.fiscalite.impots import IMPOTS, lire_impot
from modules.reglement import Irregularite
from socle.grand_livre import Jeu
from socle.institutions import lire_institutions

FRANCE = lire_douane(DOUANE / "fr.toml")
HIVER = date(2026, 12, 1)


def entrer(*marchandises, jour=HIVER, genre=COMMERCE, **autres):
    return liquider(FRANCE, Importation(jour, genre, tuple(Marchandise(p, "?", v, **k) for p, v, k in marchandises), **autres))


def test_duty_is_taken_on_the_price_with_its_carriage_to_the_border_and_vat_on_the_whole():
    x = entrer(("610910", 1000, {}), transport_avant=100, transport_apres=50)
    assert (x.valeur, x.droits) == (1100, 132)
    assert x.base_tva == 1100 + 132 + 50 and x.tva == pytest.approx(0.2 * 1282)
    assert x.a_payer == pytest.approx(132 + 256.4)


def test_a_duty_by_the_piece_has_a_floor_and_a_ceiling():
    assert entrer(("910211", 200, {"quantite": 2})).droits == 1.6  # 4.5 % would be 9
    assert entrer(("910211", 200, {"quantite": 100})).droits == 30


def test_a_lower_rate_by_agreement_replaces_the_flat_duty_but_not_the_handling_fee():
    x = entrer(("610910", 100, {"taux_preference": 0.0}), genre=DISTANCE)
    assert x.droits == 0 and sum(x.forfaits.values()) == 2
    assert any("preuve d'origine" in v for v in x.a_verifier)


@pytest.mark.parametrize(
    ("jour", "droits", "taxes"),
    [(date(2026, 2, 28), 0, 0), (date(2026, 3, 1), 0, 2), (date(2026, 7, 1), 3, 0), (HIVER, 3, 2), (date(2028, 7, 1), 0, 2)],
)
def test_the_charges_on_a_small_parcel_follow_the_law_of_the_day(jour, droits, taxes):
    x = entrer(("610910", 100, {}), jour=jour, genre=DISTANCE)
    assert (x.droits, sum(x.forfaits.values())) == (droits, taxes)


def test_a_small_gift_owes_nothing():
    assert entrer(("610910", 45, {}), genre=CADEAU).a_payer == 0
    assert entrer(("610910", 46, {}), genre=CADEAU).a_payer > 0


def test_a_position_outside_the_extract_is_refused():
    with pytest.raises(Irregularite, match="999999"):
        entrer(("999999", 100, {}))


def test_a_firm_writes_import_vat_on_its_return_and_advances_nothing():
    x = entrer(("610910", 1000, {}), assujetti=True)
    assert x.a_payer == 120
    impot = lire_impot(IMPOTS / "fr-tva.toml")
    assert impot.calculer({"ventes_20": 5000} | pour_la_tva([x]), "2026-12").montant == 1000


def test_most_of_the_duties_go_to_the_union():
    ecritures = flux(FRANCE, 2026, [entrer(("610910", 1000, {}))], "S11", "etat", "ue")
    assert Jeu("essai", "essai", "execute", ecritures).erreurs(lire_institutions(RACINE / "packs/fr/institutions.toml")) == []
    assert sum(e.montant for e in ecritures if e.vers == "ue") == pytest.approx(90e-6)


def test_a_customs_debt_is_notified_within_three_years():
    assert echeances(FRANCE, HIVER, HIVER) == (date(2026, 12, 11), date(2029, 12, 1))
    with pytest.raises(Irregularite):
        echeances(FRANCE, HIVER, date(2029, 12, 2))


# --- Whom to check


CIBLAGE = lire_ciblage(CONTROLES / "exemple-tva.toml")


def test_every_chosen_return_says_why_and_anyone_can_draw_again():
    dossiers, _ = population()
    un, deux = (choisir(CIBLAGE, dict(ordre), 100, "graine", HIVER) for ordre in (dossiers.items(), reversed(dossiers.items())))
    assert un == deux and len({c.code for c in un}) == 100
    assert sum(c.au_hasard for c in un) == 25
    assert all(c.raisons for c in un if not c.au_hasard)
    assert choisir(CIBLAGE, dossiers, 100, "autre", HIVER) != un


def test_a_return_that_meets_no_criterion_is_only_ever_drawn():
    sages = {f"E{k}": {"ventes": 100, "achats": 50, "marge_du_metier": 0.5, "encaissements": 100} for k in range(40)}
    assert len(choisir(CIBLAGE, sages, 20, "graine", HIVER)) == 5


def test_the_random_part_tells_the_truth_about_everyone_and_the_chosen_part_does_not():
    dossiers, manque = population()
    vrai, dedans, trompeurs = sum(manque.values()), 0, 0
    for k in range(40):
        m = mesurer(choisir(CIBLAGE, dossiers, 400, f"graine {k}", HIVER), manque, len(dossiers))
        dedans += abs(m.manque - vrai) <= m.marge
        trompeurs += m.trompeur > 2 * vrai
    assert dedans >= 30  # 1.96 standard errors promise 95 %; 200 draws gave 86 %, since a few returns hide most of the money
    assert trompeurs == 40


def test_without_a_random_part_nothing_is_said_about_everyone():
    dossiers, manque = population()
    choix = [c for c in choisir(CIBLAGE, dossiers, 100, "graine", HIVER) if not c.au_hasard]
    with pytest.raises(Irregularite):
        mesurer(choix, manque, len(dossiers))


# --- Who checks the administration


def dossier(juge: str) -> Compte:
    c = Compte("inventé", {"tva": lire_impot(IMPOTS / "fr-tva.toml")})
    c.declarer(date(2026, 2, 20), "tva", "2026-01", {"ventes_20": 1000})
    c.payer(date(2026, 2, 20), "tva", "2026-01", 200)
    c.proposer(date(2026, 9, 1), "tva", "2026-01", {"ventes_20": 9000}, "Ventes omises", "Agente A")
    c.observer(date(2026, 9, 10), "R-1", "Non")
    c.repondre_observations(date(2026, 9, 20), "R-1", "Si", juge)
    c.recouvrer(date(2026, 10, 5), "R-1", "Comptable C")
    c.reclamer(date(2026, 11, 2), "C-2", 1600, "Toujours non")
    return c


def test_the_audit_sees_a_judge_who_was_a_party_and_an_answer_that_never_came():
    assert auditer([dossier("Agent B")], date(2027, 5, 2)) == []
    constats = auditer([dossier("Agente A")], date(2027, 5, 3))
    assert [c.gravite for c in constats] == ["erreur", "retard"]


def test_the_audit_warns_before_a_claim_is_lost():
    c = dossier("Agent B")
    c.decider(date(2026, 12, 1), "L-1", 0, "Tout est dû", "Conciliatrice D")
    fin = c.prescription("C-2")
    assert [x.gravite for x in auditer([c], date(2030, 9, 1))] == ["alerte"]
    assert fin == date(2030, 10, 5) and [x.gravite for x in auditer([c], date(2030, 10, 6))] == ["erreur"]


def test_the_balance_of_all_accounts_adds_up():
    b = bilan([dossier("Agent B"), dossier("Agente A")], date(2027, 5, 3))
    assert b["impôt demandé"] + b["majorations"] + b["intérêts"] == pytest.approx(b["payé"] + b["remis"] + b["reste dû"])
