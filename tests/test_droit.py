"""What a request entitles to: the same amounts as the country's rules, the conditions, and a decision that may differ."""

from datetime import date

import pytest

from modules.demarches.commande import lancer_droit, lire_demande
from modules.demarches.dossier import ACCORD, ACCORDE, REFUS, REFUSE, Demarche, Dossier, lire_demarche
from modules.demarches.droit import HorsRegles, examiner
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Delai, Irregularite
from modules.regles.cas_types import FOYER, calculer, lire_cas_types, loi_du_pays, situer

JOUR = date(2026, 9, 1)
LOI = loi_du_pays("fr")
CAS = lire_cas_types("fr")
ESSAI = RACINE / "tests" / "demarches" / "prime-parent-seul.toml"


def demarche(nom):
    return lire_demarche(RACINE / "regles" / "demarches" / f"{nom}.toml")


PRIME, RSA = demarche("fr-prime-activite"), demarche("fr-rsa")


def personne(age=40, enfant=False, **autres):
    return {"naissance": date(JOUR.year - age, 1, 1), "enfant": enfant} | autres


def formulaire(*personnes, couple=False, residence=True, logement=False):
    return {"residence": residence, "couple": couple, "logement": logement, "personnes": list(personnes)}


def en_formulaire(cas):
    """The same household, as it would fill in the form."""
    s = situer(LOI, cas, JOUR)
    noms = {"salaire_brut": "salaire", "pension": "retraite"}
    lignes = [
        personne(v.get("age", 40), v.get("enfant", False), **{noms[k]: x for k, x in v.items() if k in noms})
        for v in (s.valeurs[q] for q in s.membres[FOYER])
    ]
    return formulaire(*lignes, couple=len(cas.adultes) == 2)


@pytest.mark.parametrize("cas", CAS.values(), ids=CAS)
@pytest.mark.parametrize(("d", "regle"), [(PRIME, "prime_activite"), (RSA, "rsa")], ids=["prime", "rsa"])
def test_the_form_gives_what_the_rules_give(d, regle, cas):
    e = examiner(d.droit, en_formulaire(cas), JOUR)
    attendu = calculer(LOI, cas, JOUR).valeur(regle, FOYER)
    assert e.montant == pytest.approx(attendu, abs=0.01) and e.ouvert == (attendu > 0)


def test_these_households_include_both_answers():
    for d in (PRIME, RSA):
        assert {examiner(d.droit, en_formulaire(c), JOUR).ouvert for c in CAS.values()} == {True, False}


@pytest.mark.parametrize(
    ("d", "reponses", "manque"),
    [
        (RSA, formulaire(personne(25)), None),
        (RSA, formulaire(personne(24)), "25 ans"),
        (RSA, formulaire(personne(22), personne(1, True)), None),
        (RSA, formulaire(personne(30, etudiant=True)), "étudiant"),
        (RSA, formulaire(personne(30, etudiant=True), personne(4, True)), None),
        (RSA, formulaire(personne(30, etudiant=True), personne(30), couple=True), None),
        (RSA, formulaire(personne(30, etudiant=True), personne(22), couple=True), "étudiant"),
        (RSA, formulaire(personne(40), residence=False), "Résider"),
        (PRIME, formulaire(personne(17, salaire=1000)), "18 ans"),
        (PRIME, formulaire(personne(20, salaire=1000, etudiant=True)), "étudiant"),
        (PRIME, formulaire(personne(20, salaire=1600, etudiant=True)), None),
        (PRIME, formulaire(personne(40)), "revenu d'activité"),
    ],
)
def test_conditions(d, reponses, manque):
    e = examiner(d.droit, reponses, JOUR)
    assert e.ouvert == (manque is None)
    assert (manque in " ".join(e.manque) and e.montant == 0 and len(e.manque) == 1) if manque else not e.manque


def test_the_published_thresholds_of_december_2026_are_found():
    """service-public.gouv.fr: 1 162.80 EUR for a student; a bonus from 738.09 EUR, full at 1 726.38 EUR."""
    noel = date(2026, 12, 25)
    lignes = [formulaire(personne(20, salaire=x, etudiant=True)) for x in (1450, 1490)]
    assert [examiner(PRIME.droit, x, noel).ouvert for x in lignes] == [False, True]  # 1 148 and 1 179 EUR net
    p = {n: LOI.parametres[n].au(noel).contenu for n in ("smic_horaire", "prime_heures_min", "prime_heures_max")}
    assert p["prime_heures_min"] * p["smic_horaire"] == pytest.approx(738.09)
    assert p["prime_heures_max"] * p["smic_horaire"] == pytest.approx(1726.38)
    assert 0.55 * 169 * p["smic_horaire"] == pytest.approx(1162.80, abs=0.01)


def test_age_counts_whole_years_on_the_day_of_the_request():
    reponses = formulaire({"naissance": date(2001, 9, 2), "enfant": False})
    assert not examiner(RSA.droit, reponses, JOUR).ouvert
    assert examiner(RSA.droit, reponses, date(2026, 9, 2)).ouvert


@pytest.mark.parametrize(
    ("reponses", "message"),
    [
        (formulaire(personne(), personne()), "un adulte, ou deux"),
        (formulaire(personne(), couple=True), "un adulte, ou deux"),
        (formulaire(personne(60), personne(30, True)), "moins de 25 ans"),
        (formulaire(personne(-2)), "ne suit pas"),
        (formulaire(personne(salaire=-1000)), "ligne 1 : « Salaire brut par mois, en moyenne sur trois mois » : au moins 0"),
        (formulaire({"enfant": False, "age": 3}), "ligne 1 : Champ inconnu : age.*Date de naissance"),
        (formulaire(), "Personnes du foyer"),
    ],
)
def test_a_form_that_contradicts_itself_is_refused_when_lodged(reponses, message):
    with pytest.raises(Irregularite, match=message):
        Dossier(RSA, "fr/x", "d").deposer(JOUR, reponses)


def depose(reponses, d=PRIME, jour=JOUR):
    x = Dossier(d, "fr/x", "d")
    x.deposer(jour, reponses, ["identite"])
    return x


def test_the_examination_says_what_it_does_not_know():
    e = depose(formulaire(personne(salaire=1500), personne(5, True))).examiner()
    assert "Salaire brut du mois, à temps plein ou non : 0 (personne 2)" in e.supposees
    assert any("Titre de séjour" in x for x in e.a_verifier) and not any("Règles lues" in x for x in e.a_verifier)
    assert any("CSS, art. L. 842-3" in x for x in e.explication)
    tard = examiner(PRIME.droit, formulaire(personne(salaire=1500)), date(2028, 1, 1))
    assert "Règles lues le 26/12/2026" in tard.a_verifier[-1]


def test_a_decision_that_follows_the_calculation_keeps_it():
    d = depose(formulaire(personne(salaire=1500)))
    assert d.decider(date(2026, 9, 20), ACCORD, "", "La caisse").statut == ACCORDE
    decision = d.evenements[-1]
    assert not decision["ecart"] and decision["montant"] == decision["examen"]["montant"] > 0


def test_a_person_may_decide_otherwise_but_says_why():
    d = depose(formulaire(personne(salaire=1500)))
    for options in ({"montant": 50}, {"montant": 0}):
        with pytest.raises(Irregularite):
            d.decider(date(2026, 9, 20), ACCORD, "", "La caisse", **options)
    d.decider(date(2026, 9, 20), ACCORD, "Bulletins de salaire plus élevés", "La caisse", montant=50)
    assert d.evenements[-1]["ecart"] and d.evenements[-1]["montant"] == 50
    refuse = depose(formulaire(personne(salaire=1500)))
    assert refuse.decider(date(2026, 9, 20), REFUS, "Travail détaché", "La caisse").statut == REFUSE
    assert refuse.evenements[-1]["ecart"]
    sans_droit = depose(formulaire(personne(salaire=9000)))
    with pytest.raises(Irregularite, match="porte un montant"):
        sans_droit.decider(date(2026, 9, 20), ACCORD, "x", "La caisse")
    sans_droit.decider(date(2026, 9, 20), REFUS, "Ressources", "La caisse")
    assert not sans_droit.evenements[-1]["ecart"]


def test_a_day_the_rules_do_not_reach_does_not_block_the_request():
    d = depose(formulaire(personne(salaire=1500)), jour=date(2025, 5, 1))
    with pytest.raises(HorsRegles, match="01/05/2025"):
        d.examiner()
    with pytest.raises(Irregularite, match="dire pourquoi"):
        d.decider(date(2025, 5, 2), ACCORD, "", "La caisse", montant=100)
    d.decider(date(2025, 5, 2), ACCORD, "Barème de 2025", "La caisse", montant=100)
    assert "sans_calcul" in d.evenements[-1]


def test_the_appeal_goes_to_the_institution_first():
    d = depose(formulaire(personne(salaire=9000)))
    d.decider(date(2026, 9, 21), REFUS, "Ressources", "La caisse")
    with pytest.raises(Irregularite, match="commission de recours amiable"):
        d.former_recours(date(2026, 10, 1), "contentieux", "x")
    d.former_recours(date(2026, 10, 1), "prealable", "x")
    assert d.recours_jusquau("contentieux", date(2026, 12, 2)) == date(2027, 2, 3)


# An imaginary country, with other words and no household to list

FICTIF = {
    "regles": ["tests/regles/pays.toml"],
    "lu_le": date(2026, 1, 1),
    "resultat": "aide",
    "donnees": {"loyer": "loyer"},
    "membres": "habitants",
    "donnees_membres": {"salaire": "paie"},
}
CHAMPS = (
    {"code": "loyer", "nom": "Loyer", "type": "nombre"},
    {"code": "nom", "nom": "Nom"},
    {"code": "habitants", "nom": "Habitants", "type": "liste", "champs": [{"code": "paie", "nom": "Paie", "type": "nombre"}]},
)


def fictive(**droit):
    return Demarche("x", "y", Delai(mois=1), "aucun", champs=CHAMPS, droit=FICTIF | droit)


def test_another_country_needs_only_data():
    reponses = {"loyer": 9000, "nom": "x", "habitants": [{"paie": 20000}]}
    for annee, attendu in ((2025, 1200), (2026, 1500)):  # the ceiling rose in between
        assert examiner(fictive().droit, reponses, date(annee, 3, 1)).montant == attendu


@pytest.mark.parametrize(
    ("droit", "message"),
    [
        ({"resultat": "prime"}, "unknown rule prime"),
        ({"conditions": ["part_du_revenu"]}, "not about foyer"),
        ({"membres": None}, "makes? up foyer"),
        ({"membres": "loyer"}, "not a field of type liste"),
        ({"donnees": {}}, "need `loyer`"),
        ({"donnees": {"loyer": "nom"}}, "`nom` is not a number"),
        ({"donnees": {"loyer": "loyer", "salaire": "loyer"}}, "`salaire` is not a piece of data of foyer"),
    ],
)
def test_wrong_rules_are_refused(droit, message):
    with pytest.raises(ValueError, match=message):
        fictive(**droit)


def test_the_command(capsys, tmp_path):
    assert lancer_droit([]) == 0 and "fr-rsa" in capsys.readouterr().out
    assert lancer_droit([str(ESSAI)]) == 0
    court = capsys.readouterr().out
    assert "Droit calculé au 05/10/2026" in court and "Calcul :" not in court
    assert lancer_droit([str(ESSAI), "detail"]) == 0 and "Calcul :" in capsys.readouterr().out
    faux = tmp_path / "faux.toml"
    faux.write_text(ESSAI.read_text(encoding="utf-8").replace("couple = false", "couple = true"), encoding="utf-8")
    assert lancer_droit([str(faux)]) == 1 and "se contredisent" in capsys.readouterr().out
    _, jour, _ = lire_demande(ESSAI)
    assert jour == date(2026, 10, 5)
