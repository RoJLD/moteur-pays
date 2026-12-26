import pytest

from modules.dette_publique.controles import controler
from modules.dette_publique.dynamique import projeter
from modules.dette_publique.parametres import ORIGINE, Parametres, lire_parametres
from modules.dette_publique.scenarios import RACINE, base, charger_pack

PAYS = ["br", "de", "fr", "it", "jp", "kr", "us"]
FICHIERS = sorted((RACINE / "parametres").glob("*.toml"))


def ecrire(tmp_path, texte: str):
    chemin = tmp_path / "x.toml"
    chemin.write_text(f'nom = "x"\nraison = "y"\n{texte}', encoding="utf-8")
    return chemin


@pytest.mark.parametrize("chemin", FICHIERS, ids=lambda c: c.stem)
@pytest.mark.parametrize("pays", PAYS)
def test_every_settings_file_runs_on_every_country_or_says_why_not(chemin, pays):
    p = lire_parametres(chemin, PAYS)
    if not p.disponible(charger_pack(pays)):
        with pytest.raises(ValueError, match="not published"):
            base(pays, p=p)
        return
    assert all(a.dette > 0 for a in projeter(*base(pays, p=p)))


def test_one_definition_brings_france_close_to_the_united_states():
    large = {pays: charger_pack(pays).charger("large").ratios[2025] for pays in ("fr", "us")}
    assert charger_pack("fr").charger().ratios[2025] == pytest.approx(0.157 + 1, abs=0.001)
    assert large["fr"] == pytest.approx(large["us"], abs=0.005)


def test_a_definition_that_a_country_does_not_publish_is_refused():
    with pytest.raises(ValueError, match="Corée du Sud"):
        base("kr", p=Parametres(perimetre="maastricht"))


def test_a_country_section_wins_over_the_one_for_all(tmp_path):
    texte = '[tous.placements]\n2026 = 1.0\nsource = "a"\n[kr.placements]\n2026 = 2.0\nsource = "b"\n'
    p = lire_parametres(ecrire(tmp_path, texte), PAYS)
    assert set(base("fr", p=p)[1].placements) == {0.01}
    assert set(base("kr", p=p)[1].placements) == {0.02}
    assert base("fr")[1].placements == ()


def test_a_value_holds_until_the_next_one(tmp_path):
    texte = '[fr.taux_long]\n2026 = 4.0\n2030 = 5.0\nsource = "a"\n'
    taux = base("fr", p=lire_parametres(ecrire(tmp_path, texte), PAYS))[1].taux_long
    assert taux == pytest.approx((0.04,) * 4 + (0.05,) * 6)


@pytest.mark.parametrize(
    "texte",
    ['perimetre = "net"', "[xx.placements]\n2026 = 1", '[kr.tolerance]\n2026 = 1\nsource = "a"', "[kr.placements]\n2026 = 1"],
    ids=["unknown definition", "unknown country", "a tolerance is no setting", "no source"],
)
def test_wrong_settings_are_refused(tmp_path, texte):
    with pytest.raises(ValueError):
        lire_parametres(ecrire(tmp_path, texte), PAYS)


def test_the_observed_pace_matches_the_extracts():
    p = lire_parametres(RACINE / "parametres" / "placements-observes.toml", PAYS)
    assert set(p.sections) == {pays for pays in PAYS if p.disponible(charger_pack(pays))}
    for pays in p.sections:
        apu = charger_pack(pays).charger("large").apu
        annees = range(2016, max(apu) + 1)
        moyenne = sum((apu[a].dette - apu[a - 1].dette + apu[a].solde) / apu[a].pib for a in annees) / len(annees)
        assert base(pays, p=p)[1].placements[0] == pytest.approx(moyenne, abs=0.0006)


def test_settings_leave_the_checks_alone():
    avant = controler("kr")
    projeter(*base("kr", p=lire_parametres(RACINE / "parametres" / "placements-observes.toml", PAYS)))
    assert controler("kr") == avant
    assert ORIGINE.perimetre is None
