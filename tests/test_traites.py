from datetime import date

import pytest

from modules.traites import lecture, verdict
from modules.traites.commande import lancer_traites
from modules.traites.lecture import Engagement, Partie, Traite, lire_traite, mesures, serie, traites
from modules.traites.verdict import (
    EN_AVANCE,
    EN_RETARD,
    NON_LIE,
    NON_MESURE,
    NON_TENU,
    PAS_PRIS,
    RETIRE,
    SANS_DONNEE,
    TENU,
    juger,
)

JOUR = date(2026, 12, 26)


def _verdict(texte, code, etat, jour=JOUR):
    t = traites()[texte]
    return juger(t, next(e for e in t.engagements if e.code == code), etat, jour)


@pytest.fixture
def invente(monkeypatch):
    """An invented series and an invented State: the verdict must not need real ones."""

    def juger_sur(valeurs, jour=date(2020, 1, 1), partie=None, **champs):
        monkeypatch.setattr(verdict, "serie", lambda code, etat: valeurs)
        e = Engagement(**{"code": "x", "nom": "X", "article": "1", "force": "obligation", "mesure": "deficit"} | champs)
        t = Traite("t", "T", "s", "traité", (partie or Partie("aa", debut=date(2000, 1, 1)),), (e,))
        return juger(t, e, "aa", jour)

    return juger_sur


def test_every_text_reads_and_uses_known_series():
    assert len(traites()) == 7
    for t in traites().values():
        for e in t.engagements:
            assert e.mesure is None or any(serie(e.mesure, e.commun or p.etat) for p in t.parties)


def test_a_yearly_promise_is_judged_on_the_last_year_and_counts_the_others(invente):
    v = invente({2001: 4.0, 2002: 3.04, 2003: 2.0}, seuil=3.0, debut=2002)
    assert (v.etat, v.annee, v.annees) == (TENU, 2003, {2002: True, 2003: True})  # 3.04 is published as 3.0
    assert invente({2003: 3.06}, seuil=3.0, debut=2002).etat == NON_TENU


def test_a_target_ahead_is_held_against_a_straight_line(invente):
    regle = {"reduction": 50, "base_annee": 2010, "echeance": 2030}
    v = invente({2010: 100.0, 2015: 90.0, 2020: 74.0}, **regle)
    assert (v.etat, v.cible, v.attendu) == (EN_AVANCE, 50.0, 75.0)
    assert v.rythme == pytest.approx((-3.2, -2.4))
    assert invente({2010: 100.0, 2020: 76.0}, **regle).etat == EN_RETARD


def test_a_target_due_is_judged_on_its_year_only(invente):
    regle = {"seuil": 10.0, "sens": "au_moins", "depart": 2010, "echeance": 2015}
    assert invente({2010: 1.0, 2015: 9.0, 2016: 12.0}, **regle).etat == NON_TENU
    assert invente({2010: 1.0, 2016: 12.0}, **regle).etat == SANS_DONNEE


def test_later_years_are_not_known_yet(invente):
    assert invente({2018: 1.0, 2019: 9.0}, jour=date(2018, 6, 1), seuil=3.0, debut=2010).etat == TENU


def test_an_average_needs_every_year(invente):
    assert invente({2008: 1.0, 2009: 5.0}, seuil=3.0, moyenne=[2008, 2009]).etat == TENU
    assert invente({2008: 1.0}, seuil=3.0, moyenne=[2008, 2009]).etat == SANS_DONNEE


def test_a_state_is_judged_only_while_bound(invente):
    parti = Partie("aa", debut=date(2000, 1, 1), fin=date(2010, 1, 1))
    assert invente({2009: 1.0}, partie=parti, seuil=3.0, debut=2001).etat == RETIRE
    assert invente({2009: 1.0}, partie=Partie("aa", signature=date(2000, 1, 1)), seuil=3.0, debut=2001).etat == NON_LIE
    assert invente({2009: 1.0}, pris_le=date(2021, 1, 1), seuil=3.0, debut=2001).etat == PAS_PRIS


def test_the_united_states_left_the_paris_agreement_twice():
    t = traites()["paris"]
    jours = (date(2018, 1, 1), date(2020, 12, 1), date(2022, 1, 1), date(2026, 1, 26), date(2026, 1, 27))
    assert [t.lie("us", j) for j in jours] == [True, False, True, True, False]
    assert _verdict("paris", "us_2030", "us").etat == RETIRE


def test_known_verdicts():
    assert _verdict("discipline-budgetaire", "deficit", "de").etat == TENU
    assert _verdict("discipline-budgetaire", "deficit", "fr").etat == NON_TENU
    assert _verdict("kyoto", "reduction", "us").etat == NON_LIE
    assert _verdict("liberte-syndicale", "liberte_syndicale", "fr").etat == NON_MESURE
    assert _verdict("paris", "ue_2030", "fr") == _verdict("paris", "ue_2030", "de")  # one promise for all


def test_forecasts_are_not_read_as_facts():
    m = mesures()["solde_corrige"]
    assert max(serie("solde_corrige", "fr")) == m.jusqu_a


@pytest.mark.parametrize(
    ("champs", "message"),
    [
        ({"seuil": 3.0}, "one of `debut`"),
        ({"seuil": 3.0, "reduction": 5, "debut": 2000}, "either"),
        ({"reduction": 5, "debut": 2000}, "base year"),
        ({"seuil": 3.0, "echeance": 2030}, "depart"),
        ({"seuil": 3.0, "debut": 2000, "force": "voeu"}, "force"),
    ],
)
def test_an_incomplete_promise_is_refused(champs, message):
    with pytest.raises(ValueError, match=message):
        Engagement(**{"code": "x", "nom": "X", "article": "1", "force": "objectif", "mesure": "deficit"} | champs)


def test_a_misspelt_field_or_series_is_refused(tmp_path):
    texte = 'nom = "T"\nsource = "S"\nstatut = "traité"\n[[parties]]\netat = "fr"\n[[engagements]]\ncode = "x"\nnom = "X"\n'
    texte += 'article = "1"\nforce = "objectif"\n'
    for suite in ("seuill = 3\n", 'mesure = "rien"\nseuil = 3\ndebut = 2000\n', 'parties = ["de"]\n'):
        (tmp_path / "t.toml").write_text(texte + suite, encoding="utf-8")
        with pytest.raises(ValueError):
            lire_traite(tmp_path / "t.toml")


def test_extracts_match_their_digest():
    for nom in ("emissions", "aide", "solde_corrige"):
        assert lecture.DOSSIER.lire(nom)


def test_commands(capsys):
    for options in ([], ["fr"], ["us"], ["paris"], ["kyoto"], ["jour=2019-06-01"]):
        assert lancer_traites(options) == 0
    assert "Ce n'est pas un jugement de droit" in capsys.readouterr().out
    for options in (["zz"], ["jour=hier"], ["fr", "de"], ["annee=2020"]):
        assert lancer_traites(options) == 2
