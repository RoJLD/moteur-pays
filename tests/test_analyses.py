"""Poverty, departments, branches and worlds: the simulator page must find what the command line finds."""

import re

import pytest

from ecran.analyses import PRIX_CARBONE
from ecran.construire import ICI
from modules.equilibre.lecture import comparaisons, essayer
from modules.equilibre.modele import Choc, lire_choix
from modules.foyers.cout import cinquiemes
from modules.foyers.niveaux import comparer
from modules.foyers.pauvrete import controles as controles_pauvrete
from modules.menages.effets import Part
from modules.prospective.lecture import controles as controles_mondes
from modules.prospective.lecture import reforme as dans_les_mondes
from modules.reformes.reforme import RACINE, chiffree, lire_reforme
from modules.territoires.lecture import ANNEE_BRANCHES, argent, carbone, depuis_fichier, effets, grouper, periodes, region
from tests.test_simulateur import ESSAIS, besoin_de_node, donnees, node, reforme_js  # noqa: F401

REFORMES = RACINE / "reformes"
REGLES = ("prime-doublee.toml", "tranche-a-14.toml")


@besoin_de_node
@pytest.mark.parametrize("regle", REGLES)
def test_the_page_finds_the_same_poverty(donnees, tmp_path, regle):  # noqa: F811
    chemin = REFORMES / "regles" / regle
    (tmp_path / "essai.toml").write_text(
        f'nom = "E"\nhypothese = "A"\necrite_le = 2026-12-26\nregles = ["{chemin}"]\n', encoding="utf-8"
    )
    js = node(
        "(g => ({x: changerNiveaux(D, g), q: lireFoyers(D).map(m => m.cinquieme ?? null)}))(chiffrerRegles(D, C).gains)",
        D=donnees,
        C=reforme_js(lire_reforme(tmp_path / "essai.toml"))["regles"],
    )
    x, vu = comparer("fr", chemin), js["x"]
    assert js["q"] == list(cinquiemes("fr"))
    assert vu["par_dixieme"] == pytest.approx(x.par_dixieme, abs=0.01)
    assert (vu["seuil_fixe"], vu["ailleurs"]) == pytest.approx((x.seuil_fixe, x.ailleurs), abs=1e-6)
    for a, b in ((vu["avant"], x.avant), (vu["apres"], x.apres)):
        assert (a["mediane"], a["pauvrete"], a["pauvres"], a["gini"]) == pytest.approx(
            (b.mediane, b.pauvrete, b.pauvres, b.gini), abs=1e-4
        )
        assert a["par_type"] == pytest.approx(b.par_type, abs=1e-4)


@besoin_de_node
def test_the_page_finds_the_same_money_and_jobs_in_each_place(donnees, tmp_path):  # noqa: F811
    (tmp_path / "essai.toml").write_text(ESSAIS, encoding="utf-8")
    chemins = [*sorted(REFORMES.glob("*.toml")), tmp_path / "essai.toml"]
    calcul = """R.map(m => { const q = achatsPublics(D, m), a = argentParDepartement(D, m);
        return {q, tous: lieux(D, a, q?.departements), regions: lieux(D, a, q?.departements, true)}})"""
    lus = node(calcul, D=donnees, R=[reforme_js(chiffree(lire_reforme(c))[0])["mesures"] for c in chemins])
    for chemin, js in zip(chemins, lus, strict=True):
        parts, choc, _ = depuis_fichier(chemin)
        tous = effets(argent(parts), choc)
        assert (js["q"] is None) == (choc == Choc())
        for attendus, vus in ((tous, js["tous"]), (grouper(tous, region), js["regions"])):
            for a, b in zip(attendus, vus, strict=True):
                assert (a.nom, b["argent"]) == (b["nom"], pytest.approx(a.argent, abs=0.05))
                assert 100 * b["emplois"] / b["emplois_depart"] == pytest.approx(a.part_des_emplois, abs=0.01)
                assert 100 * b["argent"] / b["revenu"] == pytest.approx(a.part_du_revenu, abs=1e-4)


@besoin_de_node
@pytest.mark.parametrize(("depense", "investissement"), [(3.0, 0.0), (-1.0, 2.0), (-3.0, 3.0), (0.4, 0.0)])
def test_the_curve_drawn_for_public_purchases_stays_close_to_the_model(donnees, depense, investissement):  # noqa: F811
    m = [
        {"levier": k, "montant": -x, "debut": 2027, "annees": 1, "fin": None, "part": "actuelle"}
        for k, x in (("fonctionnement", depense), ("investissement", investissement))
    ]
    js, q = (
        node("achatsPublics(D, M)", D=donnees, M=m),
        essayer("fr", lire_choix(), Choc(depense=depense, investissement=investissement), ANNEE_BRANCHES),
    )
    assert js["production"] == pytest.approx([100 * (x - 1) for x in q.production], abs=0.06)
    assert js["emplois"] == pytest.approx([100 * (x - 1) for x in q.emplois], abs=0.06)


@besoin_de_node
def test_the_page_finds_the_same_carbon_tax(donnees):  # noqa: F811
    for rendu in (False, True):
        js = node(
            "P.map(p => lieux(D, carboneParDepartement(D, p, R), D.territoires.taxes[p].departements))",
            D=donnees,
            P=PRIX_CARBONE,
            R=rendu,
        )
        for prix, vus in zip(PRIX_CARBONE, js, strict=True):
            for a, b in zip(effets(carbone(prix, rendu), Choc(carbone=float(prix))), vus, strict=True):
                assert b["argent"] == pytest.approx(a.argent, abs=0.01)
                assert b["emplois"] == pytest.approx(a.emplois, abs=1)


@besoin_de_node
@pytest.mark.parametrize("nom", ["prime-doublee", "tva-contre-prime"])
def test_the_page_finds_the_same_effort_in_every_world(donnees, nom):  # noqa: F811
    chemin = REFORMES / f"{nom}.toml"
    mesures = reforme_js(chiffree(lire_reforme(chemin))[0])["mesures"]
    js = node("dansChaqueMonde(D, parNaissance(D, M).dette)", D=donnees, M=mesures)
    for x, (dette, sans, avec) in zip(js, dans_les_mondes(chemin)[1].values(), strict=True):
        assert x["dette_avec"] - x["dette"] == pytest.approx(dette, abs=0.15)
        assert (x["effort"], x["effort_avec"]) == pytest.approx((sans, avec), abs=0.02)


def test_a_share_chosen_group_by_group_is_the_same_money_everywhere():
    egal = Part("prestations", 1.0, (1.0,) * 5)
    assert sum(argent([egal])) == pytest.approx(sum(argent([Part("prestations", 1.0)])))


def test_the_limits_written_beside_the_results_are_true():
    """The page says how many checks hold. Whoever moves a model must move the sentence."""
    page = re.sub(r"\s+", " ", (ICI / "simulateur.html").read_text(encoding="utf-8"))
    tenus = lambda l: f"{sum(c.tenu for c in l)} contrôles sur {len(l)}"
    for nom, controles in (("pauvrete", controles_pauvrete()), ("branches", comparaisons()), ("mondes", controles_mondes())):
        limites = re.search(rf'id="limites-{nom}".*?</ul>', page)
        assert limites, nom
        phrase = "Un seul des 2 contrôles" if (sum(c.tenu for c in controles), len(controles)) == (1, 2) else tenus(controles)
        assert phrase in limites[0], (nom, phrase)
    bons = [p.bon_sens for p in periodes()]
    assert (
        f"{min(bons)} à {max(bons)} départements sur {periodes()[0].departements}"
        in re.search(r'id="limites-lieux".*?</ul>', page)[0]
    )
