from dataclasses import replace
from datetime import date

import pytest

from modules.deliberation.actes import Acte, Registre
from modules.deliberation.exemple import CONSEIL, PROJET, VILLE, derouler
from modules.deliberation.textes import lire_texte
from modules.reglement import Irregularite


def test_an_amended_reform_is_voted_then_published():
    page, pv, registre = derouler()
    assert "~~500~~ **600** euros" in page and "**Le coût est publié chaque année.**" in page
    assert "payant pour tous" not in page  # that amendment was rejected
    assert registre.en_vigueur(date(2027, 6, 10)) == ["DEL-2027-001"]
    acte = registre.actes()["DEL-2027-001"]
    assert acte["seance"] == pv["empreinte"] and acte["empreinte_texte"] == pv["points"][-1]["texte"]
    assert registre.verifier(registre.tete) == []


def test_a_text_other_than_the_one_voted_is_refused():
    _, pv, modele = derouler()
    registre = Registre(modele.regles, VILLE)
    acte = Acte(VILLE, CONSEIL, "deliberation", "x", date(2027, 6, 7), "élu 1", "maire", lire_texte(PROJET))
    jour = date(2027, 6, 8)
    with pytest.raises(Irregularite, match="celui qui a été voté"):
        registre.enregistrer(acte, jour, pv, "tarifs")
    with pytest.raises(Irregularite, match="adoption"):
        registre.enregistrer(acte, jour, pv, "autre point")
    with pytest.raises(Irregularite, match="autre assemblée"):
        registre.enregistrer(replace(acte, organe="Bureau"), jour, pv, "tarifs")
    with pytest.raises(Irregularite, match="modifié"):
        registre.enregistrer(acte, jour, pv | {"president": "élu 3"}, "tarifs")
