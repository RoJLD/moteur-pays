"""Farm aid from the request to the balance, energy vouchers, bills and unpaid ones."""

from dataclasses import replace
from datetime import date
from fractions import Fraction

import pytest

from modules.agriculture.campagne import lire_campagne
from modules.agriculture.exemple import CAMPAGNE, FERME, ouvrir
from modules.demarches.commande import DEMARCHES
from modules.demarches.dossier import lire_demarche
from modules.demarches.droit import examiner
from modules.dette_publique.scenarios import RACINE
from modules.energie.exemple import REGLES, obtenir
from modules.energie.facture import facturer, lire_tarif
from modules.energie.impaye import COUPURE, REDUCTION, RIEN, calendrier, lire_impaye, permis
from modules.reglement import Irregularite
from modules.versements.flux import totaliser

PAC = lire_demarche(DEMARCHES / "fr-pac-surfaces.toml").droit
CHEQUE = lire_demarche(DEMARCHES / "fr-cheque-energie.toml").droit
LIMITE = date(2026, 5, 18)


def pac(**reponses):
    return examiner(PAC, FERME | {"ecoregime": 0, "haies": False} | reponses, LIMITE)


# --- Farming


def test_each_aid_has_its_own_limit():
    base = 65 * 127.7 * (1 - 0.0261820)
    assert pac().montant == pytest.approx(base + 52 * 48.5, abs=0.01)
    assert pac(associes=2).montant == pytest.approx(base + 70 * 48.5, abs=0.01)
    assert pac(jeune=True).montant == pytest.approx(pac().montant + 3700, abs=0.01)
    assert pac(droits=0, jeune=True).montant == 0
    assert pac(ecoregime=3, haies=True).montant == pytest.approx(pac().montant + 70 * 130, abs=0.01)
    assert not pac(actif=False).ouvert
    with pytest.raises(Irregularite):
        pac(ecoregime=4)


@pytest.mark.parametrize(
    "depot, perdu",
    [
        (date(2026, 5, 18), 0),
        (date(2026, 5, 19), 1),
        (date(2026, 5, 23), 4),  # a Saturday
        (date(2026, 5, 26), 5),  # Whit Monday does not count
        (date(2026, 6, 9), 15),
    ],
)
def test_a_late_request_loses_one_percent_each_working_day(depot, perdu):
    assert lire_campagne(CAMPAGNE).reduction(depot) == Fraction(perdu, 100)


def test_the_window_closes():
    c = lire_campagne(CAMPAGNE)
    for jour in (date(2026, 3, 31), date(2026, 6, 10)):
        with pytest.raises(Irregularite):
            c.reduction(jour)


def test_the_advance_then_the_balance():
    a = ouvrir(depot=LIMITE)
    assert a.payer(date(2026, 10, 15)) == []
    (avance,) = a.payer(date(2026, 10, 16))
    assert avance[2] == pytest.approx(0.7 * a.du, abs=0.01) and a.payer(date(2026, 10, 20)) == []
    a.payer(date(2026, 12, 15))
    assert a.verse == a.du == a.dossier.examiner().montant


def test_a_check_lowers_the_balance_or_asks_for_money_back():
    a = ouvrir()
    a.payer(date(2026, 10, 16))
    with pytest.raises(Irregularite, match="en trop"):
        a.reclamer(date(2026, 10, 17))
    a.controler(date(2026, 11, 20), {"hectares": 20}, "20 hectares mesurés", "Un contrôleur")
    assert a.payer(date(2026, 12, 15)) == []
    creance = a.reclamer(date(2026, 12, 20))
    assert creance.montant == round(a.verse - a.du, 2) > 0
    (x,) = totaliser(a.mouvements())
    assert (x.de, x.vers, x.operation) == ("asp", "S11", "D39")


# --- Energy


@pytest.mark.parametrize(
    "revenu, personnes, attendu",
    [(5699, 1, 194), (5700, 1, 146), (10999, 1, 48), (11000, 1, 0), (8549, 2, 240), (20000, 4, 76), (11900, 4, 277)],
)
def test_the_scale_of_the_voucher(revenu, personnes, attendu):
    droit = examiner(CHEQUE, {"revenu": revenu, "personnes": personnes, "contrat": True}, date(2026, 9, 1))
    assert droit.montant == attendu


def test_a_voucher_runs_out_and_pays_a_bill_once():
    tard = obtenir(decision=date(2026, 9, 20))
    assert tard.valable_jusquau == date(2028, 3, 31)
    tard.emis_le = date(2026, 8, 31)
    assert tard.valable_jusquau == date(2027, 3, 31)
    assert tard.regler(date(2026, 11, 5), 50) == 0
    assert tard.regler(date(2026, 12, 5), 500) == 500 - (tard.montant - 50)
    with pytest.raises(Irregularite, match="déjà utilisé"):
        tard.regler(date(2026, 12, 6), 10)
    (x,) = totaliser(tard.mouvements())
    assert round(x.montant * 1e6, 2) == tard.montant and x.programme == "174"
    with pytest.raises(Irregularite, match="valait"):
        obtenir().regler(date(2028, 4, 1), 10)


def test_a_bill_adds_up():
    tarif = lire_tarif(REGLES / "fr-tarif-reglemente.toml")
    f = facturer(tarif, date(2026, 9, 1), date(2027, 9, 1), 6, 2400)
    assert f.total == pytest.approx(190.32 + 2400 * 0.2001, abs=0.01)
    assert f.energie_et_reseau + f.tva + f.accise == pytest.approx(f.total)
    assert f.tva == pytest.approx(f.total / 6, abs=0.01)
    with pytest.raises(Irregularite, match="Aucun prix"):
        facturer(tarif, date(2026, 7, 1), date(2026, 8, 1), 6, 100)
    with pytest.raises(Irregularite, match="7 kVA"):
        facturer(tarif, date(2026, 9, 1), date(2026, 10, 1), 7, 100)
    deux = replace(tarif, grilles=(*tarif.grilles, replace(tarif.grilles[0], depuis=date(2027, 2, 1))))
    with pytest.raises(Irregularite, match="deux factures"):
        facturer(deux, date(2027, 1, 1), date(2027, 3, 1), 6, 100)


def test_no_cut_in_winter_and_no_lower_power_with_a_voucher():
    r, echeance = lire_impaye(REGLES / "fr-impaye.toml"), date(2026, 11, 20)
    c = calendrier(r, echeance)
    assert (c.premier_courrier, c.second_courrier, c.agir) == (date(2026, 12, 5), date(2026, 12, 21), date(2027, 1, 11))
    assert permis(r, echeance, date(2027, 1, 10)) == RIEN
    assert permis(r, echeance, date(2027, 1, 11)) == REDUCTION
    assert permis(r, echeance, date(2027, 1, 11), cheque=True) == RIEN
    assert permis(r, echeance, date(2027, 1, 11), principale=False) == COUPURE
    assert permis(r, echeance, date(2027, 3, 31)) == REDUCTION and permis(r, echeance, date(2027, 4, 1)) == COUPURE


def test_the_voucher_fits_its_line_of_the_budget():
    """The credits voted for 2026 divided by the average voucher: some millions of households, as published."""
    texte = (RACINE / "packs/fr/budget/extraits/credits_2024_2026.csv").read_text("utf-8")
    ligne = next(x for x in texte.splitlines() if ",174-02-02," in x)
    assert 3e6 < float(ligne.rsplit(",", 1)[1]) / 153 < 5e6
