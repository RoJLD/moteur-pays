import pytest

from lancer import PAYS, main
from modules.dette_publique.recul import hors_deficit, recul
from modules.dette_publique.scenarios import charger_pack
from socle.comptes import AnneeAPU


def pays(ajout: float, croissance: float = 0.03, deficit: float = 0.02) -> dict[int, AnneeAPU]:
    """A country whose debt rises by its deficit and by `ajout`, share of GDP, every year."""
    pib, dette, apu = 1000.0, 600.0, {}
    for a in range(2010, 2026):
        apu[a] = AnneeAPU(pib, dette, -deficit * pib, 0.0, 0.0, 0.0)
        pib *= 1 + croissance
        dette += (deficit + ajout) * pib
    return apu


def test_a_debt_that_only_follows_its_deficit_is_found_again():
    r = recul(pays(0.0), 5)
    assert r["deficit_seul"].ecart_moyen == pytest.approx(0, abs=1e-9)
    assert r["rythme_recent"].ecart_moyen == pytest.approx(0, abs=1e-9)


def test_a_steady_borrowing_beyond_the_deficit_is_missed_without_the_recent_pace():
    apu = pays(0.01)
    assert {round(x, 9) for x in hors_deficit(apu).values()} == {0.01}
    trois, cinq = recul(apu, 3), recul(apu, 5)
    assert cinq["rythme_recent"].ecart_moyen == pytest.approx(0, abs=1e-9)
    assert cinq["deficit_seul"].biais == pytest.approx(-cinq["deficit_seul"].ecart_moyen)
    assert trois["deficit_seul"].ecart_moyen < cinq["deficit_seul"].ecart_moyen < 5


def test_only_the_years_before_are_used():
    """The last starting year must not see what came after it."""
    apu = pays(0.0)
    x = apu[2025]
    choque = apu | {2025: AnneeAPU(x.pib, x.dette + 0.05 * x.pib, x.solde, 0.0, 0.0, 0.0)}
    r = recul(choque, 5)
    assert r["rythme_recent"].ecart_moyen == pytest.approx(5 / r["rythme_recent"].essais)


def test_the_deficit_alone_did_better_in_france_and_worse_in_korea():
    """What the settings rest on: France's projection adds nothing to its deficit, South Korea's does."""

    def cinq(code):
        pack = charger_pack(code)
        return recul(pack.charger(pack.PERIMETRES[0]).apu, 5)

    fr, kr = cinq("fr"), cinq("kr")
    assert fr["deficit_seul"].ecart_moyen < fr["rythme_recent"].ecart_moyen
    assert fr["deficit_seul"].ecart_moyen == pytest.approx(2.6, abs=0.1)
    assert kr["rythme_recent"].ecart_moyen < kr["deficit_seul"].ecart_moyen / 3


def test_too_short_a_past_is_refused():
    with pytest.raises(ValueError):
        recul({a: x for a, x in pays(0.0).items() if a < 2016}, 5)


def test_the_command_names_every_country(capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["lancer.py", "recul"])
    assert main() == 0
    texte = capsys.readouterr().out
    assert all(charger_pack(p).NOM in texte for p in PAYS)
    monkeypatch.setattr("sys.argv", ["lancer.py", "recul", "de"])
    assert main() == 2
