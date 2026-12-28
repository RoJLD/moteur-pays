import pytest

from packs import bce
from packs.fr import insee, pack

SERIES = {"1": ("Dette - Ensemble", "9")}


def reponse(titre="Dette - Ensemble - Base 2020", puissance="9", code="1") -> str:
    obs = '<Obs TIME_PERIOD="2026-Q3" OBS_VALUE="3631.2"/><Obs TIME_PERIOD="2026-Q4" OBS_VALUE="NaN"/>'
    return f'<m:D xmlns:m="m"><m:S><Series IDBANK="{code}" TITLE_FR="{titre}" UNIT_MULT="{puissance}">{obs}</Series></m:S></m:D>'


def test_the_series_is_read_as_published():
    assert insee.lire_reponse(reponse(), SERIES) == [("1", "2026-Q3", "3631.2")]


@pytest.mark.parametrize(
    "texte", [reponse(puissance="6"), reponse(titre="Dette nette"), reponse(code="2"), '<m:D xmlns:m="m"></m:D>']
)
def test_an_unexpected_answer_is_refused(texte):
    with pytest.raises(RuntimeError):
        insee.lire_reponse(texte, SERIES)


def test_insee_and_the_ecb_agree_but_for_what_insee_revised_since():
    a, b = pack.dette_trimestrielle(), bce.PackBCE.dette_trimestrielle(pack.PACK)
    communs = a.keys() & b.keys()
    assert {"2025-Q4", "2026-Q1", "2026-Q2"} <= communs
    # Insee took 1.7 bn off the second quarter of 2026 on 18 December, after the ECB had copied it.
    assert {t for t in communs if abs(a[t] - b[t]) > 100} <= {"2026-Q2"}
