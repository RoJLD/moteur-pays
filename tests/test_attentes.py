from dataclasses import replace
from datetime import date

import pytest

from modules.attentes import comptes, mesures
from modules.attentes.mesures import DOSSIER
from modules.dette_publique.dynamique import Depart, Trajectoire, projeter
from packs import rafraichir
from packs.fr import insee, pack

FIGEE = comptes.lire(comptes.chemin(2026))
PUBLIE = comptes.Publie(3_050_000, 3_650_000, 170_000, 77_000, 3_461_000, 2_992_000, 65_800, 0.041, 0.021, (0.018, 0.04), True)


def test_the_expectation_frozen_for_2026():
    a = FIGEE.attendu
    assert FIGEE.fige_le < date(2027, 3, 26)
    assert (round(a.dette / 1e3), round(100 * a.ratio, 1), round(100 * a.deficit / a.pib, 1)) == (3625, 118.9, 5.4)


def test_a_frozen_expectation_is_never_written_again():
    avant = comptes.chemin(2026).read_bytes()
    with pytest.raises(FileExistsError):
        mesures.ecrire_nouveau(comptes.chemin(2026), "autre")
    assert comptes.chemin(2026).read_bytes() == avant


@pytest.mark.parametrize(
    "p", [PUBLIE, replace(PUBLIE, deficit=150_000, pib=2_900_000), replace(PUBLIE, dette=3_500_000, taux_long=0.06)]
)
def test_the_causes_add_up_to_the_whole_gap(p):
    a = FIGEE.attendu
    assert sum(comptes.causes(FIGEE, p).values()) == pytest.approx(100 * (p.ratio - a.ratio))
    assert sum(comptes.causes_interets(FIGEE, p).values()) == pytest.approx(p.interets - a.interets)


def exact() -> comptes.Publie:
    """What would come out if everything had happened as expected."""
    a, d, t = FIGEE.attendu, FIGEE.depart, FIGEE.trajectoire
    return comptes.Publie(
        a.pib, a.dette, a.deficit, a.interets, d.dette, d.pib, d.interets, t.taux_long[0], t.taux_court[0], (0.0, 0.0), False
    )


def test_a_year_that_goes_as_expected_shows_no_gap():
    p = exact()
    assert all(abs(v) < 1e-4 for v in comptes.causes(FIGEE, p).values())
    assert all(abs(v) < 1 for v in comptes.causes_interets(FIGEE, p).values())
    avant, apres = comptes.suite(FIGEE, p)
    assert apres == pytest.approx(avant)


@pytest.mark.parametrize(
    ("change", "cause"),
    [
        ({"pib": 3_000_000}, "croissance"),
        ({"dette": 3_700_000}, "hors_deficit"),
        ({"dette_avant": 3_480_000, "dette": exact().dette + 19_889}, "revision"),
    ],
)
def test_each_cause_shows_under_its_own_name(change, cause):
    c = comptes.causes(FIGEE, replace(exact(), **change))
    assert max(c, key=lambda k: abs(c[k])) == cause


def test_a_deficit_from_elsewhere_is_not_put_on_interest():
    p = exact()
    plus = 10_000
    c = comptes.causes(FIGEE, replace(p, deficit=p.deficit + plus, dette=p.dette + plus))
    assert c["deficit_hors_interets"] == pytest.approx(100 * plus / p.pib)
    assert c["interets"] == pytest.approx(0, abs=1e-9)


def test_a_past_year_is_read_and_explained_from_the_real_accounts():
    """2025, as if it had been expected at 3 % growth and a deficit of 5.4 %, with the rates that came."""
    p, apu = comptes.publie(2025), pack.charger().apu
    assert p.dette == pytest.approx(apu[2025].dette, abs=100)
    assert (p.deficit, p.interets) == (-apu[2025].solde, apu[2025].interets)
    x, avant, n = apu[2024], apu[2023], 6
    depart = Depart(2024, x.pib, x.dette, x.interets, avant.dette, *pack.maturites(2024), 0.036, x.recettes / x.pib)
    t = Trajectoire(tuple(range(2025, 2031)), (0.03,) * n, (p.taux_long,) * n, (p.taux_court,) * n, (0.054,) * 2 + (None,) * 4)
    a = projeter(depart, t)[0]
    attendu = comptes.Attendu(a.pib, a.dette, a.deficit * a.pib, a.interets, 0.0)
    attente = comptes.Attente(2025, date(2024, 12, 1), attendu, depart, t, 1.3, 0.2, {}, "")
    c = comptes.causes(attente, p)
    assert c["croissance"] > 0  # GDP grew by 1.9 %, not 3 %
    assert c["interets"] + c["deficit_hors_interets"] < 0  # the deficit was 5.1 %
    assert abs(comptes.causes_interets(attente, p)["calcul"]) < 5_000


def test_quarters_add_up_to_the_annual_accounts():
    for a, x in pack.charger().apu.items():
        if a < 2010:
            continue
        assert insee.somme_annuelle(insee.SOLDE, a) == pytest.approx(x.solde, abs=120)
        assert insee.somme_annuelle(insee.INTERETS, a) == pytest.approx(x.interets, abs=5)


def test_nothing_is_said_of_a_year_until_all_of_it_is_out():
    texte = comptes.message(FIGEE, None)
    assert "Pas encore publiés" in texte
    assert "3 625 Md€, soit 118,9 % du PIB" in texte


def test_the_message_says_the_margin_the_cause_and_what_follows():
    texte = comptes.message(FIGEE, PUBLIE)
    assert "La dette est dans la marge : +0,7 point de PIB" in texte or "La dette est dans la marge : +0,8 point de PIB" in texte
    assert "repris au Sénat" in texte
    assert "pour 2030" in texte
    assert "peuvent encore les réviser" in texte
    assert "hors de la marge" in comptes.message(FIGEE, replace(PUBLIE, dette=3_750_000))


def test_the_report_starts_with_a_publication_that_was_expected():
    vide = {"resultats": {}, "controles": {}, "avertissements": []}
    avant, apres = vide | {"attentes": {"comptes-2026": "attendu"}}, vide | {"attentes": {"comptes-2026": "## Publié"}}
    texte = rafraichir.rapport(["- x"], avant, apres, {})
    assert texte.index("## Publié") < texte.index("## Résultats qui changent")
    assert "attendu" not in rafraichir.rapport(["- x"], avant, avant, {})


def test_an_engine_that_stops_does_not_hide_a_publication(monkeypatch):
    def panne():
        raise FileNotFoundError("apu.csv")

    monkeypatch.setattr(rafraichir, "mesurer", panne)
    apres = rafraichir._tout_mesurer()
    assert "comptes-2026" in apres["attentes"]
    texte = rafraichir.rapport(["- x"], {"erreur": "x"}, apres, {})
    assert texte.index(apres["attentes"]["comptes-2026"]) < texte.index("Le moteur ne tourne plus")
    assert "apu.csv" in texte


def test_every_country_can_be_measured():
    m = rafraichir._tout_mesurer()
    assert "erreur" not in m, m["erreur"]
    assert {"resultats", "controles", "avertissements", "attentes"} <= m.keys()


def test_a_margin_holds_eight_trials_out_of_ten():
    assert mesures.marge(range(-10, 1)) == 8
    assert DOSSIER.is_dir()
