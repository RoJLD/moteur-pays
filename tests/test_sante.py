"""Care given back, sick pay, and a health record that belongs to the patient."""

from datetime import date

import pytest

from modules.demarches.commande import DEMARCHES
from modules.demarches.dossier import lire_demarche
from modules.demarches.droit import HorsRegles, examiner
from modules.reglement import Irregularite
from modules.sante.dossier import DossierSante, Professionnel, lire_dossier
from modules.sante.exemple import AVIS, REGLES, arreter
from modules.sante.remboursement import Assure, Compte, Soin, lire_remboursement

SOINS = lire_remboursement(REGLES / "fr-remboursement.toml")
ADULTE = Assure(date(1980, 1, 1))
J = date(2026, 11, 2)


def verse(soin, assure=ADULTE):
    return Compte(SOINS, assure).rembourser(soin).verse


@pytest.mark.parametrize(
    "base, parcours, attendu", [(30, True, 19), (23, True, 14.1), (26.5, True, 16.55), (30, False, 7), (23, False, 4.9)]
)
def test_the_amounts_published_for_a_consultation(base, parcours, attendu):
    assert verse(Soin(J, "medecin", base, base, "A", parcours)) == attendu


def test_who_pays_nothing_more():
    soin = Soin(J, "medecin", 30, 30, "A")
    assert verse(soin, Assure(date(2010, 1, 1))) == 21
    assert verse(soin, Assure(date(1980, 1, 1), dispense=True)) == 21
    assert verse(soin, Assure(date(1980, 1, 1), integral=True)) == 28
    assert verse(Soin(J, "medicament_15", 10, 10, "B"), Assure(date(1980, 1, 1), integral=True)) == 0.5
    assert verse(Soin(J, "medicament_30", 2, 2, "B")) == 0  # never below nothing


def test_the_limits_by_day_and_by_year():
    c = Compte(SOINS, ADULTE)
    jour = [c.rembourser(Soin(J, "biologie", 10, 10, "Labo")).retenue for _ in range(6)]
    assert jour == [2, 2, 2, 2, 0, 0]
    assert c.rembourser(Soin(J, "biologie", 10, 10, "Autre labo")).retenue == 2
    c = Compte(SOINS, ADULTE)
    assert c.rembourser(Soin(date(2026, 9, 30), "medicament_100", 500, 500, "B", nombre=60)).retenue == 50
    assert c.rembourser(Soin(date(2026, 9, 30), "paramedical", 20, 20, "C")).retenue == 0  # the same limit for all franchises
    assert c.rembourser(Soin(date(2026, 10, 1), "medicament_100", 500, 500, "B", nombre=60)).retenue == 20
    assert c.rembourser(Soin(date(2027, 1, 1), "medicament_100", 500, 500, "B")).retenue == 1
    with pytest.raises(Irregularite, match="ordre"):
        c.rembourser(Soin(J, "medecin", 30, 30, "A"))


# --- Sick pay

DROIT = lire_demarche(DEMARCHES / "fr-arret-maladie.toml").droit


def indemnite(debut, **reponses):
    riche = {"salaire_1": 9000, "salaire_2": 9000, "salaire_3": 9000}
    return examiner(DROIT, AVIS | riche | {"debut": debut} | reponses, date(2026, 12, 26))


def test_the_highest_amounts_published():
    assert indemnite(date(2026, 6, 15)).montant == 41.95
    assert indemnite(date(2026, 7, 1)).montant == 42.97
    assert indemnite(date(2026, 7, 1), salaire_1=0, salaire_2=0, salaire_3=1825).montant == 10


def test_who_has_worked_enough():
    assert not indemnite(J, heures=149).ouvert
    assert indemnite(J, heures=0, six_mois=1015 * 12.31).ouvert
    with pytest.raises((Irregularite, HorsRegles)):
        indemnite(date(2025, 6, 1))


def test_three_days_unpaid_then_every_two_weeks():
    a = arreter()
    assert a.payer(date(2026, 11, 18)) == []
    assert [(de, au) for _, de, au, _ in a.payer(date(2026, 11, 19))] == [(date(2026, 11, 5), date(2026, 11, 18))]
    a.prolonger(date(2026, 12, 6))
    a.reprendre(date(2026, 12, 1))
    a.payer(date(2026, 12, 20))
    assert sum(m.montant for m in a.mouvements()) == pytest.approx(26 * a.par_jour)
    with pytest.raises(Irregularite, match="trop-perçu"):
        a.reprendre(date(2026, 11, 20))


def test_how_long_it_may_last():
    with pytest.raises(Irregularite, match="31 jours"):
        arreter(fin=date(2026, 12, 3))
    a = arreter(fin=date(2026, 12, 2))
    with pytest.raises(Irregularite, match="62 jours"):
        a.prolonger(date(2027, 2, 3))
    while a.fin < date(2027, 11, 20):
        a.prolonger(date.fromordinal(a.fin.toordinal() + 62))
    a.payer(date(2028, 3, 1))
    assert a.verses[-1][2] == date(2027, 11, 1)


# --- Health record

DR, GARDE, PHARMACIE = Professionnel("dr", "medecin"), Professionnel("garde", "medecin"), Professionnel("ph", "pharmacien")


def ouvrir():
    d = DossierSante(lire_dossier(REGLES / "exemple-dossier-de-sante.toml"), "p1")
    return d, d.deposer("analyse", J, DR, "x/1"), d.deposer("ordonnance", J, DR, "x/2")


def test_nobody_reads_without_the_patient():
    d, analyse, ordonnance = ouvrir()
    for qui in (GARDE, Professionnel("x", "assureur")):
        with pytest.raises(Irregularite):
            d.consulter(J, qui)
    assert d.consulter(J, GARDE, accord=True) == [analyse, ordonnance]
    assert d.consulter(J, PHARMACIE, accord=True) == [ordonnance]
    d.entourer("garde", J)
    assert d.consulter(J, GARDE)
    with pytest.raises(Irregularite, match="accord"):
        d.consulter(date(2026, 11, 3), GARDE)
    assert len(d.lectures(J)) == 3 and not d.journal.verifier()


def test_hidden_from_all_but_its_author():
    d, analyse, ordonnance = ouvrir()
    d.masquer(analyse.code)
    assert d.consulter(J, GARDE, accord=True) == [ordonnance]
    assert d.consulter(J, DR, accord=True) == [analyse, ordonnance]
    d.bloquer("garde")
    with pytest.raises(Irregularite, match="bloqué"):
        d.consulter(J, GARDE, accord=True, urgence="Accident")
    d.bloquer("dr")
    autre = d.deposer("vaccin", J, PHARMACIE, "x/3")
    assert autre not in d.consulter(J, DR)


def test_an_emergency_is_explained_then_looked_into():
    d, *_ = ouvrir()
    assert d.consulter(J, GARDE, urgence="Personne inconsciente")
    (lecture,) = d.lectures(J)
    assert lecture["pourquoi"] == "En urgence : Personne inconsciente" and lecture["code"] in d.journal.a_examiner()
    d.urgence_permise = False
    with pytest.raises(Irregularite, match="refusé"):
        d.consulter(J, GARDE, urgence="Personne inconsciente")


def test_a_minor_may_keep_something_from_their_parents():
    d, *_ = ouvrir()
    secret = d.deposer("compte_rendu", J, DR, "x/4", cache_aux_parents=True)
    assert secret in d.consulter(J, GARDE, accord=True)
    assert secret not in d.documents_visibles(parent=True) and secret in d.documents_visibles()
    assert "Compte rendu" not in str(d.lectures(J, parent=True)) and "Compte rendu" in str(d.lectures(J))
