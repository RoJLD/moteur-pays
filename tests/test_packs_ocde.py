import pytest

from packs import ocde
from packs.commun import Dossier
from packs.kr import pack as kr
from packs.us import pack as us
from socle.comptes import SECTEURS, erreurs_de_flux


def test_every_sector_account_adds_up():
    c = us.charger()
    for annee, flux in c.flux.items():
        assert set(flux) == set(SECTEURS)
        comptes = [e for nom, e in erreurs_de_flux(flux).items() if nom.startswith("compte")]
        assert max(abs(e) for e in comptes) <= us.ARRONDI, annee


def test_the_published_american_discrepancy_is_the_gap_between_sectors():
    c = us.charger()
    for annee in range(2010, 2022):  # from 2022 on, the OECD and BEA figures no longer match
        reste = erreurs_de_flux(c.flux[annee], c.ecart_statistique[annee])["somme des soldes"]
        assert abs(reste) < 1e-4 * c.apu[annee].pib  # BEA's small revisions remain, 0.002 % of GDP at most


def test_american_interest_leaves_out_what_is_imputed_on_pensions():
    brut = us.PACK._serie("apu", SECTOR="S13", ACCOUNTING_ENTRY="D", TRANSACTION="D41")[2025]
    assert brut - us.charger().apu[2025].interets == 39382 + 151953


def test_what_korea_does_not_publish_stays_absent():
    c = kr.charger()
    assert all(f.erreur_interne() is None for flux in c.flux.values() for f in flux.values())
    assert not c.qui_a_qui


def test_data_from_another_country_is_refused(monkeypatch):
    """The OECD's cache has answered a request for France with American data."""
    monkeypatch.setattr(ocde, "telecharger", lambda *_: "REF_AREA,TIME_PERIOD,OBS_VALUE\nUSA,2025,1\n")
    with pytest.raises(RuntimeError, match="asked for FRA"):
        ocde.table("pib", "FRA", "2009")


def test_two_values_for_one_year_are_refused(tmp_path):
    dossier = Dossier(tmp_path)
    fiche = dossier.figer("pib", [("SECTOR=S1", "2025", "1"), ("SECTOR=S13", "2025", "2")], {})
    dossier.ecrire_manifeste({"pib": fiche})
    with pytest.raises(ValueError, match="several values"):
        ocde.PackOCDE(tmp_path, "XXX", {})._serie("pib")
