import io
import json
import subprocess
import zipfile

import pytest

from ecran.carte import ICI, NIVEAUX, erreurs
from packs.fr import entre_branches
from packs.fr.entre_branches import FAMILLE, feuilles, lire_tableau, niveau_branche, tableau


@pytest.fixture(scope="module")
def famille():
    return niveau_branche()["familles"][FAMILLE]


def _compte(famille, code):
    membre = next(m for m in famille["membres"] if m[0] == code)
    return [(li, m) for li, m in zip(famille["lignes"], membre[5], strict=False) if m]


def test_every_branch_sells_what_it_makes_and_spends_it_all(famille):
    assert len(famille["membres"]) == 37
    for code, nom, *_ in famille["membres"]:
        entre, sort = (sum(m for li, m in _compte(famille, code) if li["cote"] == c) for c in ("entre", "sort"))
        assert entre == pytest.approx(tableau()["production", "", code], abs=60), nom
        assert entre == pytest.approx(sort, abs=60), nom


def test_what_one_branch_buys_is_what_the_other_sells(famille):
    noms = {m[0]: m[1] for m in famille["membres"]}
    achat = next(
        m for li, m in _compte(famille, "FZ") if li["cote"] == "sort" and li["groupe"] == "france" and li["nom"] == noms["MA"]
    )
    vente = next(m for li, m in _compte(famille, "MA") if li.get("groupe") == "clients" and li["nom"] == noms["FZ"])
    assert achat == vente > 0


def test_what_is_left_to_the_branches_is_the_wealth_the_country_makes(famille):
    """Output less purchases, over all the branches, is the year's value added, taxes on purchases apart."""
    reste = sum(m for b in famille["membres"] for li, m in _compte(famille, b[0]) if li["nom"].startswith("Salaires")) / 1e6
    assert 2500 < reste < 2900


def test_the_drawing_of_a_branch_follows_the_format_and_balances(tmp_path):
    niveaux = {c: lire() for c, lire in NIVEAUX.items()}
    branche = json.loads(json.dumps(niveaux["branche"]))
    for f in branche["familles"].values():
        f["membres"] = "\n".join("|".join([*map(str, m[:3]), "", m[4], *(str(v or "") for v in m[5])]) for m in f["membres"])
    code = (ICI / "services.js").read_text(encoding="utf-8")
    suite = f"const S={json.dumps(branche)};console.log(JSON.stringify(['FZ','EZ'].map(c=>niveauService(S,'{FAMILLE}',c))))"
    (tmp_path / "essai.js").write_text(code + suite, encoding="utf-8")
    dessins = json.loads(subprocess.run(["node", tmp_path / "essai.js"], capture_output=True, check=True).stdout)
    for x in dessins:
        x["flux"] = {int(a): lignes for a, lignes in x["flux"].items()}
        assert erreurs({**niveaux, "dessin": x}) == []
        production = tableau()["production", "", x["service"]["code"]] / 1e3
        assert x["service"]["total"] == pytest.approx(production, abs=0.1)
        recu, verse = (sum(li[3] for li in x["flux"][2024] if li[i] == "service") for i in (1, 0))
        assert recu == pytest.approx(verse, abs=0.1)
    # A branch whose speciality others also make: the line runs the other way, under its other name.
    assert any(
        n["nom"].startswith("Produits fabriqués par d'autres") and n["colonne"] == 2 for n in dessins[1]["noeuds"].values()
    )


def _classeur(lignes: list[list[str]]) -> bytes:
    """The smallest workbook that holds one sheet of text."""
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    r = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    rangs = "".join(
        "<row>" + "".join(f'<c r="{chr(65 + j)}{i + 1}"><v>{x}</v></c>' for j, x in enumerate(li) if x) + "</row>"
        for i, li in enumerate(lignes)
    )
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}/>")
        z.writestr("xl/workbook.xml", f'<workbook {ns} {r}><sheets><sheet name="F" r:id="a"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<R><Relationship Id="a" Target="worksheets/sheet7.xml"/></R>')
        z.writestr("xl/worksheets/sheet7.xml", f"<worksheet {ns}><sheetData>{rangs}</sheetData></worksheet>")
    return tampon.getvalue()


def test_the_table_is_read_by_its_headers_and_a_lost_column_stops_it():
    lignes = [
        ["", "Production", "", "", "Consommation intermédiaire (1)", "", "Exportations"],
        ["BRANCHES", "AZ", "BZ", "BRANCHES", "AZ", "BZ"],
        ["AZ", "5", "0", "AZ", "1", "2", "3"],
        ["BZ", "0", "7", "BZ", "4", "0", "3"],
        ["TOTAL", "5", "7", "TOTAL", "5", "2", "6"],
    ]
    lues = feuilles(_classeur(lignes))["F"]
    ventes, production = lire_tableau(lues, {"exportations": "Exportations"})
    assert ventes["AZ", "BZ"] == 2 and ventes["BZ", "AZ"] == 4 and ventes["AZ", "exportations"] == 3
    assert production == {"AZ": 5, "BZ": 7}
    with pytest.raises(ValueError, match="Ménages: 0 columns"):
        lire_tableau(lues, {"menages": "Ménages"})


def test_every_word_of_the_level_is_in_its_file():
    f = entre_branches._fiche()
    assert set(f["mots"]) == set(NIVEAUX["service"]()["mots"])
