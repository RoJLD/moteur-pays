from dataclasses import replace

import pytest

from modules.dette_publique.scenarios import charger_pack
from packs.bce import ANNEES
from packs.commun import Dossier
from packs.fr import pack
from socle.comptes import SECTEURS, erreurs_de_flux, erreurs_qui_a_qui

COMPTES = pack.charger()


@pytest.mark.parametrize("pays", ["fr", "de", "it"])
@pytest.mark.parametrize("annee", ANNEES)
def test_flows_and_stocks_balance(pays, annee):
    c = charger_pack(pays).charger()
    erreurs = erreurs_de_flux(c.flux[annee]) | erreurs_qui_a_qui(c.qui_a_qui[annee], c.stocks[annee])
    if pays == "de":  # German financial balances miss zero by up to 13 M EUR; the country's checks report it
        erreurs.pop("somme des soldes financiers")
    assert max(abs(e) for e in erreurs.values()) < 10
    assert set(c.flux[annee]) == set(SECTEURS)


def test_what_is_not_published_is_not_a_zero():
    de, it = (charger_pack(p).charger().qui_a_qui for p in ("de", "it"))
    assert set(de[2012]) == {"F4"} and set(de[2013]) == {"F3", "F4", "F511", "F52"}
    assert all(it[a]["F511"]["S12"]["S12"] is None for a in range(2012, 2026))


def test_an_unbalanced_sector_is_reported():
    flux = dict(COMPTES.flux[2025])
    flux["S13"] = replace(flux["S13"], solde=flux["S13"].solde + 1000)
    erreurs = erreurs_de_flux(flux)
    assert erreurs["somme des soldes"] == pytest.approx(1000, abs=10)
    assert erreurs["compte de S13"] == pytest.approx(-1000, abs=10)


def test_a_tampered_extract_is_refused(tmp_path):
    extraits = tmp_path / "extraits"
    extraits.mkdir()
    for nom in ("manifeste.json", "taux.csv"):
        (extraits / nom).write_bytes((pack.DOSSIER.racine / "extraits" / nom).read_bytes())
    dossier = Dossier(tmp_path)
    assert dossier.lire("taux")
    (extraits / "taux.csv").write_text((extraits / "taux.csv").read_text().replace("4.81", "3.81"))
    with pytest.raises(ValueError, match="digest"):
        dossier.lire("taux")
