import json
import shutil
import subprocess

import pytest

from ecran.carte import ICI, MESURES, NIVEAUX, construire, donnees, erreurs, simulateur
from packs.cartes import par_statut, parts, statuts
from packs.flux_publics import totaux_publies
from packs.fr import un_service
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
    niveaux = {code: lire() for code, lire in NIVEAUX.items()}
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


@pytest.fixture(scope="module")
def service():
    return un_service.niveau_service()


def _de(service, famille, code):
    """One member's amounts by side and line name."""
    f = service["familles"][famille]
    m = next(x for x in f["membres"] if x[0] == code)
    return {(li["cote"], li["nom"]): v for li, v in zip(f["lignes"], m[5], strict=False)}


def test_a_commune_keeps_every_euro_of_its_published_totals(service):
    x = next(x for x in un_service.DOSSIER.lire_table("communes") if x["code"] == "49007")
    lus = _de(service, "communes", "49007")
    hors = {
        "Taxe d'aménagement",
        "Remboursement de TVA sur l'investissement",
        "Subventions d'investissement reçues",
        "Nouveaux emprunts",
    }
    assert sum(v for (c, n), v in lus.items() if c == "entre" and n not in hors) == int(x["pfcaf"])
    hors = {"Équipement et travaux", "Remboursement des emprunts"}
    assert sum(v for (c, n), v in lus.items() if c == "sort" and n not in hors) == int(x["cfcaf"])


def test_the_operators_accounts_balance(service):
    """The source gives both sides separately, with the loss or the profit: they meet for every operator, rounding aside."""
    f = service["familles"]["operateurs"]
    for code, nom, _, _, _, montants in f["membres"]:
        ecart = sum(v if li["cote"] == "entre" else -v for li, v in zip(f["lignes"], montants, strict=False))
        assert abs(ecart) <= 5, (code, nom)


def test_a_ministry_spends_the_same_by_programme_and_by_kind(service):
    f = service["familles"]["ministeres"]
    for _, nom, _, _, _, montants in f["membres"]:
        t = {"nature": 0, "programme": 0, None: 0}
        for li, v in zip(f["lignes"], montants, strict=False):
            t[li.get("lecture")] += v
        assert t["nature"] == pytest.approx(t[None], abs=20) and t["programme"] == pytest.approx(t[None], abs=20), nom


def test_the_state_spends_what_its_accounts_say(service):
    """Every programme finds its ministry, and the general budget is the total published with the year's accounts."""
    f = service["familles"]["ministeres"]
    recu = {li["nom"]: sum(m[5][i] for m in f["membres"]) for i, li in enumerate(f["lignes"]) if li["cote"] == "entre"}
    assert recu["Budget général de l'État"] == pytest.approx(578.04e6, abs=1e4)
    lus = un_service.DOSSIER.lire_table("ministeres")
    assert sum(recu.values()) == pytest.approx(sum(float(x["montant"]) for x in lus) / 1e3, abs=100)
    # Only what the source gives by title may be worked out: nothing published by category is.
    detail = sum(float(x["montant"]) for x in lus if x["categorie"]) / 1e3
    par = par_statut(f)
    assert par["publie"] >= detail + sum(recu.values()) and set(par) <= set(statuts())


@pytest.mark.parametrize("famille", un_service._familles_ofgl())
def test_local_bodies_keep_every_euro_of_the_published_totals(service, famille):
    """The lines, chosen by us, add up to the totals the observatory publishes apart; small bodies are pooled, not lost."""
    f, table = service["familles"][famille], un_service.DOSSIER.lire_table(famille)
    for cote in ("entre", "sort"):
        publie = sum(float(x[f"total_{cote}"] or 0) for x in table)
        lu = sum(m[5][i] for m in f["membres"] for i, li in enumerate(f["lignes"]) if li["cote"] == cote and i < len(m[5]))
        assert lu == pytest.approx(publie, rel=2e-4), cote


def test_a_body_that_two_datasets_give_is_counted_once(service):
    lyon = [m for m in service["familles"]["annexes"]["membres"] if m[1].startswith("Métropole de Lyon")]
    assert [m[4] for m in lyon] == ["groupements:200046977"]


def test_each_amount_says_how_far_to_trust_it(public):
    for x in (NIVEAUX["monde"](), public, un_service.niveau_service()):
        p = parts(x)
        assert set(p) <= set(statuts()) and sum(p.values()) == pytest.approx(1, abs=1e-4)
    inconnus = {c for lignes in public["flux"].values() for x in lignes if x[4] == "inconnu" for c in x[:2]} - set(CAISSES)
    assert inconnus == {"dep_revision", "taxe_6100"}


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_page_measures_what_is_unknown_like_the_journal(public):
    mesure = (ICI / "mesure.js").read_text(encoding="utf-8")
    t = _js(public, mesure + "console.log(JSON.stringify(parStatut(V,2025,'nature')))")
    assert {s: v / sum(t.values()) for s, v in t.items()} == pytest.approx(parts(public), abs=1e-5)


def test_an_authority_is_read_like_the_whole_of_its_kind(service):
    """The departments' share of VAT, one by one, against the accounts of all departments that another extract holds."""
    f = service["familles"]["departements"]
    i = next(i for i, li in enumerate(f["lignes"]) if li["nom"] == "Part de TVA reversée par l'État")
    obtenu = sum(m[5][i] for m in f["membres"])
    membres = un_service.etage("departements").lire_table("balances")
    attendu = sum(float(x["c"]) - float(x["d"]) for x in membres if x["compte"].startswith("735"))
    assert obtenu == pytest.approx(attendu / 1e3, rel=1e-4)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_drawing_of_a_service_follows_the_format_and_balances(tmp_path):
    niveaux = donnees()["niveaux"]
    service = niveaux["service"]
    code = "\n".join((ICI / nom).read_text(encoding="utf-8") for nom in ("carte.js", "services.js"))
    code += f"""
const S={json.dumps(service)},l=[];
for(const[f,x]of Object.entries(S.familles)){{const m=membres(x);for(let i=0;i<m.length;i+=Math.ceil(m.length/25))l.push(niveauService(S,f,m[i].code))}}
l.push(niveauService(S,'hopitaux','ensemble'));
console.log(JSON.stringify([l,chercher(S,'angers').trouves[0].m.code,chercher(S,'saint etienne loire').total]))"""
    script = tmp_path / "s.js"
    script.write_text(code, encoding="utf-8")
    lu = subprocess.run(["node", str(script)], capture_output=True, text=True, check=True).stdout
    dessins, angers, _ = json.loads(lu)
    assert angers == "49007" and len(dessins) > 100
    for x in dessins:
        annee = x["annees"][0]
        x["flux"] = {annee: x["flux"][str(annee)]}
        x["noeuds"] = {c: {k: v for k, v in n.items() if k != "ouvre"} for c, n in x["noeuds"].items()}
        assert erreurs({"service": x}) == [], x["noeuds"]["service"]["nom"]
        for lecture in x.get("lectures", {"": 0}):
            assert _net(x, annee, "service", lecture, (0, 2)) == pytest.approx(0, abs=0.05), x["noeuds"]["service"]["nom"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
@pytest.mark.parametrize("vers", ["emprunt", "depenses"])
def test_a_changed_tax_leaves_every_account_balanced(public, vers):
    taxes = {"taxe_5111_L1": 50, "taxe_2200_L1": -20, "taxe_5123_L5": 10}
    change = _js(public, f"console.log(JSON.stringify(changer(V,2024,{json.dumps(taxes)},'{vers}')))")
    niveau = change["niveau"] | {"flux": {int(a): x for a, x in change["niveau"]["flux"].items()}}
    assert erreurs({"public": niveau, "service": NIVEAUX["service"]()}) == []
    for lecture in public["lectures"]:
        for caisse in (*CAISSES, UNION):
            assert _net(niveau, 2024, caisse, lecture, (0, 1, 2)) == pytest.approx(0, abs=0.01), (lecture, caisse)
    tva = sum(x[3] for x in niveau["flux"][2024] if x[0] == "taxe_5111_L1")
    assert tva == pytest.approx(1.5 * recettes()[2024, "S13", "5111_L1"] / 1e3, abs=0.01)
    prevu = sum(p / 100 * x[3] for x in public["flux"][2024] for c, p in taxes.items() if x[0] == c)
    assert sum(change["ecarts"].values()) == pytest.approx(prevu)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_drawing_between_two_years_starts_and_ends_on_them(public):
    ecarts = _js(
        public,
        "const s=x=>{const l=lireCarte(x,2023,'mission');return parUsage(l.entrees)},v=(a,b)=>Math.max(...Object.keys(b).map(k=>Math.abs((a[k]||0)-b[k])));"
        "const f=lireCarte(V,2024,'mission');"
        "console.log(JSON.stringify([v(s(entreDeux(V,2023,2024,0)),s(V)),v(s(entreDeux(V,2023,2024,1)),parUsage(f.entrees))]))",
    )
    assert ecarts == pytest.approx([0, 0], abs=1e-9)


def test_the_simulator_knows_the_taxes_it_is_asked_about(public):
    x = simulateur()
    assert set(MESURES) <= set(public["noeuds"]) and set(MESURES.values()) == set(x["activite"])
    tva = x["activite"]["tva"]
    assert tva["pib"][0] > 0 > tva["solde_public"][0]  # a cut lifts activity and costs the public purse
    assert len(tva["pib"]) == 5
