from dataclasses import replace

import pytest

from modules.branches.prix import Reglages
from modules.branches.scenarios import lire_scenario
from modules.circuit.calage import lire_comportements
from modules.circuit.commande import lancer_circuit
from modules.circuit.controles import controler
from modules.circuit.economie import lire_economie
from modules.circuit.energie import SCENARIOS, controler_energie, lire_variantes_energie, ramener, rejouer_energie, rencherir
from modules.circuit.modele import Rencherissement, simuler

PETROLE = lire_scenario(SCENARIOS / "petrole-plus-10-euros.toml")
CARBONE = lire_scenario(SCENARIOS / "taxe-carbone-100-euros.toml")


@pytest.fixture(scope="module")
def eco():
    return lire_economie("fr")


@pytest.fixture(scope="module")
def c():
    return lire_comportements()


@pytest.mark.parametrize("scenario", [PETROLE, CARBONE])
def test_what_uses_pay_more_is_what_others_receive(eco, scenario):
    r = rencherir(eco, scenario)
    # Second-hand goods and the transport of imports pay the rest, less than 1 %.
    assert sum(r.usages.values()) == pytest.approx(r.facture + r.taxe + r.tva, rel=0.01)


@pytest.mark.parametrize("scenario", [PETROLE, CARBONE])
def test_every_euro_still_reaches_someone(eco, c, scenario):
    e = rencherir(eco, scenario)
    for etat in simuler(eco, c, {"prestations": (0.5,)}, 15, taux=0.02, energie=e):
        assert sum(etat.soldes.values()) == pytest.approx(0, abs=1e-9)
        flux = {quoi: x for _, _, quoi, x in etat.flux}
        ventes = sum(
            flux[q] for q in ("consommation", "logements neufs", "services publics", "investissement public", "exportations")
        )
        investi = eco.uses["entreprises"] * (etat.investissement + (1 - eco.importe["entreprises"]) * etat.prix)
        investi += etat.energie_repercutee * e.usages["entreprises"]
        assert ventes + investi - flux["importations"] == pytest.approx(etat.pib_valeur, abs=1e-6)


def test_no_shock_changes_nothing(eco, c):
    sans = simuler(eco, c, {"tva": (1.0,)}, 10)
    nul = simuler(eco, c, {"tva": (1.0,)}, 10, energie=Rencherissement(dict.fromkeys(eco.uses, 0.0)))
    assert [(e.pib, e.prix, e.solde_public) for e in nul] == [(e.pib, e.prix, e.solde_public) for e in sans]


def test_dearer_oil_raises_prices_and_lowers_activity_jobs_and_the_public_balance(eco, c):
    for e in simuler(eco, c, {}, 10, energie=rencherir(eco, PETROLE)):
        assert e.prix_consommation > 0 > max(e.pib, e.emploi, e.solde_public)
        assert e.soldes["RDM"] > 0


def test_a_carbon_tax_feeds_the_state_where_oil_does_not(eco, c):
    e = simuler(eco, c, {}, 1, energie=rencherir(eco, CARBONE))[0]
    assert e.solde_public > 0
    assert [x for _, vers, quoi, x in e.flux if (vers, quoi) == ("S13", "taxe carbone")] == [
        pytest.approx(rencherir(eco, CARBONE).taxe)
    ]


def test_firms_bear_what_is_not_passed_on_yet(eco, c):
    r = rencherir(eco, PETROLE)
    lent, vite = (simuler(eco, replace(c, vitesse_tva=v), {}, 1, energie=r)[0] for v in (0.0, 1.0))
    assert lent.prix_consommation < vite.prix_consommation
    assert lent.soldes["S11"] < vite.soldes["S11"]


def test_a_shock_is_brought_to_a_size(eco):
    r = ramener(rencherir(eco, PETROLE), 0.2)
    assert r.facture == pytest.approx(0.2)
    assert r.tva / r.facture == pytest.approx(rencherir(eco, PETROLE).tva / rencherir(eco, PETROLE).facture)


def test_vat_reaches_households_and_the_state(eco):
    sans, avec = (rencherir(eco, replace(CARBONE, reglages=Reglages(tva=t))) for t in (0.0, 0.2))
    assert avec.usages["menages"] == pytest.approx(1.2 * sans.usages["menages"])
    assert avec.tva == pytest.approx(0.2 * sans.usages["menages"])


def test_same_signs_as_mesange_and_never_stronger_on_prices(c):
    for v in lire_variantes_energie():
        etats = rejouer_energie("fr", c, v)
        for resultat in ("pib", "consommation", "importations", "prix_consommation", "solde_public"):
            for a, publie in zip(v.variante.annees, v.variante.publie[resultat], strict=True):
                assert getattr(etats[a - 1], resultat) * publie > 0, (v.variante.cle, resultat, a)
        for a, publie in zip(v.variante.annees, v.variante.publie["prix_consommation"], strict=True):
            assert etats[a - 1].prix_consommation < publie


def test_the_gaps_with_mesange_are_shown_as_they_are():
    """The README gives these counts: change both together."""
    reussis = [sum(x.etat == "ok" for x in controle.lignes) for controle in controler_energie("fr")]
    assert reussis == [6, 6, 0]
    assert [len(x.lignes) for x in controler_energie("fr")] == [10, 10, 10]


def test_the_usual_controls_do_not_look_at_energy():
    assert not any("nergie" in x.nom for x in controler("fr"))


def test_a_demand_or_another_country_is_refused(eco):
    with pytest.raises(ValueError, match="not a change in demand"):
        rencherir(eco, lire_scenario(SCENARIOS / "plan-construction.toml"))
    with pytest.raises(ValueError, match="written for de"):
        rencherir(eco, replace(PETROLE, pack="de"))


def test_the_command(capsys):
    assert lancer_circuit(["energie=petrole-plus-10-euros.toml"]) == 0
    assert "0,24 point de PIB à l'étranger" in capsys.readouterr().out
    assert lancer_circuit(["energie=taxe-carbone-100-euros.toml", "prestations=1.6"]) == 0
    assert "Prestations aux ménages : coûte 1,60" in capsys.readouterr().out
    assert lancer_circuit(["energie=nulle-part.toml"]) == 2
    assert "Scénario introuvable" in capsys.readouterr().out
    assert lancer_circuit(["energie"]) == 2
    assert lancer_circuit(["trimestres", "energie=petrole-plus-10-euros.toml"]) == 2
    assert lancer_circuit(["energie", "controles"]) == 1
