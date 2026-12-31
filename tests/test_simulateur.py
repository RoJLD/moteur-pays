"""The simulator page computes a reform in the browser: it must find what the command line finds."""

import json
import re
import shutil
import subprocess

import pytest

from ecran.construire import ICI, construire_simulateur
from ecran.simulateur import donnees_simulateur, reforme_js
from modules.circuit.boucle import boucler, lien
from modules.circuit.trimestre import RYTHMES, reperes
from modules.menages.effets import apres_reactions, au_depart, economie, perdants, resumer
from modules.menages.population import construire
from modules.reformes.reforme import (
    RACINE,
    activite,
    activite_trimestrielle,
    anticipee,
    chiffree,
    lire_reforme,
    reformes,
    selon_la_naissance,
    selon_les_ecoles,
)
from modules.regles.cas_types import FOYER, JOUR, calculer, lire_cas_types, loi_du_pays
from modules.regles.formules import arrondi, tronque

SCRIPTS = ("moteur.js", "plans.js", "regles.js", "foyers.js", "simulateur.js", "analyses.js")
besoin_de_node = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


def node(calcul: str, **valeurs):
    code = "\n".join((ICI / x).read_text(encoding="utf-8") for x in SCRIPTS)
    code += "".join(f"\nconst {k}={json.dumps(v, default=str)};" for k, v in valeurs.items())
    sortie = subprocess.run(
        ["node", "-"], input=f"{code}\nconsole.log(JSON.stringify({calcul}))", capture_output=True, text=True, check=True
    )
    return json.loads(sortie.stdout)


@pytest.fixture(scope="module")
def donnees():
    return donnees_simulateur()


ESSAIS = """
nom = "Essai"
hypothese = "Aucune."
ecrite_le = 2026-12-26
[[mesures]]
levier = "pensions"
montant = 0.7
debut = 2028
annees = 4
[[mesures]]
levier = "patrimoine"
montant = 0.4
debut = 2030
[[mesures]]
levier = "fonctionnement"
montant = -0.6
debut = 2027
annees = 2
fin = 2031
[[mesures]]
levier = "impot_societes"
montant = -0.3
debut = 2029
"""


@besoin_de_node
def test_the_page_finds_the_same_activity_debt_and_households(donnees, tmp_path):
    (tmp_path / "essai.toml").write_text(ESSAIS, encoding="utf-8")
    essais = [r for r in reformes().values() if r.plan.mesures] + [lire_reforme(tmp_path / "essai.toml")]
    calcul = """R.map(m => { const r = reformer(D, m); return {...r,
        quintiles: resumerGroupes(D, r.apres, 0), types: resumerGroupes(D, r.depart, 1), parts: gagnantsPerdants(D, r.apres),
        naissances: parNaissance(D, m),
        ecoles: Object.fromEntries(D.ecoles.map(e => [e.nom, lireParEcole(D, m, e).at(-1)]))}})"""
    lus = node(calcul, D=donnees, R=[reforme_js(r)["mesures"] for r in essais])
    pop = construire("fr")
    for r, js in zip(essais, lus, strict=True):
        annees, etats = activite(r)
        fort = boucler("fr", etats, lien("haut"))[-1]
        assert (js["haut"]["taux"], js["haut"]["frein"]) == pytest.approx((fort.taux, fort.frein), abs=1e-6)
        for e, b, x in zip(etats, boucler("fr", etats), js["activite"], strict=True):
            for champ in ("emploi", "prix_consommation", "solde_public"):
                assert x[champ] == pytest.approx(getattr(e, champ), abs=1e-6)
            assert x["annee"] == b.annee
            assert [x[c] for c in ("pib", "dette", "taux", "frein")] == pytest.approx([b.pib, b.dette, b.taux, b.frein], abs=1e-6)
        anticipe = [(x["pib_dsge"], x["emploi_dsge"]) for x in js["activite"]]
        assert [v for x in anticipe for v in x] == pytest.approx([v for x in anticipee(r) for v in x], abs=1e-6)
        parts = r.montants(annees[-1])
        depart, apres = au_depart(pop, parts), apres_reactions(pop, economie(pop), etats[-1], parts)
        assert js["cout"] == pytest.approx(sum(p.montant for p in parts), abs=1e-9)
        assert js["services"] == pytest.approx([e.services for e in depart], abs=0.01)
        for k, v in resumer(apres, "quintile").items():
            assert js["quintiles"][k] == pytest.approx(v, abs=1e-3)
        for k, v in resumer(depart, "type").items():
            assert js["types"][k] == pytest.approx(v, abs=1e-3)
        assert js["parts"] == pytest.approx(perdants(apres))
        effets, points = selon_la_naissance(r)
        assert js["naissances"]["effets"] == pytest.approx(list(effets.values()), rel=0.01, abs=20)
        assert js["naissances"]["dette"] == pytest.approx(points, abs=0.1)
        for nom, v in selon_les_ecoles(r).items():
            assert js["ecoles"][nom] == pytest.approx(v, abs=1e-9)


@besoin_de_node
def test_the_page_finds_the_same_quarters_and_landmarks(donnees, tmp_path):
    (tmp_path / "essai.toml").write_text(ESSAIS, encoding="utf-8")
    essais = [r for r in reformes().values() if r.plan.mesures] + [lire_reforme(tmp_path / "essai.toml")]
    calcul = "R.map(m => { const t = parTrimestre(D, m); return {...t, reperes: reperesDe(t.series.pib)} })"
    for r, js in zip(essais, node(calcul, D=donnees, R=[reforme_js(r)["mesures"] for r in essais]), strict=True):
        for rythme in RYTHMES:
            debut, etats = activite_trimestrielle(r, rythme)
            assert js["debut"] == debut
            for champ in ("pib", "emploi", "prix_consommation", "solde_public"):
                lu = js["series"][champ + ("" if rythme == "central" else f"_{rythme}")]
                assert lu == pytest.approx([getattr(e, champ) for e in etats], abs=1e-6)
            if rythme == "central":
                attendu = reperes([e.pib for e in etats])
                assert (js["reperes"]["sommet"], js["reperes"]["moitie"], js["reperes"]["bascule"]) == (
                    attendu.sommet, attendu.moitie, attendu.bascule,
                )  # fmt: skip


@besoin_de_node
@pytest.mark.parametrize("reforme", [None, "prime-doublee.toml", "tranche-a-14.toml"])
def test_the_page_applies_the_same_rules(donnees, reforme):
    fichiers = [RACINE / "reformes" / "regles" / reforme] if reforme else []
    loi = loi_du_pays("fr", *fichiers)
    change = {"parametres": {}, "baremes": {}}
    if reforme:
        change = {
            "parametres": {k: t.au(JOUR).contenu for k, t in loi.parametres.items()},
            "baremes": {k: t.au(JOUR).contenu for k, t in loi.baremes.items()},
        }
    calcul = """Object.fromEntries(Object.entries(D.cas_types).map(([k, c]) => {
        const p = personnesDe(D.loi, c), v = calculerFoyer(D.loi, C, p, foyerDe(c));
        return [k, Object.fromEntries(Object.entries(D.loi.regles).map(([n, r]) =>
            [n, r.entite === "foyer" ? [+v(n, "foyer")] : p.map((_, i) => +v(n, i))]))]}))"""
    lus = node(calcul, D=donnees, C=change)
    for code, cas in lire_cas_types("fr").items():
        c = calculer(loi, cas)
        gens = [q for q, e in c.situation.entites.items() if e == "individu"]
        for nom, regle in loi.regles.items():
            attendu = [float(c.valeur(nom, q)) for q in ([FOYER] if regle.entite == "foyer" else gens)]
            assert lus[code][nom] == pytest.approx(attendu, abs=1e-6), (code, nom)


@besoin_de_node
@pytest.mark.parametrize("reforme", ["prime-doublee.toml", "tranche-a-14.toml"])
def test_the_page_finds_the_same_cost_of_new_rules(donnees, tmp_path, reforme):
    chemin = RACINE / "reformes" / "regles" / reforme
    texte = f'nom = "Essai"\nhypothese = "Aucune."\necrite_le = 2026-12-26\nregles = ["{chemin}"]\n'
    (tmp_path / "essai.toml").write_text(texte, encoding="utf-8")
    ecrite = lire_reforme(tmp_path / "essai.toml")
    r, cout = chiffree(ecrite)
    js = node("(c => ({...c, r: reformer(D, c.mesures)}))(chiffrerRegles(D, C))", D=donnees, C=reforme_js(ecrite)["regles"])
    assert js["postes"] == pytest.approx(cout.postes, abs=1e-3)
    assert (js["gagnants"], js["perdants"]) == pytest.approx((cout.gagnants, cout.perdants), abs=1e-3)
    annees, etats = activite(r)
    assert [x["pib"] for x in js["r"]["activite"]] == pytest.approx([b.pib for b in boucler("fr", etats)], abs=1e-6)
    pop, parts = construire("fr"), r.montants(annees[-1])
    assert js["r"]["depart"] == pytest.approx([e.argent for e in au_depart(pop, parts)], abs=0.01)
    apres = apres_reactions(pop, economie(pop), etats[-1], parts)
    assert js["r"]["apres"] == pytest.approx([e.argent for e in apres], abs=0.01)


@besoin_de_node
def test_the_page_rounds_like_the_law():
    cas = [(2.675, 0.01), (0.1 * 3, 0.1), (1234.5, 1), (-2.5, 1), (0.39985, 0.0001), (1e6 + 0.49, 1), (11600.999, 100)]
    lus = node("X.map(([x, p]) => [FONCTIONS.arrondi(x, p), FONCTIONS.tronque(x, p)])", X=cas)
    assert lus == [pytest.approx([arrondi(*x), tronque(*x)]) for x in cas]


def test_the_page_holds_its_data_and_calls_no_one():
    page = construire_simulateur().read_text(encoding="utf-8")
    assert "/*DONNEES*/null" not in page
    assert "/*MOTEUR*/" not in page
    assert set(re.findall(r'(?:src|href)="(https?://[^/"]+)', page)) <= {"https://fonts.googleapis.com"}
