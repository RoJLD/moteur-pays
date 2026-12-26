from datetime import UTC, date, datetime

import pytest

from socle.institutions import lire_institutions
from socle.periode import Periode

# An invented country: the core must not need a real one.
PAYS = """
[echelons.national]
nom = "National"
rang = 0
[echelons.local]
nom = "Local"
rang = 1

[natures.ministere]
nom = "Ministère"
[natures.ville]
nom = "Ville"

[competences.ecole]
nom = "École"
[competences.cantine]
nom = "Cantine"
parent = "ecole"

[acteurs.gouvernement]
nom = "Gouvernement"
nature = "ministere"
echelon = "national"
debut = 1950-01-01
source = "Constitution, art. 1"
[acteurs.education]
nom = "Éducation"
nature = "ministere"
echelon = "national"
debut = 1950-01-01
source = "Décret 1"
[acteurs.nord]
nom = "Nord"
nature = "ville"
echelon = "local"
debut = 1950-01-01
fin = 2016-01-01
source = "Loi 1"
[acteurs.grand_nord]
nom = "Grand Nord"
nature = "ville"
echelon = "local"
debut = 2016-01-01
source = "Loi 2"

[[attributions]]
acteur = "education"
competence = "ecole"
role = "decide"
debut = 1950-01-01
source = "Décret 1"
[[attributions]]
acteur = "grand_nord"
competence = "cantine"
role = "execute"
debut = 2016-01-01
source = "Loi 2"

[[relations]]
type = "fait_partie_de"
de = "education"
vers = "gouvernement"
debut = 1950-01-01
source = "Décret 1"
[[relations]]
type = "succede_a"
de = "grand_nord"
vers = "nord"
debut = 2016-01-01
source = "Loi 2"
"""


@pytest.fixture
def lire(tmp_path):
    def f(*textes):
        chemins = []
        for i, t in enumerate(textes):
            chemins.append(tmp_path / f"{i}.toml")
            chemins[-1].write_text(t, encoding="utf-8")
        return lire_institutions(*chemins)

    return f


def test_a_sound_country_has_no_error_and_no_gap(lire):
    pays = lire(PAYS)
    assert pays.erreurs() == [] and pays.lacunes() == []


def test_a_successor_takes_over_the_day_its_predecessor_ends(lire):
    pays = lire(PAYS)
    assert "nord" in pays.au(date(2015, 12, 31)).acteurs and "grand_nord" not in pays.au(date(2015, 12, 31)).acteurs
    assert "nord" not in pays.au(date(2016, 1, 1)).acteurs and "grand_nord" in pays.au(date(2016, 1, 1)).acteurs


def test_a_power_includes_its_parts(lire):
    pays = lire(PAYS)
    assert {x.acteur for x in pays.responsables("ecole")} == {"education", "grand_nord"}
    assert [x.acteur for x in pays.responsables("ecole", "decide")] == ["education"]
    assert pays.au(date(2000, 1, 1)).responsables("cantine") == []


def test_relations_read_from_both_sides(lire):
    pays = lire(PAYS)
    assert pays.liens("education") == [("fait partie de", "gouvernement")]
    assert pays.liens("gouvernement") == [("comprend", "education")]


@pytest.mark.parametrize(
    "ajout, attendu",
    [
        ('[acteurs.x]\nnom = "X"\nnature = "club"\nechelon = "national"', "nature inconnue"),
        ('[acteurs.x]\nnom = "X"\nnature = "ville"\nechelon = "lunaire"', "échelon inconnu"),
        ('[acteurs.nord]\nmodele = "y"', "modèle inconnu"),
        ('[acteurs.nord]\nmodele = "nord"', "modèle pris dans une boucle"),
        ('[competences.x]\nnom = "X"\nparent = "y"', "compétence parente inconnue"),
        ('[competences.ecole]\nfonction = "GF99"', "fonction inconnue"),
        ('[acteurs.nord]\nsecteur = "S99"', "secteur inconnu"),
        ('[competences.ecole]\nparent = "cantine"', "compétence prise dans une boucle"),
        ('[[attributions]]\nacteur = "z"\ncompetence = "ecole"\nrole = "decide"', "z n'est pas déclaré"),
        ('[[attributions]]\nacteur = "nord"\ncompetence = "ecole"\nrole = "rêve"', "rêve n'est pas déclaré"),
        ('[[attributions]]\nacteur = "nord"\ncompetence = "ecole"\nrole = "decide"', "dure hors de l'existence de nord"),
        ('[[relations]]\ntype = "adore"\nde = "nord"\nvers = "education"', "type de relation inconnu"),
        ('[[relations]]\ntype = "nomme"\nde = "gouvernement"\nvers = "nord"', "dure hors de l'existence de nord"),
        ('[[relations]]\ntype = "fait_partie_de"\nde = "gouvernement"\nvers = "education"', "pris dans une boucle"),
        ('[[relations]]\ntype = "fait_partie_de"\nde = "education"\nvers = "grand_nord"', "déclaré plusieurs fois"),
    ],
)
def test_what_cannot_be_true_is_reported(lire, ajout, attendu):
    assert any(attendu in e for e in lire(PAYS, ajout).erreurs())


def test_two_bodies_may_swap_places_over_time(lire):
    echange = """
[[relations]]
type = "fait_partie_de"
de = "education"
vers = "gouvernement"
fin = 2020-01-01
[[relations]]
type = "fait_partie_de"
de = "gouvernement"
vers = "education"
debut = 2020-01-01
"""
    assert lire(PAYS, echange).erreurs() == []


def test_a_reform_changes_only_what_it_repeats(lire):
    reforme = """
[acteurs.grand_nord]
fin = 2030-01-01
[[attributions]]
acteur = "grand_nord"
competence = "cantine"
role = "execute"
fin = 2030-01-01
[[attributions]]
acteur = "education"
competence = "cantine"
role = "execute"
debut = 2030-01-01
"""
    avant, apres = lire(PAYS), lire(PAYS, reforme)
    assert apres.erreurs() == []
    assert apres.acteurs["grand_nord"].nom == "Grand Nord" and avant.acteurs["grand_nord"].fin is None
    assert len(apres.attributions) == len(avant.attributions) + 1
    assert [x.acteur for x in apres.au(date(2030, 1, 1)).responsables("cantine")] == ["education"]


def test_a_reform_must_say_which_period_it_changes(lire):
    lien = '[[relations]]\ntype = "nomme"\nde = "gouvernement"\nvers = "education"\n'
    deux = lien + "debut = 1960-01-01\nfin = 1970-01-01\n" + lien + "debut = 1980-01-01\n"
    assert lire(PAYS, deux).erreurs() == []
    with pytest.raises(ValueError, match="several periods"):
        lire(PAYS, deux, lien + "fin = 1990-01-01")
    assert len(lire(PAYS, deux, lien + "debut = 1980-01-01\nfin = 1990-01-01").relations) == 4


def test_a_country_can_add_its_own_words(lire):
    propre = """
[roles.conseille]
nom = "conseille"
[types_relation.jumelage]
nom = "est jumelé avec"
inverse = "est jumelé avec"
[[relations]]
type = "jumelage"
de = "grand_nord"
vers = "education"
debut = 2016-01-01
"""
    pays = lire(PAYS, propre)
    assert pays.erreurs() == [] and "decide" in pays.roles and "conseille" in pays.roles


@pytest.mark.parametrize(
    "texte, attendu",
    [
        ("[acteur.x]\nnom = 'X'", "unknown section"),
        ("[natures.x]\nnon = 'X'", "unknown field"),
        ("[natures.x]", "missing"),
        ("[acteurs.x]\nnom='X'\nnature='n'\nechelon='e'\ndebut=2020-01-01\nfin=2019-01-01", "before it starts"),
        ("[acteurs.x]\nnom='X'\nnature='n'\nechelon='e'\ndebut='2020'", "not a date"),
    ],
)
def test_a_malformed_file_is_refused(lire, texte, attendu):
    with pytest.raises(ValueError, match=attendu):
        lire(texte)


def test_gaps_are_listed_apart_from_errors(lire):
    pays = lire(PAYS, '[acteurs.x]\nnom = "X"\nnature = "ville"\nechelon = "local"')
    assert pays.erreurs() == [] and pays.lacunes() == ["x : sans source", "x : date de début inconnue"]


def test_powers_on_a_given_day(lire):
    villes = """
[acteurs.villes]
nom = "Toutes les villes"
nature = "ville"
echelon = "local"
nombre = 300
debut = 1950-01-01
[acteurs.port]
nom = "Port"
nature = "ville"
echelon = "local"
modele = "villes"
debut = 1980-01-01
[acteurs.port_conseil]
nom = "Conseil de Port"
nature = "ville"
echelon = "local"
debut = 1980-01-01
[[relations]]
type = "fait_partie_de"
de = "port_conseil"
vers = "port"
debut = 1980-01-01
[[attributions]]
acteur = "villes"
competence = "ecole"
role = "execute"
debut = 1970-01-01
"""
    pays = lire(PAYS, villes)
    assert pays.erreurs() == []
    assert pays.a_competence("port", "cantine", date(2000, 1, 1))  # through its model, and through the wider power
    assert not pays.a_competence("port", "ecole", date(2000, 1, 1), "decide")
    assert not pays.a_competence("port", "ecole", date(1975, 1, 1))  # not founded yet
    assert not pays.a_competence("villes", "ecole", date(1960, 1, 1))  # not in charge yet
    assert not pays.a_competence("port_conseil", "ecole", date(2000, 1, 1))
    assert not pays.a_competence("grand_nord", "ecole", date(2020, 1, 1))  # a part does not give the whole
    with pytest.raises(KeyError):
        pays.a_competence("port", "ecoles", date(2000, 1, 1))


def test_periods():
    a, b = Periode(date(2000, 1, 1), date(2010, 1, 1)), Periode(date(2010, 1, 1))
    assert not a.chevauche(b) and a.contient(date(2000, 1, 1)) and not a.contient(date(2010, 1, 1))
    assert Periode().chevauche(a) and Periode().deborde(a) and not Periode(None, date(2005, 1, 1)).deborde(a)
    with pytest.raises(ValueError):
        Periode(datetime(2000, 1, 1, tzinfo=UTC))
