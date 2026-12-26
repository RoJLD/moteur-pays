import pytest

from modules.dette_publique.scenarios import charger_pack
from packs.flux_publics import DECRITS, ECART, charger, raccords
from socle.comptes import SECTEURS
from socle.grand_livre import Ecriture, Jeu, par, somme
from socle.institutions import Acteur, Institutions
from socle.nomenclature import Correspondance, commune, lire_correspondance, lire_nomenclature


def jeu(*ecritures, etape="execute"):
    return Jeu("Essai", "inventé", etape, [Ecriture(*x) for x in ecritures])


def test_shared_lists_are_complete():
    fonctions, secteurs = commune("fonctions"), commune("secteurs")
    assert len([c for c in fonctions.postes if fonctions.niveau(c) == 1]) == 10
    assert fonctions.lignee("GF1002") == ["GF1002", "GF10"]
    assert secteurs.lignee("S1314") == ["S1314", "S13", "S1"]
    assert set(SECTEURS) <= set(secteurs.postes)


@pytest.mark.parametrize("parent, attendu", [("b", "unknown parent"), ("a", "part of itself")])
def test_a_broken_list_is_refused(tmp_path, parent, attendu):
    (tmp_path / "x.toml").write_text(f'nom = "X"\nsource = "x"\n[postes.a]\nnom = "A"\nparent = "{parent}"', encoding="utf-8")
    with pytest.raises(ValueError, match=attendu):
        lire_nomenclature(tmp_path / "x.toml")


def test_a_translation_loses_nothing(tmp_path):
    fonctions = commune("fonctions")
    chemin = tmp_path / "c.toml"
    chemin.write_text('nom = "C"\nsource = "x"\n[parts]\nGF07 = "GF10"\nGF09 = { GF09 = 0.75, GF10 = 0.25 }', encoding="utf-8")
    c = lire_correspondance(chemin, fonctions, fonctions)
    assert c.convertir({"GF07": 10.0, "GF09": 4.0}) == {"GF10": 11.0, "GF09": 3.0}
    with pytest.raises(KeyError, match="GF01"):
        c.convertir({"GF01": 1.0})
    chemin.write_text('nom = "C"\nsource = "x"\n[parts]\nGF09 = { GF09 = 0.75 }', encoding="utf-8")
    with pytest.raises(ValueError, match="do not add up"):
        lire_correspondance(chemin, fonctions, fonctions)
    assert isinstance(c, Correspondance)


def test_what_a_group_pays_itself_cancels_out():
    j = jeu(
        (2024, "S1M", "S1311", "D5", 100.0), (2024, "S1311", "S1313", "D73", 30.0), (2024, "S1313", "S1M", "D1", 50.0),
        (2023, "S1M", "S1311", "D5", 7.0),
    )  # fmt: skip
    assert j.erreurs() == []
    assert somme(j.depenses({"S1311"}, 2024)) == 30 and somme(j.recettes({"S1313"}, 2024)) == 30
    assert somme(j.depenses({"S1311", "S1313"}, 2024)) == 50 and j.solde({"S1311", "S1313"}, 2024) == 50
    assert list(par(j.ecritures, "operation")) == ["D5", "D1", "D73"]


def test_entries_that_cannot_be_right_are_reported():
    j = jeu(
        (2024, "S1M", "fisc", "D5", 1.0), (2024, "S1M", "fisc", "D5", 1.0), (2024, "S13", "S13", "D73", 1.0),
        (2024, "S1M", "S13", "D999", 1.0), (2024, "S13", "S1M", "D62", 1.0, "GF99"), etape="rêvé",
    )  # fmt: skip
    erreurs = " ".join(j.erreurs())
    for attendu in ("fisc n'est pas déclaré", "écrit deux fois", "soi-même", "opération inconnue", "fonction inconnue", "étape"):
        assert attendu in erreurs
    connu = Institutions(acteurs={"fisc": Acteur("Fisc", "administration", "national")})
    assert "n'est pas déclaré" not in " ".join(j.erreurs(connu))


@pytest.mark.parametrize("pays", DECRITS)
def test_every_level_of_government_adds_up_to_its_published_total(pays):
    assert charger(pays).erreurs() == []
    niveaux = [x for x in raccords(pays) if x["secteur"] != "S13"]
    assert niveaux
    for x in niveaux:
        assert x["obtenu"] == pytest.approx(x["publie"], abs=charger_pack(pays).ARRONDI), x


def test_french_levels_add_up_to_government_as_a_whole():
    for x in raccords("fr"):
        assert x["obtenu"] == pytest.approx(x["publie"], abs=3), x


def test_payers_and_receivers_disagree_by_nothing_overall():
    ecarts = [x for x in charger("fr").ecritures if x.detail == ECART]
    assert ecarts
    for annee in charger("fr").annees:
        assert somme(x if x.de == "S13" else Ecriture(x.annee, x.de, x.vers, x.operation, -x.montant) for x in ecarts if x.annee == annee) == pytest.approx(0, abs=2)  # fmt: skip


def test_the_french_state_pays_local_government_what_the_source_says():
    x = [e for e in charger("fr").depenses({"S1311"}, 2024) if (e.vers, e.operation) == ("S1313", "D73")]
    assert [e.montant for e in x] == [41395.0]
