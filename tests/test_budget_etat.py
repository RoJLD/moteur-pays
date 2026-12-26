from datetime import date

import pytest

from packs.format import ICI, lire_pack
from packs.fr import budget_etat
from socle.grand_livre import par, somme

ETAPES = {
    "budget_execute_2024": "execution_2024_cp",
    "budget_vote_2025": "lfi_2025_cp_ou_prevision_2025_si_depense_fiscale",
    "budget_projet_2026": "plf_2026_cp_ou_prevision_2026_si_depense_fiscale",
}


@pytest.fixture(scope="module")
def fr():
    return lire_pack(ICI / "fr")


def test_the_generated_files_come_from_the_extracts():
    for nom, texte in budget_etat.fichiers().items():
        assert (budget_etat.DOSSIER.racine / nom).read_text(encoding="utf-8") == texte, nom


def test_no_credit_of_the_2025_bill_is_lost(fr):
    publie = sum(float(x["credit_de_paiement"] or 0) for x in budget_etat.DOSSIER.lire_table("plf_2025_depenses"))
    depenses = [x for x in fr.jeux["budget_projet_2025"].ecritures if x.programme]
    assert somme(depenses) == pytest.approx(publie / 1e6, abs=0.1)
    general = [x for x in depenses if fr.programmes.lignee(x.programme)[-1] == "BG"]
    assert somme(general) == pytest.approx(594_036, abs=1)


@pytest.mark.parametrize("jeu, colonne", ETAPES.items())
def test_no_programme_is_lost_at_any_stage(fr, jeu, colonne):
    lignes = budget_etat.DOSSIER.lire_table("credits_2024_2026")
    publie = sum(float(x[colonne] or 0) for x in lignes if x["type_depense"] == "Crédits budgétaires" and x["numero_programme"])
    assert somme(x for x in fr.jeux[jeu].ecritures if x.programme) == pytest.approx(publie / 1e6, abs=0.1)


def test_every_programme_that_is_spending_has_a_function(fr):
    hors_champ = set(budget_etat.DOSSIER.toml("fonctions.toml")["hors_champ"])
    programmes = {c for c in fr.programmes.postes if fr.programmes.niveau(c) == 3}
    assert hors_champ.isdisjoint(fr.fonctions.parts) and hors_champ | set(fr.fonctions.parts) == programmes


def test_each_operator_has_a_leading_ministry_and_is_paid_by_ministries(fr):
    i = fr.institutions
    pilotes = {r.vers for r in i.relations if r.type == "chef_de_file"}
    for jeu in ("operateurs_vote_2026", "operateurs_projet_2027"):
        assert {x.vers for x in fr.jeux[jeu].ecritures} <= pilotes
        assert {i.acteurs[x.de].nature for x in fr.jeux[jeu].ecritures} <= {"ministere", "organe"}
    premier = next(iter(par(fr.jeux["operateurs_vote_2026"].ecritures, "vers")))
    assert (premier, i.acteurs[premier].nombre) == ("universites_et_assimiles", 71)


def test_an_operator_can_be_opened_from_its_ministry(fr):
    jour = fr.institutions.au(date(2026, 6, 1))
    assert ("a pour ministère chef de file", "ministere_superieur") in jour.liens("cnrs")
