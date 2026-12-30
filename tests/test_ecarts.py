import pytest

from lancer import PAYS, main
from modules.dette_publique.ecarts import ecart_au_fmi
from modules.dette_publique.scenarios import charger_pack


@pytest.mark.parametrize("pays", [p for p in PAYS if p != "fr"])
def test_the_causes_add_up_to_the_gap(pays):
    e = ecart_au_fmi(pays)
    publie = charger_pack(pays).toml("publies.toml")["dette_attendue"]
    assert (e.annee, e.fmi) == (publie["annee"], pytest.approx(publie["ratio"]))
    assert e.depart + e.croissance + e.deficit + e.hors_deficit == pytest.approx(e.ici - e.fmi)
    assert abs(e.deficit) < 0.1  # the projection takes the IMF's deficits as they are


def test_france_follows_other_assumptions():
    assert ecart_au_fmi("fr") is None


def test_the_command_tells_every_other_country(capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["lancer.py", "ecarts"])
    assert main() == 0
    texte = capsys.readouterr().out
    assert all(charger_pack(p).NOM in texte for p in PAYS)
    monkeypatch.setattr("sys.argv", ["lancer.py", "ecarts", "de"])
    assert main() == 2
