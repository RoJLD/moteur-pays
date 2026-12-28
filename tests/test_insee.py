import json

import pytest

from packs import bce
from packs.fr import insee, pack


def reponse(lignes: str, **fiche) -> str:
    serie = {"idbank": insee.SERIE, "uniteMesure": "EUROS", "uniteMuliplicateur": 9, "titre": insee.TITRE} | fiche
    return json.dumps({"series": [serie], "html": f"<table><thead><tr></tr></thead><tbody>{lignes}</tbody></table>"})


def ligne(annee: str, trimestre: str, valeur: str) -> str:
    return f'<tr>\n <td>{annee}</td>\n <td>{trimestre}</td>\n <td class="nombre">{valeur}</td>\n</tr>'


def test_the_table_is_read_as_published():
    texte = reponse(ligne("2026", "T3", "3 631,2") + ligne("2026", "T2", "(r) 3\u202f593,8"))
    assert insee.lire_reponse(texte) == [(insee.SERIE, "2026-Q3", "3631.2"), (insee.SERIE, "2026-Q2", "3593.8")]


@pytest.mark.parametrize(
    "texte",
    [
        reponse(ligne("2026", "T3", "3 631,2"), uniteMuliplicateur=6),
        reponse(ligne("2026", "T3", "3 631,2"), titre="Dette nette"),
        reponse(ligne("2026", "T3", "3 631,2") + "<tr><td>2026</td></tr>"),
        reponse(""),
    ],
)
def test_an_unexpected_answer_is_refused(texte):
    with pytest.raises(RuntimeError):
        insee.lire_reponse(texte)


def test_insee_and_the_ecb_agree_but_for_what_insee_revised_since():
    a, b = pack.dette_trimestrielle(), bce.PackBCE.dette_trimestrielle(pack.PACK)
    communs = a.keys() & b.keys()
    assert {"2025-Q4", "2026-Q1", "2026-Q2"} <= communs
    # Insee took 1.7 bn off the second quarter of 2026 on 18 December, after the ECB had copied it.
    assert {t for t in communs if abs(a[t] - b[t]) > 100} <= {"2026-Q2"}
