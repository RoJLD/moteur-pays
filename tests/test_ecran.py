import json
import re
import shutil
import subprocess
import tomllib
from dataclasses import asdict

import pytest

from ecran.construire import ICI, construire, construire_plans, donnees, donnees_plans
from modules.dette_publique.dynamique import Reglages, projeter
from modules.dette_publique.scenarios import RACINE, base, charger_pack


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
@pytest.mark.parametrize("pays", ["fr", "de", "it", "us", "kr", "jp", "br"])
@pytest.mark.parametrize("x", [Reglages(), Reglages(2027, 0.02, -0.01, 2028, 0.007, 6, 0.9), Reglages(taux_long_an=(0.01,) * 30)])
def test_the_browser_model_matches_python(pays, x):
    depart, trajectoire = base(pays)
    code = (ICI / "moteur.js").read_text(encoding="utf-8")
    code += f"\nconsole.log(JSON.stringify(projeter({json.dumps(asdict(depart))},{json.dumps(asdict(trajectoire))},{json.dumps(asdict(x))})))"
    js = json.loads(subprocess.run(["node", "-"], input=code, capture_output=True, text=True, check=True).stdout)
    for a, b in zip(projeter(depart, trajectoire, x), js, strict=True):
        assert [b["dette"], b["interets"], b["ratio"], b["deficit"], b["taux_moyen"]] == pytest.approx(
            [a.dette, a.interets, a.ratio, a.deficit, a.taux_moyen], rel=1e-12
        )


def test_the_page_is_complete():
    page = construire().read_text(encoding="utf-8")
    assert "/*DONNEES*/" not in page and "/*MOTEUR*/" not in page


PAGES = ["gabarit.html", "gabarit_atlas.html", "gabarit_carte.html", "plans.html", "simulateur.html"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
@pytest.mark.parametrize("page", PAGES)
def test_the_script_of_a_page_can_be_read(page, tmp_path):
    """One quote out of place leaves the whole page blank, and nothing else here would notice."""
    script = tmp_path / "page.js"
    html = (ICI / page).read_text(encoding="utf-8")
    script.write_text("\n".join(re.findall(r"<script>(.*?)</script>", html, re.DOTALL)), encoding="utf-8")
    lu = subprocess.run(["node", "--check", str(script)], capture_output=True, text=True, check=False)
    assert lu.returncode == 0, lu.stderr[-300:]


def test_the_screen_holds_every_country_definition_and_settings_file():
    d = donnees()
    assert set(d["pays"]) == {p.parent.name for p in (RACINE / "packs").glob("*/pack.py")}
    for code, pays in d["pays"].items():
        assert set(pays["definitions"]) == set(charger_pack(code).PERIMETRES)
    noms = {tomllib.loads(p.read_text(encoding="utf-8"))["nom"] for p in (RACINE / "parametres").glob("*.toml")}
    assert noms < {c["nom"] for c in d["comparaisons"]}
    for c in d["comparaisons"]:
        absents = {code for code, pays in d["pays"].items() if pays["nom"] in c["absents"]}
        assert set(c["pays"]) == set(d["pays"]) - absents
    assert {tuple(c["absents"]) for c in d["comparaisons"]} == {("Corée du Sud", "Brésil"), ("Allemagne", "Italie"), ()}


def test_the_two_definitions_of_the_french_debt_stay_apart():
    definitions = donnees()["pays"]["fr"]["definitions"]
    assert round(100 * definitions["maastricht"]["ratios"][2025]) == 116
    assert round(100 * definitions["large"]["ratios"][2025]) == 124
    assert definitions["maastricht"]["rejeu_exact"] and not definitions["large"]["rejeu_exact"]
    assert not definitions["large"]["detenteurs"]


def test_the_page_of_plans_is_complete():
    page = construire_plans().read_text(encoding="utf-8")
    assert "/*DONNEES*/" not in page and "/*MOTEUR*/" not in page
    d = donnees_plans()
    assert len(d["ecoles"]) == 7 and len(d["plans"]) >= 5
    # One line per measure on screen: a preset holding the same measure twice would lose one.
    assert all(len({m["levier"] for m in p["mesures"]}) == len(p["mesures"]) for p in d["plans"])
