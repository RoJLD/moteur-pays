"""The screen where one looks up what the State pays a commune."""

import pytest

from app.dotations import chercher, fiche, simplifier
from packs.fr.dgf import communes
from tests.test_app_serveur import essai  # noqa: F401


def test_a_name_is_found_however_it_is_typed():
    assert simplifier("Saint-Étienne") == simplifier("ST  etienne") == "saint etienne"
    trouvees, combien = chercher("angers")
    assert trouvees[0].code == "49007" and combien > 1  # the exact name before the larger or longer ones
    assert [x.code for x in chercher("49007")[0]] == ["49007"]
    assert chercher(" - ") == ([], 0) and chercher("zzz") == ([], 0)
    trouvees, combien = chercher("sainte")
    assert len(trouvees) == 40 < combien


def test_a_sheet_adds_up_and_says_why():
    f = fiche("49007")
    assert f.total == sum(verse for _, verse, _, _ in f.parts) and fiche("97411") is None
    dits = {nom: dit for nom, _, _, dit in f.parts}
    assert "il manque une règle" not in " ".join(dits.values())
    assert "moins de 10 000" in dits["Solidarité rurale, péréquation"] and "712" in dits["Solidarité urbaine"]


def test_a_difference_with_what_was_paid_is_never_hidden():
    coupee = fiche("15141")  # part of it left in 2025: the published criteria do not say how its grant was shared
    assert "il manque une règle" in coupee.parts[0][3]


def test_a_sheet_can_be_written_all_over_the_country():
    for code in list(communes())[::50]:
        f = fiche(code)
        assert all(dit for *_, dit in f.parts), code


@pytest.mark.parametrize("code", ["75056", "49007"])
def test_the_pages_show_a_commune(essai, code):  # noqa: F811
    noa = essai[1][1]
    assert "/dotations" in noa.lire("/calculs")
    assert "Laquelle" in noa.lire("/dotations?nom=saint-denis") and "Aucune commune" in noa.lire("/dotations?nom=zzz%3Cb%3E")
    assert "<b>" not in noa.lire("/dotations?nom=zzz%3Cb%3E").split("s'appelle")[1][:20]
    assert noa.demander("GET", "/dotations?nom=49007")[0].status == 303
    page = noa.lire(f"/dotations/{code}")
    assert communes()[code].nom in page and "Recalculé" in page and "pas une prévision" in page
    assert noa.demander("GET", "/dotations/99999")[0].status == 404
