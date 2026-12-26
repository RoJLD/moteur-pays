from datetime import date

import pytest

from packs.format import ICI, lire_pack
from packs.fr import local
from socle.grand_livre import par, somme

FINANCEMENT = {"F4", "F5"}


@pytest.fixture(scope="module")
def fr():
    return lire_pack(ICI / "fr")


def test_the_generated_files_come_from_the_extracts():
    textes, _ = local.categories()
    for nom, texte in textes.items():
        assert (local.DOSSIER.racine / nom).read_text(encoding="utf-8") == texte, nom
    for dossier in local.COMMUNES.iterdir():
        for nom, texte in local.commune(dossier.name).items():
            assert (dossier / nom).read_text(encoding="utf-8") == texte, nom


def test_almost_no_money_is_left_without_a_rule(fr):
    _, restes = local.categories()
    for qui, comptes in restes.items():
        depenses = somme(fr.jeux[f"{qui}_{local.ANNEE}"].depenses({qui}, local.ANNEE))
        assert sum(abs(v) for v in comptes.values()) / 1e6 < 0.002 * depenses, comptes


def test_the_state_grant_to_municipalities_matches_the_published_one(fr):
    # 12,657 million euros: the sum of `dgf` in « Comptes individuels des communes (fichier global) 2025 », Paris receiving none.
    jeu = fr.jeux["communes_2025"]
    assert par(jeu.ecritures, "detail")["Dotation globale de fonctionnement"] == pytest.approx(12_657, abs=3)


def test_both_sides_of_the_largest_local_transfer_agree(fr):
    """What the intermunicipal bodies say they pay and what the municipalities say they receive come from separate books."""
    verse = par(fr.jeux["intercommunalites_2025"].depenses({"intercommunalites"}, 2025), "detail")
    recu = par(fr.jeux["communes_2025"].recettes({"communes"}, 2025), "detail")
    nom = "Attribution de compensation"
    assert verse[nom] == pytest.approx(recu[nom], rel=0.05)


def test_a_municipality_is_a_pack_of_its_own():
    angers = lire_pack(local.COMMUNES / "angers")
    assert angers.erreurs() == []
    jeu = angers.jeux["budget"]
    # 252.6 million of current spending are published for Angers, of which 24.2 are internal entries that pay nobody.
    courantes = [x for x in jeu.depenses({"angers"}, 2025) if x.operation not in FINANCEMENT | {"P5", "NP", "D9"}]
    assert somme(courantes) == pytest.approx(252.6 - 24.2, abs=1)
    sans_fonction = somme(x for x in jeu.depenses({"angers"}, 2025) if x.fonction is None and x.operation not in FINANCEMENT)
    assert sans_fonction < 0.05 * somme(jeu.depenses({"angers"}, 2025))
    assert angers.institutions.a_competence("angers", "ecoles", date(2025, 6, 1))
