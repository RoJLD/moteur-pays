import tomllib
from datetime import date
from decimal import Decimal

import pytest

from modules.deliberation.fabrique import coder, confronter, date_ecrite, en_toml, lire_changements
from modules.deliberation.textes import Texte
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite
from modules.regles.cas_types import JOUR, loi_du_pays

LOI = loi_du_pays("fr")
PRIME = (RACINE / "reformes" / "regles" / "prime-doublee.toml").read_text(encoding="utf-8")
TRANCHE = (RACINE / "reformes" / "regles" / "tranche-a-14.toml").read_text(encoding="utf-8")


def texte(*alineas):
    return Texte("Titre", {"1": ("Un préambule de 3 lignes.",), "2 bis": alineas})


def test_a_figure_of_the_code_is_found_in_the_text():
    c = lire_changements(PRIME, LOI, JOUR)
    assert [(x.code, x.apres) for x in c] == [("prime_bonification", 481.26)]
    for ecrit in ("481,26 €", "481,26 euros", "481.26 €", "481,26"):
        x = confronter(c, texte(f"La bonification est portée à {ecrit}."))
        assert x.complete and x.liens[0][1][0].lieu == ("2 bis", 1) and not x.non_codes
    for ecrit in ("481 €", "481,26 %", "1 481,26 €", "481,265 €"):
        assert not confronter(c, texte(f"La bonification est portée à {ecrit}.")).complete


def test_what_the_text_says_and_no_rule_takes_up_is_pointed_out():
    c = lire_changements(PRIME, LOI, JOUR)
    x = confronter(c, texte("Elle vaut 481,26 €.", "Le plafond passe à 12 500 euros et le taux à 3,5 pour cent en 2027."))
    assert x.complete and x.non_codes == (("2 bis", 2, "12\u202f500\u00a0€"), ("2 bis", 2, "3,5\u00a0%"))


def test_only_the_changed_part_of_a_scale_is_looked_for():
    (c,) = lire_changements(TRANCHE, LOI, JOUR)
    assert c.nouveaux() == [(Decimal(14), "%")]
    assert confronter([c], texte("Le taux de la première tranche est de 14 %.")).complete


def test_the_file_given_back_reads_as_law_and_cites_its_article():
    c = lire_changements(PRIME, LOI, JOUR)
    t = texte("À compter du 1er janvier 2028, la bonification vaut 481,26 €.")
    fiche = coder(t, "RES-2027-001", c, date(2027, 3, 1))
    version = tomllib.loads(fiche)["parametres"]["prime_bonification"]["versions"][0]
    assert version == {"debut": date(2028, 1, 1), "valeur": 481.26, "source": "RES-2027-001, article 2 bis, alinéa 1"}
    assert lire_changements(fiche, LOI, JOUR) == c
    assert coder(texte("Elle vaut 481,26 €."), 'R"', c, date(2027, 3, 1)).count("2027-03-01") == 1
    with pytest.raises(Irregularite, match="ne dit pas"):
        coder(texte("Elle vaut 400 €."), "RES-2027-001", c, date(2027, 3, 1))


def test_the_law_reads_a_file_written_here(tmp_path):
    for source in (PRIME, TRANCHE):
        c = lire_changements(source, LOI, JOUR)
        (tmp_path / "x.toml").write_text(en_toml("Essai", c, JOUR, "x"), encoding="utf-8")
        apres = loi_du_pays("fr", tmp_path / "x.toml")
        assert getattr(apres, c[0].genre)[c[0].code].au(JOUR).contenu == c[0].apres


def test_dates():
    assert date_ecrite(texte("Le 1er mars 2028."), "2 bis") == date(2028, 3, 1)
    assert date_ecrite(texte("Du 1er mars 2028 au 2 mars 2029."), "2 bis") is None
    assert date_ecrite(texte("Le 31 février 2028."), "2 bis") is None


def test_formulas_and_unknown_rules_are_refused():
    for fiche, message in (
        ('[regles.x]\nnom = "x"', "réécrit des règles"),
        ("[[parametres.inconnu.versions]]\nvaleur = 1", "inconnue"),
        ('[[parametres.rsa_base.versions]]\nvaleur = "x"', "pas lisible"),
        ("[[baremes.impot_revenu.versions]]\ntranches = 3", "pas lisible"),
        ("[parametres]\nrsa_base = 3", "mal écrite"),
        ("x = ", "pas lisible"),
    ):
        with pytest.raises(Irregularite, match=message):
            lire_changements(fiche, LOI, JOUR)
