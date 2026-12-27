import pytest

from lancer import RACINE
from modules.branches.commande import lancer_branches
from modules.branches.controles import controler
from modules.branches.modele import Modele, inverser
from modules.branches.nombres import nombre
from modules.branches.prix import Carbone, Reglages, TaxeCarbone, repercuter
from modules.branches.scenarios import lire_scenario
from packs import ocde_branches
from packs.ocde_branches import MENAGES, annee_des_emissions, charger, emissions, fiche_pays, pays_couverts
from socle.branches import BRANCHES, USAGES, erreurs_de_comptes, erreurs_de_debouches

ANNEES = [(c, a) for c in pays_couverts() for a in fiche_pays(c)["annees"]]


@pytest.fixture(scope="module")
def france():
    return Modele(charger("fr"))


def test_inverse_of_a_known_matrix():
    m = {"a": {"a": 0.0, "b": 2.0}, "b": {"a": 4.0, "b": 0.0}}  # a zero on the diagonal, so a pivot is needed
    assert inverser(m) == {"a": {"a": 0.0, "b": 0.25}, "b": {"a": 0.5, "b": 0.0}}
    with pytest.raises(ValueError, match="cannot be inverted"):
        inverser({"a": {"a": 1.0, "b": 1.0}, "b": {"a": 1.0, "b": 1.0}})


@pytest.mark.parametrize(("code", "annee"), ANNEES)
def test_every_branch_balances(code, annee):
    t, arrondi = charger(code, annee), fiche_pays(code)["arrondi"]
    assert max(map(abs, erreurs_de_comptes(t).values())) <= arrondi
    assert max(map(abs, erreurs_de_debouches(t).values())) <= arrondi


@pytest.mark.parametrize(("code", "annee"), ANNEES)
def test_every_use_is_fully_explained(code, annee):
    """What is paid ends up as income in the country, imports or taxes, with nothing left over."""
    m = Modele(charger(code, annee))
    for usage in USAGES:
        assert m.contenu(usage).total == pytest.approx(m.t.demande_prix_payes[usage], rel=1e-4)


def test_final_uses_together_rebuild_each_branch(france):
    demande = {b: sum(france.t.demande[u][b] for u in USAGES) + france.t.autres_ventes[b] for b in BRANCHES}
    production = france.effet(demande).production
    for b, c in france.t.comptes.items():
        assert production[b] == pytest.approx(c.production, abs=10)


def test_an_effect_follows_the_size_and_the_sign_of_the_demand(france):
    un, moins_deux = france.effet({"FZ": 1.0}), france.effet({"FZ": -2.0})
    assert moins_deux.importations == pytest.approx(-2 * un.importations)
    assert un.production["FZ"] >= 1
    assert sum(un.valeur_ajoutee.values()) + un.importations + un.taxes == pytest.approx(1)


def test_foreign_content_published_by_insee_is_found():
    lignes = [x for c in controler("fr") for x in c.lignes if "Insee Analyses" in x.attendu]
    assert len(lignes) == 2
    assert {x.etat for x in lignes} == {"ok"}


def test_shares_add_up_and_a_branch_absent_from_a_country_has_none(france):
    assert sum(france.clients("CH").values()) == pytest.approx(1)
    assert sum(france.debouches("CH").values()) == pytest.approx(1)
    assert set(france.clients("UZ").values()) == {0.0}
    with pytest.raises(ValueError, match="make nothing"):
        france.effet({"UZ": 1.0})
    with pytest.raises(ValueError, match="unknown branches"):
        france.effet({"ACIER": 1.0})


@pytest.mark.parametrize(
    "reglages", [Reglages(), Reglages(repercussion=0.5), Reglages(alignees=("BZ", "CD")), Reglages(repercussion=0.0)]
)
def test_every_euro_of_a_shock_is_paid_by_someone(france, reglages):
    r = repercuter(france, {"BZ": 0.5, "CD": 0.3}, {"AZ": 1000.0}, reglages)
    assert sum(r.usages.values()) + r.autres_ventes - sum(r.marges.values()) == pytest.approx(r.facture + r.charges)


def test_who_bears_a_shock_follows_the_settings(france):
    tout, moitie = (repercuter(france, {"BZ": 0.5}, reglages=Reglages(repercussion=x)) for x in (1.0, 0.5))
    assert max(map(abs, tout.marges.values())) < 1e-3
    assert sum(moitie.marges.values()) < 0
    assert moitie.menages < tout.menages
    aligne = repercuter(france, {"BZ": 0.5}, reglages=Reglages(alignees=("BZ",)))
    assert aligne.prix["BZ"] == 0.5
    assert aligne.marges["BZ"] > 0


def test_if_every_cost_rises_alike_every_price_follows(france):
    """Imports, incomes and taxes on inputs all 10 % dearer: prices rise by 10 % everywhere."""
    t = france.t
    charges = {b: 0.1 * (c.valeur_ajoutee + t.taxes_sur_achats(b)) for b, c in t.comptes.items()}
    r = repercuter(france, dict.fromkeys(t.achats_importes, 0.1), charges)
    assert all(r.prix[b] == pytest.approx(0.1) for b, c in t.comptes.items() if c.production)


@pytest.mark.parametrize("code", pays_couverts())
def test_all_emissions_are_attributed_to_a_final_use(code):
    annee = annee_des_emissions(code)
    c = Carbone(Modele(charger(code, annee)), emissions(code, annee))
    for gaz, emis in c.emissions.items():
        autres = sum(c.chaine(gaz)[b] * v for b, v in c.m.t.autres_ventes.items())
        branches = sum(v for b, v in emis.items() if b != MENAGES)
        assert sum(c.par_usage(gaz).values()) + autres == pytest.approx(branches, rel=1e-4)


def test_a_carbon_tax_follows_its_settings(france):
    c = Carbone(france, emissions("fr", france.t.annee))
    simple = c.taxer(TaxeCarbone(100))
    assert simple.charges == pytest.approx(100 * (sum(c.de("GHG").values()) - c.de("GHG")[MENAGES]) / 1e6)
    assert c.taxer(TaxeCarbone(100, menages=False)).menages_direct == 0
    assert c.taxer(TaxeCarbone(100, exonerees=("AZ",))).prix["CA"] < simple.prix["CA"]
    assert simple.facture == 0 < c.taxer(TaxeCarbone(100, frontieres=True)).facture


def test_missing_emissions_are_refused():
    with pytest.raises(ValueError, match="us: no emissions by branch for 2024"):
        emissions("us", 2024)
    c = Carbone(Modele(charger("us", 2021)), emissions("us", 2021))
    with pytest.raises(ValueError, match="GHG: not published here"):
        c.taxer(TaxeCarbone(100))


def test_outside_orders_of_magnitude_are_found():
    controle = controler("fr")[-1]
    assert len(controle.lignes) == 4
    assert controle.etat == "ok"


def test_a_year_or_a_country_without_tables_is_refused():
    with pytest.raises(ValueError, match="no branch table for 2015"):
        charger("fr", 2015)
    with pytest.raises(ValueError, match="kr: no branches yet"):
        charger("kr")


def test_data_from_another_country_is_refused(monkeypatch):
    monkeypatch.setattr(ocde_branches, "telecharger", lambda *_: "REF_AREA,TIME_PERIOD,OBS_VALUE\nUSA,2022,1\n")
    with pytest.raises(RuntimeError, match="asked for FRA"):
        ocde_branches._lignes("", "FRA", "comptes")


@pytest.mark.parametrize(
    ("texte", "message"),
    [
        ('nom = "x"\npack = "fr"\n', "missing hypothese"),
        ('nom = "x"\nhypothese = "y"\npack = "fr"\n', "nothing to try"),
        ('nom = "x"\nhypothese = "y"\npack = "fr"\n[demande]\nACIER = 1\n', "unknown branches"),
        ('nom = "x"\nhypothese = "y"\npack = "fr"\n[demandes]\nFZ = 1\n', "unknown sections"),
        ('nom = "x"\nhypothese = "y"\npack = "fr"\n[taxe_carbone]\nprise = 1\n', "taxe_carbone"),
        ('nom = "x"\nhypothese = "y"\npack = "fr"\n[reglages]\ntva = 20\n', "such as 0.2"),
    ],
)
def test_a_wrong_scenario_is_refused(tmp_path, texte, message):
    (tmp_path / "essai.toml").write_text(texte, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        lire_scenario(tmp_path / "essai.toml")


def test_every_command_runs(capsys):
    scenarios = sorted((RACINE / "scenarios" / "branches").glob("*.toml"))
    assert scenarios
    for options in ([], ["us"], ["CL"], ["controles"], ["importations"], ["carbone", "us"], *([str(s)] for s in scenarios)):
        assert lancer_branches(options) in (0, 1)
        assert "Contrôles des branches réussis" in capsys.readouterr().out
    assert lancer_branches(["kr"]) == 2


def test_numbers_are_written_in_french():
    assert nombre(-1234.5, 1) == "−1 234,5"
    assert nombre(-0.01, 1) == "0,0"


def test_eurostat_products_each_have_one_branch():
    """Germany's table names 65 products; every branch gets its own, and none is lost."""
    produits = ocde_branches.PRODUITS_EUROSTAT
    assert len(produits) == 65 and set(produits.values()) == set(BRANCHES)
    assert (produits["C29"], produits["C10T12"], produits["A02"], produits["L68A"]) == ("CL", "CA", "AZ", "LZ")
    lus = {
        c
        for x in ocde_branches.Dossier(ocde_branches.RACINE / "de" / "branches").lire("symetrique")
        for c in x["cle"].split(";")[1:]
    }
    assert set(produits) - lus == {"U"}  # nobody makes nor buys it


def test_germany_keeps_what_eurostat_publishes():
    """2021: value added of 3 288 billion, of which 94 made by cars alone, whose branch also has trains and aircraft."""
    t = charger("de", 2021)
    assert t.valeur_ajoutee == pytest.approx(3288243, rel=0.01)
    assert t.comptes["CL"].valeur_ajoutee > 93795 * 0.95
    with pytest.raises(ValueError, match="no branch table for 2020"):
        charger("de", 2020)
