import json
import shutil
import subprocess

import pytest

from ecran.carte import ICI, construire, donnees, erreurs
from packs.flux_publics import totaux_publies
from packs.fr.argent_public import CAISSES, UNION, niveau_public, par_taxe, recettes


@pytest.fixture(scope="module")
def public():
    return niveau_public()


def _net(niveau, annee, caisse, lecture, colonnes):
    """What reaches a middle node from these columns, less what leaves it for them."""
    noeuds, total = niveau["noeuds"], 0.0
    for de, vers, _, montant, *_ in niveau["flux"][annee]:
        autre = de if vers == caisse else vers if de == caisse else None
        if autre and noeuds[autre]["colonne"] in colonnes and noeuds[autre].get("lecture", lecture) == lecture:
            total += montant if vers == caisse else -montant
    return total


def test_the_page_is_complete():
    page = construire().read_text(encoding="utf-8")
    assert "/*DONNEES*/" not in page and "/*MOTEUR*/" not in page


def test_every_level_follows_the_format():
    niveaux = donnees()["niveaux"]
    assert erreurs(niveaux) == []
    de, _, operation, montant, *fin = niveaux["public"]["flux"][2024][0]
    niveaux["public"]["flux"][2024][0] = [de, "nulle_part", operation, -montant, *fin]
    assert len(erreurs(niveaux)) == 2


def test_the_named_taxes_add_up_to_the_published_total():
    v = recettes()
    for annee in range(2015, 2026):
        for secteur in CAISSES:
            obtenu = sum(x for (a, s, _), x in par_taxe().items() if (a, s) == (annee, secteur))
            assert obtenu == pytest.approx(v[annee, secteur, "AB"], abs=5), (annee, secteur)


def test_what_comes_in_is_what_goes_out(public):
    """Taxes come from one publication, spending from two others: nothing forces them to agree but the figures."""
    for lecture, x in public["lectures"].items():
        for annee in x["annees"]:
            for caisse in (*CAISSES, UNION):
                assert _net(public, annee, caisse, lecture, (0, 1, 2)) == pytest.approx(0, abs=0.01), (lecture, annee, caisse)


def test_the_map_spends_what_the_accounts_publish(public):
    lignes = [x for x in public["flux"][2025] if public["noeuds"][x[1]].get("lecture") == "nature"]
    hors = sum(x[3] for x in lignes)
    assert hors == pytest.approx(totaux_publies("fr")[2025, "S13", "D"] / 1e3, abs=0.02)


def _js(public, suite):
    code = (ICI / "carte.js").read_text(encoding="utf-8")
    code += f"\nconst V={json.dumps(public)},L=lireCarte(V,2024,'mission'),t=o=>Object.values(parUsage(o)).reduce((a,b)=>a+b,0);{suite}"
    return json.loads(subprocess.run(["node", "-"], input=code, capture_output=True, text=True, check=True).stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_a_reserved_tax_goes_to_its_purpose_and_the_others_to_the_pot(public):
    mobilite, tva = _js(
        public,
        "const a=suivre(L,['taxe_3000_L12']),b=suivre(L,['taxe_5111_L1']);"
        "console.log(JSON.stringify([[parUsage(a.suivi),t(a.prorata)],[t(b.suivi),t(b.prorata)]]))",
    )
    assert list(mobilite[0]) == ["dep_GF0405"] and mobilite[1] == 0
    assert mobilite[0]["dep_GF0405"] == pytest.approx(par_taxe()[2024, "S1313", "3000_L12"] / 1e3, abs=1e-3)
    assert tva[0] == 0 and tva[1] == pytest.approx(recettes()[2024, "S13", "5111_L1"] / 1e3, abs=0.01)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_what_pays_for_a_mission_adds_up_to_it(public):
    paye, depense, perdu = _js(
        public,
        "const f=feuilles(V.noeuds,'dep_GF09'),R=reserver(L),l=remonter(L,f,R);"
        "console.log(JSON.stringify([l.reduce((s,x)=>s+x[2]+x[3],0),"
        "Object.values(L.sorties).reduce((s,o)=>s+f.reduce((r,c)=>r+(o[c]||0),0),0),suivre(L,Object.keys(L.entrees),R).sansBut]))",
    )
    assert paye == pytest.approx(depense, rel=2e-3)
    assert perdu == pytest.approx(0, abs=0.01)  # in 2024, no reserved tax exceeds what is spent on its purpose
