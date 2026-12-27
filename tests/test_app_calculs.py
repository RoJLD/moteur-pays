from datetime import date

import pytest

from app.calculs import CALCULS, THEMES, calculer
from app.gestes import verifier_saisie
from modules.agriculture.exemple import FERME
from modules.ecole.exemple import EPREUVES
from modules.entreprises.exemple import RESTAURANT
from modules.reglement import Irregularite
from modules.sante.exemple import AVIS
from tests.test_app_serveur import essai  # noqa: F401

JOUR = date(2027, 1, 4)
REPONSES = {
    "ouvrir": RESTAURANT,
    "naissance": {"maries": False, "reconnu": True, "jour": date(2027, 3, 1)},
    "demenagement": {
        "locataire": True,
        "preavis_court": True,
        "vehicule": True,
        "trois_enfants": False,
        "jour": date(2027, 6, 1),
    },
    "deces": {"etablissement": False, "succession": True, "jour": date(2027, 6, 1)},
    "fusion": {
        "jour": date(2027, 1, 4),
        "complet": date(2027, 1, 4),
        "parties": [{"nom": n, "mondial": 200e6, "national": 90e6} for n in "AB"],
    },
    "titre": {"type": "Marque", "jour": date(2027, 2, 1), "unites": 2, "renouvellements": 1},
    "inspection": {
        "manquement": "repos",
        "salaries": 3,
        "commis_le": date(2027, 5, 3),
        "envisagee_le": date(2027, 6, 1),
        "avant": "amende",
        "avant_le": date(2026, 9, 1),
    },
    "statistique": {
        "unites": [{"activite": "bar", "ventes": n} for n in (10, 11, 12, 13)] + [{"activite": "imprimerie", "ventes": 40}]
    },
    "pac": FERME | {"depot": date(2026, 5, 20)},
    "electricite": {"debut": date(2026, 9, 1), "fin": date(2026, 11, 1), "puissance": "6", "kwh": 700},
    "impaye": {"echeance": date(2026, 11, 20), "jour": date(2027, 1, 15), "principale": True, "cheque": True},
    "cheque-energie": {"revenu": 9000, "personnes": 3, "contrat": True, "jour": date(2026, 10, 12), "facture": 100},
    "identite": {"type": "Passeport", "naissance": date(2010, 5, 2), "jour": date(2027, 1, 11), "perdu": False},
    "municipales": {
        "jour": date(2032, 3, 14),
        "tour": "Premier",
        "sieges": 15,
        "voix": [{"liste": "Ensemble", "n": 21}, {"liste": "Demain", "n": 12}, {"liste": "Autrement", "n": 5}],
    },
    "bourse": {"niveau": "Collège", "revenu": 12000, "enfants": 2, "absences": 18},
    "brevet": EPREUVES
    | {"annee": [{"matiere": "Français", "note": 13}, {"matiere": "Maths", "note": 10}, {"matiere": "Sport", "note": 16}]},
    "affectation": {
        "graine": "4081",
        "places": [{"ecole": "Nord", "n": 1}, {"ecole": "Sud", "n": 1}],
        "voeux": [
            {"eleve": "1", "ecole": "Nord", "secteur": True},
            {"eleve": "2", "ecole": "Nord"},
            {"eleve": "2", "ecole": "Sud"},
        ],
    },
    "soins": {
        "naissance": date(1984, 3, 9),
        "integral": False,
        "dispense": False,
        "soins": [
            {"jour": date(2026, 11, 2), "acte": "Consultation d'un médecin", "base": 30, "paye": 30},
            {"jour": date(2026, 11, 9), "acte": "Consultation d'un médecin", "base": 26.5, "paye": 37, "parcours": True},
        ],
    },
    "arret": AVIS,
}


def dire(code, **autres):
    v = {k: x for k, x in (REPONSES[code] | autres).items() if x is not None}
    r = calculer(code, verifier_saisie(CALCULS[code].champs(), v), JOUR)
    return " ".join(
        [
            *r.phrases,
            *(y for x in r.etapes for y in x),
            *(y for _, _, lignes in r.tableaux for x in lignes for y in x),
            *r.a_savoir,
        ]
    )


@pytest.mark.parametrize("code", CALCULS)
def test_each_calculation_answers_says_its_source_and_has_a_theme(code):
    c = CALCULS[code]
    assert dire(code) and c.source() and c.theme in THEMES and set(REPONSES) == set(CALCULS)


@pytest.mark.parametrize(
    ("code", "autres", "attendus"),
    [
        ("ouvrir", {}, ["Déclarer la licence", "au moins 15 jours"]),
        ("ouvrir", {"jour": date(2027, 1, 5)}, ["trop tôt"]),
        ("naissance", {"jour": date(2027, 3, 1)}, ["08/03/2027"]),
        ("fusion", {}, ["doit être notifiée", "seuil général", "Examen, étape 2"]),
        ("fusion", {"jour": date(2027, 1, 4), "parties": [{"nom": "A", "mondial": 1, "national": 1}] * 2}, ["pas à être notifiée"]),
        ("titre", {}, ["01/02/2047", "560\u00a0€"]),
        ("inspection", {}, ["24\u202f000\u00a0€", "01/07/2027", "03/05/2029"]),
        ("statistique", {}, ["secret"]),
        ("pac", {}, ["2\u00a0% en moins", "16/10/2026"]),
        ("impaye", {}, ["puisse faire : rien"]),
        ("impaye", {"cheque": False}, ["réduction de puissance"]),
        ("cheque-energie", {"contrat": False}, ["Aucun droit", "Condition non remplie"]),
        ("identite", {}, ["42\u00a0€", "11/01/2032"]),
        ("municipales", {"tour": "Premier"}, ["Ensemble 21 12", "06/02/2032"]),
        ("municipales", {"voix": [{"liste": x, "n": 10} for x in "ABC"]}, ["second tour"]),
        ("bourse", {}, ["peut retenir", "Part 3"]),
        ("brevet", {"annee": None}, ["Admis"]),
        ("affectation", {}, ["Nord : 0 points, le dernier admis en a 100"]),
        ("soins", {}, ["19\u00a0€", "70\u00a0%", "30\u00a0%"]),
        ("arret", {}, ["3 premiers jours", "Du 05/11/2026"]),
    ],
)  # fmt: skip
def test_what_the_rules_say(code, autres, attendus):
    dit = dire(code, **autres)
    assert not [x for x in attendus if x not in dit], dit


@pytest.mark.parametrize(
    ("code", "autres"),
    [
        ("fusion", {"parties": [{"nom": "A", "mondial": 1, "national": 1}]}),
        ("inspection", {"avant_le": None}),
        ("inspection", {"salaries": 1.5}),
        ("titre", {"type": "Brevet", "unites": 1, "renouvellements": 1}),
        ("titre", {"renouvellements": 21}),
        ("pac", {"depot": date(2026, 7, 1)}),
        ("electricite", {"fin": date(2026, 9, 1)}),
        ("municipales", {"sieges": 5000}),
        ("affectation", {"voeux": [{"eleve": "1", "ecole": "Ailleurs"}]}),
        ("brevet", {"oral": 21}),
        ("arret", {"fin": date(2027, 11, 29)}),
        ("naissance", {"jour": date(9999, 12, 31)}),
    ],
)
def test_what_cannot_be_is_said_and_not_broken(code, autres):
    with pytest.raises(Irregularite):
        dire(code, **autres)


def test_the_page_calculates_and_keeps_nothing(essai):  # noqa: F811
    g, gens = essai
    noa = gens[1]
    assert "Aucun professionnel ne les a relues" in noa.lire("/calculs") and "inventés" in noa.lire("/calculs/affectation")
    noa.lire("/calculs/identite")
    avant = len(g.m.evenements())
    champs = {"c.type": "Passeport", "c.naissance": "2010-05-02", "c.jour": "2027-01-11", "c.perdu": "non"}
    reponse, page = noa.envoyer("/calculs/identite", **champs)
    assert reponse.status == 200 and "11/01/2032" in page and 'value="2010-05-02"' in page and len(g.m.evenements()) == avant
    reponse, page = noa.envoyer("/calculs/identite", **{**champs, "c.jour": ""})
    assert reponse.status == 409 and 'value="2010-05-02"' in page
    reponse, page = noa.envoyer("/calculs/soins", ajouter="soins", **{"n.soins": "1"})
    assert reponse.status == 200 and "Soins, 2" in page
    assert noa.demander("GET", "/calculs/rien")[0].status == 409
