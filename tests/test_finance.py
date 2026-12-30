import pytest

from packs.format import ICI, lire_pack
from packs.fr import finance
from packs.fr.finance import acteur, annees, etages, hausses, montant, niveau_finance, reels
from socle.grand_livre import somme


@pytest.fixture(scope="module")
def niveau():
    return niveau_finance()


INSTRUMENTS = ("F1", "F2", "F3", "F4", "F51", "F52", "F6", "F7", "F8")


def test_each_actor_holds_what_it_owes_and_is_worth(niveau):
    """The two sides are closed by a balance: what comes before it must be the published totals, or a line is missing."""
    for annee, flux in niveau["flux"].items():
        for code, x in finance._fiche()["secteurs"].items():
            for sens, lettre in (("A", "p"), ("L", "d")):
                dessin = sum(
                    m if (de == code) == (sens == "A") else -m
                    for de, vers, op, m, *_ in flux
                    if code in (de, vers) and op != "B90" and (vers if de == code else de).startswith(f"{lettre}_")
                )
                total = sum(montant(annee, c, sens, "F") for c in x["plus"])
                total -= sum(montant(annee, c, sens, "F") for c in x.get("moins", []))
                total += reels()[annee]["NN"] if code == "S13" and sens == "A" else 0
                assert dessin == pytest.approx(total, abs=0.02), (annee, code, sens)


def test_the_five_financial_actors_add_up_to_finance():
    cinq = [c for c in finance._fiche()["secteurs"] if c != "S13"]
    assert len(cinq) == 5
    for annee in annees():
        for sens in "AL":
            for i in ("F2", "F3", "F4", "F6", "F7"):
                ensemble = montant(annee, "S12", sens, i)
                assert sum(acteur(annee, c, sens, i) or 0 for c in cinq) == pytest.approx(ensemble, abs=0.1), (annee, sens, i)


def test_the_tiers_of_government_add_up_to_it():
    for annee in annees():
        for sens in "AL":
            somme = sum(etages()[annee, c, sens] for c in finance._fiche()["etages"])
            assert somme == pytest.approx(montant(annee, "S13", sens, "F"), rel=0.005), (annee, sens)


def test_what_changed_is_what_was_bought_and_what_prices_did():
    """Published apart, the purchases and the other changes must lead from one year end to the next."""
    for annee in annees():
        for sens in "AL":
            for i in INSTRUMENTS:
                avant, fin = (montant(a, "S13", sens, i) or 0 for a in (annee - 1, annee))
                bouge = sum(montant(annee, "S13", sens, i, nature) or 0 for nature in "FK")
                assert fin - avant == pytest.approx(bouge, abs=0.05), (annee, sens, i)


def test_creditors_hold_the_whole_debt(niveau):
    for annee, x in niveau["panneaux"]["creanciers"]["par_annee"].items():
        assert sum(li[1] for li in x["lignes"]) == pytest.approx(finance._creance(annee), abs=0.02)


def test_the_debt_rose_for_other_reasons_than_the_deficit_in_2020():
    hausse, deficit, reste = hausses()[2020]
    assert hausse == pytest.approx(deficit + reste)
    assert reste > 50


def test_what_a_sector_hides_is_named_as_such(niveau):
    """The Banque de France does not split its shares, so the banks, computed from it, do not either."""
    vers = {c for de, c, *_ in niveau["flux"][2025] if de in ("S121", "banques")}
    assert "p_actions" in vers and "p_actions_F511" not in vers
    assert "sans détail" in niveau["noeuds"]["p_actions"]["nom"]


def test_what_the_caisse_des_depots_pays_the_state_is_the_total_it_publishes():
    jeu = lire_pack(ICI / "fr").jeux["finance_2025"]
    assert somme(jeu.depenses({"caisse_des_depots"}, 2025)) == pytest.approx(3337, abs=1)  # rounded in the source
    assert somme(jeu.depenses({"banque_de_france"}, 2025)) == pytest.approx(2200)
