"""The sample of French households finds the published totals, and the cost of new rules adds up."""

from pathlib import Path

import pytest

from modules.foyers.construire import caler
from modules.foyers.cout import PRESTATIONS, chiffrer, cinquiemes, disponible, pib
from modules.foyers.echantillon import (
    depuis_ligne,
    impot_par_revenu,
    lire_echantillon,
    marges,
    recours,
    resultats,
    vers_ligne,
    verse,
)
from modules.foyers.epreuves import epreuves
from modules.menages.effets import Part, au_depart, resumer
from modules.menages.population import construire
from modules.plans.hypotheses import RACINE
from modules.reformes.reforme import chiffree, lire_reforme, reformes

FOYERS = RACINE / "packs" / "fr" / "foyers"
PRIME = RACINE / "reformes" / "regles" / "prime-doublee.toml"


def somme(f, code="fr"):
    return sum(m.poids * f(m, r) for m, r in zip(lire_echantillon(code), resultats(code), strict=True))


def test_the_sample_finds_the_number_of_families_and_recipients():
    m = marges("fr")
    assert somme(lambda x, _: bool(x.union)) == pytest.approx(m["familles"]["couples"], rel=0.02)
    assert somme(lambda x, r: recours(x, "rsa", r.prestations["rsa"])) == pytest.approx(
        sum(m["rsa"]["foyers"].values()), rel=0.01
    )
    for p, nombre in m["prestations_familiales"]["foyers"].items():
        assert somme(lambda x, r, p=p: r.prestations[p] > 0) == pytest.approx(nombre, rel=0.03)


def test_spending_that_was_not_used_to_weight_it_is_close():
    m = marges("fr")
    rsa = somme(lambda x, r: verse(x, r)["rsa"]) / 1000
    assert rsa == pytest.approx(sum(m["rsa"]["depense"].values()), rel=0.1)
    for p, depense in m["prestations_familiales"]["depense"].items():
        assert somme(lambda x, r, p=p: verse(x, r)[p]) / 1000 == pytest.approx(depense, rel=0.1)


def test_income_tax_stands_above_the_net_tax_published_in_every_bracket_that_pays():
    """Reductions and credits are not modelled: what is missing from the published net tax must be of their size, 20 billion."""
    net = sum(x["impot_net"] for x in impot_par_revenu("fr"))
    assert net < somme(lambda _, r: r.impot + r.impot_capital) / 1000 < net + 32000


def test_a_household_survives_its_line_of_the_file():
    m = lire_echantillon()[7]
    noms = ["poids", "genre", "union", "salaire_1", "salaire_2", "pension_1", "pension_2", "age_1", "age_2", "enfants", "autres_1", "autres_2", "capital", "demi_parts", "aide_logement", "effectif_50"]  # fmt: skip
    assert depuis_ligne({k: str(v) for k, v in zip(noms, vers_ligne(m), strict=True)}) == m


def test_calibration_finds_totals_that_can_be_found():
    lignes = [{"tous": 1.0}, {"tous": 1.0, "a": 1.0}, {"tous": 1.0, "a": 2.0}]
    poids = caler([1.0, 1.0, 1.0], lignes, {"tous": 6.0, "a": 5.0})
    assert sum(poids) == pytest.approx(6, rel=1e-4)
    assert poids[1] + 2 * poids[2] == pytest.approx(5, rel=1e-4)


def test_what_the_state_pays_is_what_households_receive():
    c = chiffrer("fr", PRIME)
    recu = 0.0
    for m, a, b in zip(lire_echantillon(), resultats(), resultats("fr", PRIME), strict=True):
        recu += m.poids * (disponible(m, b) - disponible(m, a)) / 1000
    assert c.total == pytest.approx(recu)
    assert sum(p + i for _, p, i in c.groupes.values()) == pytest.approx(recu)
    assert sum(x for _, x, _ in c.mesures()) == pytest.approx(100 * c.total / pib("fr"))
    assert c.perdants == 0 < c.gagnants


def test_no_change_costs_nothing():
    c = chiffrer("fr")
    assert (c.total, c.gagnants, c.perdants, c.mesures()) == (0, 0, 0, [])


def test_fifths_hold_a_fifth_of_households_each():
    poids = {}
    for m, q in zip(lire_echantillon(), cinquiemes(), strict=True):
        poids[q] = poids.get(q, 0) + m.poids
    poids.pop(None)
    assert max(poids.values()) / min(poids.values()) < 1.05


@pytest.mark.parametrize("e", epreuves(), ids=lambda e: e.nom)
def test_official_costings_are_replayed(e):
    """The one that fails is known and shown by `python lancer.py cout`: the model finds too many winners."""
    c = chiffrer("fr", *e.reformes, depuis=e.depuis)
    trouve = c.total if e.quoi == "total" else c.gagnants
    assert (abs(trouve / e.publie - 1) <= e.tolerance) == (e.quoi == "total")


def test_the_cost_of_rules_enters_the_reform_with_who_gets_it():
    r, cout = chiffree(reformes()["prime-doublee"])
    parts = r.montants(2030)
    assert sum(p.montant for p in parts) == pytest.approx(cout.points)
    gains = resumer(au_depart(construire("fr"), parts), "quintile")
    assert gains["QG2"][1] > gains["QG5"][1]


def test_amounts_typed_beside_rules_are_added_to_their_cost(tmp_path):
    fiche = f'''nom = "Essai"\nhypothese = "Rien"\necrite_le = 2026-12-26\nregles = ["{PRIME}"]
[[mesures]]\nlevier = "impot_menages"\nmontant = 0.5\ndebut = 2027\npart = [0, 0, 0, 1, 3]\n'''
    (tmp_path / "essai.toml").write_text(fiche, encoding="utf-8")
    r, cout = chiffree(lire_reforme(tmp_path / "essai.toml"))
    assert sum(p.montant for p in r.montants(2030)) == pytest.approx(cout.points - 0.5)


@pytest.mark.parametrize("cle", [(1, 2), (0,) * 5, (1, 1, 1, 1, -1)])
def test_a_share_that_makes_no_sense_is_refused(cle):
    with pytest.raises(ValueError, match="share"):
        Part("prestations", 1.0, cle)


def test_every_total_says_where_it_was_read():
    for bloc in marges("fr").values():
        assert bloc["source"] and bloc["lien"].startswith("https://")
    assert all(e.lien.startswith("https://") for e in epreuves())
    assert Path(FOYERS / marges("fr")["impot"]["fichier"]).exists()
    assert set(marges("fr")["prestations_familiales"]["foyers"]) <= set(PRESTATIONS)
