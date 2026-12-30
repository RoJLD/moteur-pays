from datetime import date

import pytest

from modules.dette_publique.scenarios import charger_pack
from packs.format import ICI, lire_pack, pays

INSTITUTIONS = """
[echelons.local]
nom = "Local"
rang = 1
[natures.ville]
nom = "Ville"
[acteurs.port]
nom = "Port"
nature = "ville"
echelon = "local"
"""
JEU = '\n[jeux.budget]\nnom = "Budget"\nsource = "Délibération"\netape = "vote"\nfichier = "budget.csv"\n'


@pytest.mark.parametrize("code", pays())
def test_every_country_pack_is_sound(code):
    pack, moteur = lire_pack(ICI / code), charger_pack(code)
    assert pack.erreurs() == []
    assert (pack.nom, pack.monnaie) == (moteur.NOM, moteur.MONNAIE)
    assert pack.jeux["comptes_nationaux"].ecritures


def test_every_country_of_the_engine_has_a_pack_file():
    assert pays() == sorted(p.parent.name for p in ICI.glob("*/pack.py"))


def test_an_institution_can_be_a_pack_of_its_own(tmp_path):
    (tmp_path / "institutions.toml").write_text(INSTITUTIONS, encoding="utf-8")
    (tmp_path / "budget.csv").write_text(
        "annee,de,vers,operation,montant,detail\n2026,S1M,port,D29,1.5,Taxe foncière\n2026,port,S1M,D1,1.2,\n", encoding="utf-8"
    )
    (tmp_path / "pack.toml").write_text(
        'format = 1\nnom = "Port"\nmonnaie = "€"\nparent = "fr"\ninstitutions = ["institutions.toml"]\n' + JEU, encoding="utf-8"
    )
    pack = lire_pack(tmp_path)
    assert pack.erreurs() == [] and pack.jeux["budget"].solde({"port"}, 2026) == pytest.approx(0.3)
    assert [x.detail for x in pack.jeux["budget"].ecritures] == ["Taxe foncière", None]


@pytest.mark.parametrize("texte, attendu", [("format = 2", "not supported"), ("format = 1\ncouleur = 'bleu'", "unknown field")])
def test_an_unreadable_pack_is_refused(tmp_path, texte, attendu):
    (tmp_path / "pack.toml").write_text(texte, encoding="utf-8")
    with pytest.raises(ValueError, match=attendu):
        lire_pack(tmp_path)


@pytest.mark.parametrize("code", ["fr", "us"])
def test_a_described_country_ties_its_institutions_to_its_accounts(code):
    pack = lire_pack(ICI / code)
    jeu = pack.jeux["comptes_nationaux"]
    niveaux = {a.secteur for a in pack.institutions.acteurs.values()} - {None}
    assert {x for x in niveaux if x.startswith("S131")} == {x.de for x in jeu.ecritures if x.de.startswith("S131")}
    assert not [x for x in pack.institutions.lacunes() if "sans source" in x]
    sans_secteur = {a.nature for c, a in pack.institutions.acteurs.items() if pack.institutions.secteur_de(c) is None}
    # The place of these bodies in the accounts is not published by name, or is split between sectors.
    assert sans_secteur <= {"operateur", "conseil", "institution_financiere"}


def test_who_handled_jobseekers_in_france_depends_on_the_day():
    fr = lire_pack(ICI / "fr").institutions
    assert "pole_emploi" in fr.au(date(2023, 6, 1)).acteurs and "france_travail" not in fr.au(date(2023, 6, 1)).acteurs
    assert "pole_emploi" not in fr.au(date(2026, 1, 1)).acteurs and "france_travail" in fr.au(date(2026, 1, 1)).acteurs
    assert fr.a_competence("departements", "colleges", date(2026, 1, 1))
    assert not fr.a_competence("communes", "colleges", date(2026, 1, 1))
