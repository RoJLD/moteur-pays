from dataclasses import replace
from datetime import date

import pytest

from modules.deliberation.actes import Acte, Registre, lire_regles_actes
from modules.deliberation.textes import Texte
from modules.dette_publique.scenarios import RACINE
from modules.evaluation.commande import lancer_evaluation
from modules.evaluation.comparaison import comparer
from modules.evaluation.jugement import (
    A_VENIR,
    CONTRAIRE,
    NON_TENUE,
    OUVERTE,
    PARTIE,
    SANS_CONSTAT,
    TENUE,
    echeances,
    juger,
    juger_valeur,
    lire_regles_evaluation,
)
from modules.evaluation.lecture import en_toml, evaluations, promettre
from modules.evaluation.performance import (
    AMELIORATION,
    ATTEINTE,
    BAISSE,
    HAUSSE,
    SANS_AMELIORATION,
    Indicateur,
    bilan,
    cibles_deplacees,
    desaccords,
    indicateurs,
    lire_nombre,
)
from modules.evaluation.promesse import (
    Constat,
    Evaluation,
    Promesse,
    annexer,
    empreinte_promesses,
    lire_evaluation,
    verifier_publication,
)

FICHIERS = sorted((RACINE / "regles" / "evaluation").glob("*.toml"))
R = lire_regles_evaluation(RACINE / "regles" / "evaluation" / "exemple-evaluation.toml")
FIN = date(2030, 12, 31)
APRES = date(2031, 6, 1)


def promesse(cible=100.0, portee="effet", **k):
    return Promesse("p", "Emplois", "emplois", portee, FIN, cible, "Exemple", **k)


def constat(valeur, jour=FIN, auteur="Équipe A", portee="effet", **k):
    return Constat("p", jour, valeur, "Étude", "Exemple", auteur, portee, **k)


def evaluation(*constats, p=None, **k):
    return Evaluation("Réforme", "Exemple", "fr", date(2027, 1, 1), "Le ministère", (p or promesse(),), constats=constats, **k)


@pytest.mark.parametrize("chemin", FICHIERS, ids=lambda c: c.stem)
def test_every_rule_file_reads(chemin):
    assert lire_regles_evaluation(chemin).rendez_vous


@pytest.mark.parametrize(
    "valeur, attendu", [(120, TENUE), (90, TENUE), (89, PARTIE), (50, PARTIE), (49, NON_TENUE), (-1, CONTRAIRE)]
)
def test_the_share_of_the_way_decides_whichever_way_it_goes(valeur, attendu):
    assert juger_valeur(promesse(), valeur, R) == attendu
    assert juger_valeur(promesse(-100.0), -valeur, R) == attendu
    niveau = promesse(8.0, "niveau", depart=10.0)  # from 10 down to 8
    assert juger_valeur(niveau, 10 - 2 * valeur / 100, R) == attendu


def test_a_range_is_kept_from_its_least_demanding_end():
    p = promesse(100.0, bas=80.0, haut=130.0)
    assert [juger_valeur(p, v, R) for v in (80, 79, 200)] == [TENUE, PARTIE, TENUE]
    vague = promesse(5.0, bas=-10.0, haut=20.0)
    assert [juger_valeur(vague, v, R) for v in (-9, 21)] == [TENUE, NON_TENUE]
    assert "engage peu" in juger(evaluation(p=vague), R, APRES)[0].reserves[0]


def test_a_cost_is_kept_when_it_is_not_exceeded():
    cout = promesse(20.0, "cout")
    assert [juger_valeur(cout, v, R) for v in (5, 22, 23)] == [TENUE, TENUE, NON_TENUE]


def test_studies_that_disagree_settle_nothing():
    j = juger(evaluation(constat(95), constat(20, auteur="Équipe B")), R, APRES)[0]
    assert j.verdict == OUVERTE and [x.verdict for x in j.lectures] == [TENUE, NON_TENUE]
    large = juger(evaluation(constat(60, bas=10, haut=95)), R, APRES)[0]
    assert large.verdict == OUVERTE


def test_the_date_promised_separates_a_step_from_a_result():
    e = evaluation(constat(100, jour=date(2028, 12, 31)))
    assert juger(e, R, date(2029, 1, 1))[0].verdict == A_VENIR
    j = juger(e, R, APRES)[0]
    assert j.verdict == SANS_CONSTAT and len(j.etapes) == 1


def test_a_level_never_credits_the_reform_and_an_author_is_not_a_judge():
    p = promesse(7.0, "niveau", depart=9.0)
    j = juger(evaluation(constat(6.5, portee="niveau", auteur="Le ministère"), p=p), R, APRES)[0]
    assert j.verdict == TENUE and any("autres causes" in x for x in j.reserves) and any("auteur" in x for x in j.reserves)


def test_what_cannot_be_judged_is_refused():
    with pytest.raises(ValueError, match="says nothing"):
        evaluation(constat(6.5, portee="niveau"))
    with pytest.raises(ValueError, match="depart"):
        promesse(7.0, "niveau")
    with pytest.raises(ValueError, match="statistics"):
        promesse(serie="dette")
    with pytest.raises(ValueError, match="outside"):
        promesse(100.0, bas=0.0, haut=50.0)


def test_a_target_lowered_afterwards_shows():
    e = evaluation(empreinte=empreinte_promesses((promesse(),)))
    with pytest.raises(ValueError, match="fingerprint"):
        replace(e, promesses=(promesse(80.0),))
    replace(e, promesses=(replace(promesse(), source="Mieux citée"),))


def test_the_register_of_acts_vouches_for_the_promises():
    ville, jour = "fr/commune_exemple", date(2027, 1, 1)
    registre = Registre(lire_regles_actes(RACINE / "regles" / "actes" / "fr-commune.toml"), ville)
    texte = Texte("Aide à l'embauche", {"1": ("Une aide est créée.",)})
    numeros = [
        registre.enregistrer(Acte(ville, "Conseil", "deliberation", "Aide", jour, "élue 1", "maire", t), jour)
        for t in (annexer(texte, (promesse(),)), texte)
    ]
    assert verifier_publication(evaluation(), registre, numeros[0]) == []
    assert "sans ses promesses" in verifier_publication(evaluation(), registre, numeros[1])[0]
    assert "ne sont pas celles" in verifier_publication(evaluation(p=promesse(80.0)), registre, numeros[0])[0]
    assert "introuvable" in verifier_publication(evaluation(), registre, "X-1")[0]


def test_evaluations_fall_due_from_the_day_in_force():
    assert echeances(evaluation(), R) == []
    e = evaluation(en_vigueur_le=date(2027, 3, 1), bilans=({"code": "premier", "jour": date(2028, 6, 1), "source": "x"},))
    premier, complet = echeances(e, R)
    assert premier.limite == date(2028, 3, 1) and premier.en_retard(date(2028, 2, 1))  # made, but three months late
    assert complet.limite == date(2030, 3, 1) and not complet.en_retard(date(2030, 3, 1)) and complet.en_retard(date(2030, 3, 2))


# --- Beside other countries


def series(**changement):
    """Ten years flat, then each country moves by its own amount."""
    return {c: {a: 50.0 + (x if a > 2010 else 0.0) for a in range(2000, 2021)} for c, x in changement.items()}


def test_the_gap_removes_what_moved_everywhere():
    x = comparer(series(a=5.0, b=2.0, c=1.0, d=3.0), "a", 2010, 2020)
    assert (x.ecart, x.bas, x.haut, x.avant) == (3.0, 2.0, 4.0, 0.0) and x.distinct
    assert x.placebos == {"b": 0.0, "c": -1.5, "d": 1.5}


def test_no_conclusion_when_others_move_as_much_or_the_gap_was_there_before():
    assert not comparer(series(a=3.0, b=2.0, c=-2.0, d=1.0), "a", 2010, 2020).distinct
    s = series(a=5.0, b=2.0, c=2.0)
    s["a"] |= {2000: 40.0}  # it was already catching up
    assert not comparer(s, "a", 2010, 2020).distinct
    with pytest.raises(ValueError, match="two others"):
        comparer(series(a=1.0, b=2.0), "a", 2010, 2020)


# --- Files


def test_published_evaluations_are_frozen_and_sourced():
    lues = evaluations()
    assert {c.split("/")[0] for c in lues} >= {"fr", "us"}
    for code, e in lues.items():
        assert e.empreinte and e.limites, code
        assert all(x.lien.startswith("https://") for x in e.promesses), code


def test_the_packs_fill_in_the_levels():
    e = evaluations()["fr/programmation-2012-2017"]
    dette = juger(e, R, date(2026, 1, 1))[0]
    assert dette.lectures[0].constat.valeur == pytest.approx(98.5, abs=0.5) and dette.verdict == CONTRAIRE


def test_the_engine_freezes_its_own_promise(tmp_path):
    nom, pays, promesses = promettre(RACINE / "reformes" / "tva-contre-prime.toml")
    assert {p.code for p in promesses} == {"pib", "emploi", "solde", "dette"} and all(p.portee == "effet" for p in promesses)
    fichier = tmp_path / "essai.toml"
    fichier.write_text(en_toml(nom, pays, promesses, date(2027, 1, 1)), encoding="utf-8")
    assert lire_evaluation(fichier).promesses == promesses


# --- The State's own targets


@pytest.mark.parametrize(
    "texte, attendu",
    [("26\u202f500\u202f000", 26.5e6), ("2871,6", 2871.6), ("89%", 89), (">=92,5", 92.5), ("1,6 (provisoire)", 1.6), ("−2,5", -2.5),
     ("6 mois", 6), ("Sans objet", None), ("-", None), ("", None), ("2 à 4,5", None), ("75 + 1 usage transitoire", None)],
)  # fmt: skip
def test_figures_are_read_or_left_out(texte, attendu):
    assert lire_nombre(texte) == attendu


def test_arithmetic_gives_the_mark():
    def avis(sens, avant, cible, constat_):
        return Indicateur("m", "1", "p", "i", "s", "%", sens, avant, cible, constat_, None, "").calcul

    assert avis(HAUSSE, 10, 20, 20) == avis(BAISSE, 20, 10, 9) == ATTEINTE
    assert avis(HAUSSE, 10, 20, 15) == avis(BAISSE, 20, 10, 15) == AMELIORATION
    assert avis(HAUSSE, 10, 20, 10) == avis(BAISSE, 20, 10, 21) == SANS_AMELIORATION
    assert avis(None, 10, 20, 15) is None and avis(HAUSSE, 10, None, 15) is None


def test_the_reports_read_whole():
    b = bilan(indicateurs("fr", 2025))
    assert b.total == 1658 and b.total == b.sans_avis + b.avis.total() and b.part_atteinte == pytest.approx(0.42, abs=0.01)
    faux, verifies = desaccords("fr", 2025)
    assert 0 < len(faux) < 0.15 * verifies  # the way figures are read agrees with the publisher nine times out of ten
    deplacees, compares = cibles_deplacees("fr", 2025)
    assert compares > 900 and all(x.annoncee != x.indicateur.cible for x in deplacees)


@pytest.mark.parametrize(
    "options, code",
    [([], 0), (["fr/cice"], 0), (["fr/cice", "regles=regles/evaluation/fr-assemblee-nationale.toml"], 0), (["performance"], 0),
     (["performance", "Justice"], 0), (["comparer", "emploi_seniors", "fr", "2010", "2017"], 0), (["performance", "pays=us"], 2),
     (["comparer", "inconnue", "fr", "2010", "2017"], 2), (["absent.toml"], 2), (["x=1"], 2)],
)  # fmt: skip
def test_the_command_answers(options, code, monkeypatch, capsys):
    monkeypatch.chdir(RACINE)
    assert lancer_evaluation(options) == code and capsys.readouterr().out
