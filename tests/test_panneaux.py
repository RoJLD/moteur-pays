import copy
import json
import subprocess

import pytest

from ecran import panneaux
from ecran.carte import ICI, NIVEAUX, erreurs
from packs.fr.a_part import DOSSIER, reglages


@pytest.fixture(scope="module")
def public():
    return NIVEAUX["public"]()["panneaux"]


@pytest.fixture(scope="module")
def monde():
    return NIVEAUX["monde"]()


def test_every_tax_break_is_shown_with_its_amount_or_what_is_said_instead(public):
    lues, vues = DOSSIER.lire_table("niches"), public["niches"]["lignes"]
    assert len(vues) == len(lues) > 400
    signes = {x["nom"] for x in reglages()["panneaux"]["niches"]["signes"].values()}
    assert all(isinstance(x[1], float) or x[1] in signes for x in vues)
    total = sum(x[1] for x in vues if isinstance(x[1], float))
    assert total == pytest.approx(sum(x[1] for x in public["niches"]["resume"][1]))


def test_no_grant_is_lost_between_the_list_and_its_total(public):
    p, seuil = public["associations"], reglages()["panneaux"]["associations"]["seuil"]
    total = sum(float(x["montant"]) for x in DOSSIER.lire_table("associations")) / 1e9
    assert sum(x[1] for x in p["resume"][1]) == pytest.approx(total, abs=1e-4)
    assert 0.9 * total < sum(x[1] for x in p["lignes"]) < total
    assert min(x[1] for x in p["lignes"]) >= seuil / 1e9 - 1e-6


def test_every_gap_between_two_sources_is_given_and_read(monde):
    regles = reglages()["panneaux"]["ecarts"]
    for annee, x in monde["panneaux"]["ecarts"]["par_annee"].items():
        assert len(x["lignes"]) == len(regles["lignes"]), annee
        for nom, bdp, comptes, ecart, lecture in x["lignes"]:
            assert ecart == pytest.approx(bdp - comptes, abs=2e-4), (annee, nom)
            assert lecture


# One line with a known gap each year; the last year is the one read. The other line, when given, is its possible other half.
@pytest.mark.parametrize(
    ("ecarts", "autre", "attendu"),
    [
        ([3, 3, 3, 3, 0.05], None, "accord"),
        ([0, 0, 0, 0, 3], None, "revision"),
        ([3, 3, 3, 3, 3], None, "durable"),
        ([3, -3, 3, 3, 3], None, "inexplique"),
        ([3], None, "inexplique"),
        ([3, 3, 3, 3, 3], -2.9, "compense"),
        ([3, 3, 3, 3, 3], -0.5, "durable"),
        ([3, 3, 3, 3, 3], 2.9, "durable"),
    ],
)
def test_a_gap_is_read_from_the_figures_alone(ecarts, autre, attendu):
    p = copy.deepcopy(reglages()["panneaux"]["ecarts"])
    p["lignes"] = {"a": {"nom": "A", "avec": "b"}, "b": {"nom": "B", "avec": "a"}}
    p["regles"] |= {"accord": 0.1, "accord_part": 0.0, "compense": 0.6, "recul": 4}
    debut = 2026 - len(ecarts)
    lues = {debut + i: {"a": (100 + e, 100)} for i, e in enumerate(ecarts)}
    if autre is not None:
        lues[2025]["b"] = (50 + autre, 50)
    lecture = panneaux.expliquer(p, lues, 2025, "a")
    assert lecture.startswith(p["textes"][attendu].partition("{")[0])


def test_the_first_years_are_read_with_those_that_follow():
    p = copy.deepcopy(reglages()["panneaux"]["ecarts"])
    p["lignes"] = {"a": {"nom": "A"}}
    lues = {a: {"a": (103, 100)} for a in range(2015, 2020)}
    assert panneaux.expliquer(p, lues, 2015, "a").startswith(p["textes"]["durable"].partition("{")[0])


def test_a_broken_table_stops_the_page(monde):
    faux = copy.deepcopy(monde["panneaux"])
    faux["ecarts"]["par_annee"][2025]["lignes"][0] = ["trop court"]
    faux["ecarts"]["par_annee"][2025]["lignes"][1][0] = {"t": "Biens", "n": "nulle_part"}
    trouvees = [x for x in erreurs({"monde": monde | {"panneaux": faux}}) if "tableau" in x]
    assert len(trouvees) == 2


def test_a_search_ignores_accents_and_wants_every_word(public, tmp_path):
    script = (
        (ICI / "panneaux.js").read_text(encoding="utf-8")
        + "const plat=s=>s.normalize('NFD').replace(/\\p{M}/gu,'').toLowerCase();"
        + f"const l={json.dumps(public['niches']['lignes'])};"
        + "console.log(JSON.stringify([filtrerPanneau(l,'credit RECHERCHE',plat).length,filtrerPanneau(l,'',plat).length,"
        + "filtrerPanneau(l,'credit zzzz',plat).length]))"
    )
    (tmp_path / "essai.js").write_text(script, encoding="utf-8")
    trouvees, toutes, aucune = json.loads(subprocess.run(["node", tmp_path / "essai.js"], capture_output=True, check=True).stdout)
    assert 0 < trouvees < toutes == len(public["niches"]["lignes"])
    assert aucune == 0


def test_social_security_as_executed_leads_to_its_planned_detail():
    familles = NIVEAUX["service"]()["familles"]
    reelle = familles["securite_sociale"]
    assert not reelle.get("prevu") and len(reelle["membres"]) == 6
    maladie = next(m for m in reelle["membres"] if m[0] == "branche_maladie")
    assert maladie[4] == "branches:branche_maladie"
    assert maladie[5] == [246_700_000, 262_600_000]


# The result each body publishes for 2025, in thousands of euros, and how finely its amounts are rounded.
@pytest.mark.parametrize(
    ("famille", "resultat", "arrondi"),
    [("chomage", -22_600, 200), ("retraites_complementaires", 1_400_000, 1), ("ircantec", 1_100_000, 100_000), ("rafp", 0, 1)],
)
def test_other_social_schemes_meet_the_result_they_publish(famille, resultat, arrondi):
    f = NIVEAUX["service"]()["familles"][famille]
    (membre,) = f["membres"]
    solde = sum(m if li["cote"] == "entre" else -m for li, m in zip(f["lignes"], membre[5], strict=True))
    assert solde == pytest.approx(resultat, abs=arrondi)
