from datetime import date

import pytest

from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite
from modules.regles.commande import lancer_regles
from modules.services_publics.abonnement import Abonnement, Facture, flux, lire_service
from modules.services_publics.commande import lancer_services, presenter_facture
from modules.services_publics.comptes import Comptes
from packs.commun import Dossier
from packs.fr import services

REGLES = RACINE / "regles" / "services"
EAU = lire_service(REGLES / "fr-angers-eau.toml")
DECHETS = lire_service(REGLES / "exemple-dechets.toml")
NULLES = [p.regle for p in EAU.parts]
ALM = "angers-loire-metropole"


def total(jour: date, volume: float = 120, **donnees) -> float:
    return round(sum(round(x, 2) for x in EAU.prix(jour, volume, 1, donnees).values()), 2)


# --- Prices


def test_les_factures_types_publiees_sont_retrouvees():
    """The council publishes these bills for 120 cubic metres, VAT included."""
    assert total(date(2026, 1, 1)) == 498.62 and total(date(2026, 4, 1)) == 515.08
    assert total(date(2026, 4, 1), raccorde=False) == 285.40


def test_une_facture_se_coupe_quand_le_tarif_change():
    debut, fin = date(2026, 3, 1), date(2026, 5, 1)  # 31 days at the old price, 30 at the new one
    assert EAU.periodes(debut, fin) == [(debut, date(2026, 4, 1)), (date(2026, 4, 1), fin)]
    parts = EAU.montants(debut, fin, 61, {})
    assert parts["part_eau"] == pytest.approx(40 * 61 / 365 + 31 * 1.45 + 30 * 1.58, abs=0.01)


def test_un_jour_sans_tarif_est_refuse():
    for jour in (date(2025, 12, 31), date(2027, 1, 1)):
        with pytest.raises(Irregularite, match="Aucun tarif connu"):
            EAU.prix(jour, 10, 1, {})
    with pytest.raises(Irregularite, match="à ne pas donner : volume"):
        EAU.prix(date(2026, 1, 1), 10, 1, {"volume": 3})


def test_un_autre_service_ne_demande_qu_un_fichier():
    a = Abonnement(DECHETS, "A-1", date(2024, 1, 1), donnees={"personnes": 6})
    a.relever(date(2025, 1, 1), 26)
    f = a.facturer(date(2025, 1, 3))
    assert f.total == 60 * 4 + 26 * 3  # a leap year is one year
    assert not a.anormale(f)
    with pytest.raises(Irregularite, match="pas de demande d'aide"):
        a.demander_aide(date(2025, 1, 4))


# --- A subscription


@pytest.fixture
def abonne() -> Abonnement:
    """Three years at 100 cubic metres, billed until 2026, then 90 in three months: a leak."""
    a = Abonnement(EAU, "A-1", date(2022, 12, 1), index=1000)
    a.relever(date(2023, 1, 1), 1000)
    a.relever(date(2026, 1, 1), 1300)
    return a


def test_une_fuite_reparee_est_plafonnee(abonne):
    abonne.relever(date(2026, 4, 1), 1390)
    # No price is known before 2026: that time counts as billed already.
    abonne.factures.append(Facture(1, date(2026, 1, 1), abonne.debut, date(2026, 1, 1), 300, dict.fromkeys(NULLES, 0.0)))
    f = abonne.facturer(date(2026, 4, 10))
    assert f.quantite == pytest.approx(90)
    assert f.habituelle == pytest.approx(300 / 1096 * 90) and abonne.anormale(f)
    with pytest.raises(Irregularite, match="au plus tard le 10/05/2026"):
        abonne.attester_reparation(date(2026, 5, 11), f.numero)
    avoir = abonne.attester_reparation(date(2026, 5, 10), f.numero)
    assert avoir.total < 0
    corrige = EAU.montants(f.debut, f.fin, 2 * f.habituelle, {})
    assert f.total + avoir.total == pytest.approx(sum(corrige.values()))
    assert abonne.solde(date(2026, 5, 10)) == pytest.approx(sum(corrige.values()), abs=0.01)
    with pytest.raises(Irregularite, match="déjà corrigée"):
        abonne.attester_reparation(date(2026, 5, 10), f.numero)


def test_un_abonnement_recent_n_a_pas_de_consommation_habituelle():
    a = Abonnement(EAU, "A-1", date(2026, 1, 1))
    a.relever(date(2026, 4, 1), 90)
    f = a.facturer(date(2026, 4, 2), habituelle=25)  # the neighbourhood's
    assert a.anormale(f)
    b = Abonnement(EAU, "A-2", date(2026, 1, 1))
    b.relever(date(2026, 4, 1), 90)
    assert not b.anormale(b.facturer(date(2026, 4, 2)))


def test_le_compteur_et_la_facture_se_suivent():
    a = Abonnement(EAU, "A-1", date(2026, 1, 1), index=50)
    with pytest.raises(Irregularite, match="Rien à facturer"):
        a.facturer(date(2026, 2, 1))
    a.relever(date(2026, 3, 1), 70)
    with pytest.raises(Irregularite, match="en arrière"):
        a.relever(date(2026, 4, 1), 60)
    with pytest.raises(Irregularite, match="suit le précédent"):
        a.relever(date(2026, 3, 1), 80)
    assert a.facturer(date(2026, 3, 2)).quantite == 20
    a.relever(date(2026, 4, 1), 75)
    assert a.facturer(date(2026, 4, 2)).debut == date(2026, 3, 1)


def test_impayes_relances_et_aide():
    a = Abonnement(EAU, "A-1", date(2026, 1, 1))
    a.relever(date(2026, 3, 1), 20)
    f = a.facturer(date(2026, 3, 2))  # due by 16 March
    assert a.relances(1, date(2026, 3, 16)) == []
    assert a.relances(1, date(2026, 3, 17)) == [("Première lettre", date(2026, 3, 17))]
    assert [j for _, j in a.relances(1, date(2026, 5, 1))] == [date(2026, 3, 17), date(2026, 4, 1), date(2026, 4, 16)]
    a.demander_aide(date(2026, 4, 10))  # two months for the fund to answer
    assert len(a.relances(1, date(2026, 6, 10))) == 2 and len(a.relances(1, date(2026, 6, 11))) == 3
    a.payer(date(2026, 6, 12), f.total)
    assert a.relances(1, date(2026, 6, 12)) == [] and a.solde(date(2026, 6, 12)) == 0


def test_un_paiement_solde_d_abord_la_plus_vieille_facture():
    a = Abonnement(EAU, "A-1", date(2026, 1, 1))
    for mois in (2, 3):
        a.relever(date(2026, mois, 1), 10 * mois)
        a.facturer(date(2026, mois, 2))
    un, deux = (f.total for f in a.factures)
    a.payer(date(2026, 3, 5), un + 1)
    assert a.restes(date(2026, 3, 5)) == {2: pytest.approx(deux - 1)}


def test_l_eau_ne_se_coupe_pas_dans_une_residence_principale():
    with pytest.raises(Irregularite, match="interdit de couper"):
        Abonnement(EAU, "A-1", date(2026, 1, 1)).couper()
    Abonnement(EAU, "A-1", date(2026, 1, 1), residence_principale=False).couper()


def test_les_factures_deviennent_des_ecritures():
    abonnes = []
    for code in ("A-1", "A-2"):
        a = Abonnement(EAU, code, date(2026, 1, 1))
        a.relever(date(2026, 3, 1), 20)
        a.facturer(date(2026, 3, 2))
        abonnes.append(a)
    lignes = flux(abonnes)
    assert {(e.vers, e.operation) for e in lignes} == {
        ("eau", "P11"),
        ("assainissement", "P11"),
        ("agence_eau", "D2"),
        ("etat", "D211"),
    }
    assert sum(e.montant for e in lignes) * 1e6 == pytest.approx(sum(f.total for a in abonnes for f in a.factures))


# --- Accounts


def test_les_vrais_comptes_se_lisent_en_entier():
    comptes, restes = services.lire(ALM)
    assert restes == {}
    par_nom = {c.nom: c for c in comptes.values()}
    eau, dechets, transports = (par_nom[x] for x in ("EAU-ALM", "DECHETS-ALM", "TRANSPORTS-ALM"))
    # The balance itself, internal entries and depreciation taken off: classes 7 and 6 of the water budget.
    assert eau.recettes / 1e6 == pytest.approx(35.88 - 2.16 - 0.66, abs=0.1)
    assert eau.depenses / 1e6 == pytest.approx(26.35 - 8.90, abs=0.1)
    assert eau.part("usagers") > 0.95 and dechets.part("taxe") > 0.8 and transports.part("taxe") > 0.6
    # A credit line drawn and paid back within the year is neither borrowing nor repayment.
    assert transports.postes["emprunts"] == 0 and transports.postes["remboursements"] / 1e6 == pytest.approx(15.68, abs=0.01)


def test_l_extrait_est_scelle_et_dit_sa_source():
    fiche = Dossier(services.RACINE / ALM).manifeste()["balance"]
    assert fiche["annee"] == services.ANNEE and fiche["licence"] and fiche["source"].startswith("https://")


def test_la_hausse_qui_equilibre():
    c = Comptes("x", "X", 2025, {"usagers": 10e6, "exploitation": 11e6, "remboursements": 1e6})
    assert c.epargne == -1e6 and c.epargne_nette == -2e6
    assert c.hausse(2e6) == pytest.approx(0.2)
    k = 1 + c.hausse(2e6, -0.2)
    assert 10e6 * k * k**-0.2 == pytest.approx(12e6) and k > 1.2
    for montant, elasticite in ((1e6, -1), (-10e6, 0)):
        with pytest.raises(ValueError):
            c.hausse(montant, elasticite)
    with pytest.raises(ValueError, match="unknown posts"):
        Comptes("x", "X", 2025, {"divers": 1})


# --- Commands


def test_les_commandes(capsys):
    cas = RACINE / "tests" / "services"
    assert "Total : 511,02 €" in presenter_facture(cas / "eau.toml")
    assert lancer_services([]) == 0 and "EAU-ALM" in capsys.readouterr().out
    assert lancer_services(["trouver=3", "elasticite=-0.2"]) == 0
    sortie = capsys.readouterr().out
    assert "EAU-ALM : +11,6 % sur le tarif" in sortie and "LOTISSEMENTS ECONOMIQUES ALM :" not in sortie
    assert lancer_services(["inconnu=1"]) == 2
    assert lancer_regles([str(cas / "taxe-dechets.toml")]) == 0 and "appartement : 174\n" in capsys.readouterr().out
