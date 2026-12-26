"""Brazil, read from the IMF: a country without OECD accounts goes through the same engine."""

import json
import urllib.parse

import pytest

from modules.dette_publique.controles import controler
from modules.dette_publique.rejeu import rejouer
from packs import flux_fmi, fmi
from packs.br import pack as br
from packs.flux_publics import raccords
from socle.grand_livre import somme


def test_the_two_publications_of_the_imf_agree():
    """The shares of GDP of one and the amounts of the other are the same balance, revenue and spending."""
    for a, x in br.charger().apu.items():
        if a <= 2023:
            for poste, valeur in (("GNLB", x.solde), ("G1", x.recettes), ("G2M", x.depenses)):
                assert valeur == pytest.approx(br.PACK._niveau("S13", poste)[a], abs=1e-4 * x.pib), (a, poste)


def test_levels_of_government_add_up_to_the_whole():
    c = br.charger()
    for a in range(2010, 2024):
        assert sum(solde for solde, _ in c.sous_secteurs[a].values()) == pytest.approx(c.apu[a].solde, abs=5e-4 * c.apu[a].pib)


def test_what_the_source_does_not_say_stays_absent():
    c = br.charger()
    assert not c.flux and not c.stocks and not c.qui_a_qui
    assert c.apu[2025].ajustement_publie is None and 2025 not in c.detenteurs
    assert all(dette is None for _, dette in c.sous_secteurs[2023].values())
    assert {x.etat for x in controler("br")[0].lignes} == {"absent", "echec"}


def test_the_replay_stops_where_the_published_adjustment_does():
    assert rejouer(br.charger().apu, 2015, 2025)[-1].annee == 2023


def test_a_rate_rise_costs_what_the_central_bank_says():
    choc = controler("br")[3].lignes[0]
    assert choc.objet.startswith("Effet de 1,0 point de taux") and choc.etat == "ok"


def test_the_ledger_gives_back_the_published_totals():
    lignes = raccords("br")
    assert {x["secteur"] for x in lignes} == {"S13", *flux_fmi.NIVEAUX}
    for x in lignes:
        assert x["obtenu"] == pytest.approx(x["publie"], abs=1), x


def test_what_levels_pay_each_other_is_received_by_others():
    j = flux_fmi.charger("br")
    entre = [x for x in j.ecritures if x.detail == flux_fmi.INTERNE]
    for a in j.annees:
        verse, recu = (somme(x for x in entre if x.annee == a and getattr(x, bout) == "S13") for bout in ("vers", "de"))
        assert verse == pytest.approx(recu, abs=1) and verse > 0


def _reponse(pays="BR", trouvees=1):
    serie = {
        "dimensions": {"FREQ": "A", "REF_AREA": pays, "UNIT_MEASURE": "XDC", "REF_SECTOR": "S13"},
        "period": ["2009", "2010", "2011"],
        "value": [1.0, 2.5, "NA"],
    }
    return json.dumps({"series": {"num_found": trouvees, "docs": [serie]}, "dataset": {"indexed_at": "2025-08-31T11:54:51Z"}})


def test_an_answer_of_the_imf_mirror_is_read_as_published(monkeypatch):
    demandes = []
    monkeypatch.setattr(fmi, "telecharger", lambda url: demandes.append(url) or _reponse())
    observations, fiche = fmi.statistiques("GFSMAB", "Essai", "BR", {"REF_SECTOR": ("S13",)})
    assert observations == [("REF_AREA=BR;REF_SECTOR=S13", "2010", "2.5")]
    assert "2025-08-31" in fiche["source"]
    assert json.loads(urllib.parse.parse_qs(urllib.parse.urlparse(demandes[0]).query)["dimensions"][0])["REF_AREA"] == ["BR"]


@pytest.mark.parametrize("reponse, attendu", [(_reponse(trouvees=2), "2 series, 1 received"), (_reponse("AR"), "asked for BR")])
def test_a_partial_or_wrong_answer_is_refused(monkeypatch, reponse, attendu):
    monkeypatch.setattr(fmi, "telecharger", lambda url: reponse)
    with pytest.raises(RuntimeError, match=attendu):
        fmi.statistiques("GFSMAB", "Essai", "BR", {})
