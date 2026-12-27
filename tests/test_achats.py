from datetime import date
from decimal import Decimal

import pytest

from modules.achats.commande import lancer_achats
from modules.achats.controles import avances, decoupage, habitudes, interets_declares, paiements_en_retard, subventions
from modules.achats.exemple import ACHATS, JOUR, SUBVENTIONS, derouler, ouvrir_comptes
from modules.achats.marche import Critere, Lot, Marche
from modules.achats.regles import lire_regles_achats, lire_regles_subventions
from modules.achats.subvention import Subvention
from modules.demarches.commande import DEMARCHES
from modules.demarches.dossier import ACCORD, REFUS, Dossier, lire_demarche
from modules.dette_publique.scenarios import RACINE
from modules.reglement import Irregularite
from modules.transparence.controles import Controle
from modules.transparence.registre import Interet, Organisme, Registre, Responsable
from modules.transparence.regles import lire_regles_transparence

FR = lire_regles_achats(ACHATS / "fr-commande-publique.toml")
ASSO = lire_regles_achats(ACHATS / "exemple-association.toml")
MAIRIE = "mairie"


def j(mois, jour, annee=2026):
    return date(annee, mois, jour)


def formalise(**options) -> Marche:
    """Three cleaning offers, in a call for offers above the European threshold."""
    m = Marche(FR, "collectivite", "Nettoyage", "services", j(4, 2), 220000, **options)
    m.publier(j(4, 3), ["BOAMP", "JOUE"], j(5, 4))
    for entreprise, montant in (("Alpha", 200000), ("Beta", 210000), ("Gamma", 250000)):
        m.recevoir(j(4, 20), entreprise, montant)
    return m


def direct(montant=10000, estimation=10000, **options) -> Marche:
    m = Marche(FR, "collectivite", "Chaises", "fournitures", j(4, 2), estimation, **options)
    m.recevoir(j(4, 3), "Alpha", montant)
    m.attribuer(j(4, 3), "Alpha", MAIRIE)
    return m


@pytest.mark.parametrize("chemin", sorted(ACHATS.glob("*.toml")), ids=lambda p: p.stem)
def test_every_file_covers_every_buyer_and_category_from_zero(chemin):
    r = lire_regles_achats(chemin)
    for acheteur in r.acheteurs or [""]:
        for categorie in r.categories:
            assert not r.procedures[r.procedure(acheteur, categorie, 0, j(12, 1))].concurrence


@pytest.mark.parametrize(
    "acheteur, categorie, montant, jour, voulue",
    [
        ("collectivite", "travaux", "99999.99", j(6, 1), "libre"),
        ("collectivite", "travaux", 100000, j(12, 31), "adaptee_publiee"),
        ("collectivite", "travaux", 139999, j(1, 1, 2027), "libre"),
        ("etat", "travaux", 5404000, j(6, 1), "formalisee"),
        ("collectivite", "services", 50000, j(3, 31), "adaptee"),
        ("collectivite", "services", 50000, j(4, 1), "libre"),
        ("collectivite", "fournitures", 150000, j(6, 1), "adaptee_publiee"),
        ("etat", "fournitures", 150000, j(6, 1), "formalisee"),
    ],
)
def test_french_thresholds_by_buyer_and_date(acheteur, categorie, montant, jour, voulue):
    assert FR.procedure(acheteur, categorie, montant, jour) == voulue


def test_rules_are_not_guessed_outside_what_they_describe():
    with pytest.raises(ValueError, match="à partir du 01/01/2026"):
        FR.procedure("etat", "travaux", 10, date(2025, 6, 1))
    with pytest.raises(ValueError, match="Acheteur inconnu"):
        FR.procedure("royaume", "travaux", 10, j(6, 1))
    with pytest.raises(TypeError):
        FR.procedure("etat", "travaux", 0.1, j(6, 1))


def test_the_notice_and_the_time_to_answer():
    m = Marche(FR, "collectivite", "Nettoyage", "services", j(4, 2), 220000)
    with pytest.raises(Irregularite, match="Publier l'avis"):
        m.recevoir(j(4, 3), "Alpha", 1000)
    with pytest.raises(Irregularite, match="JOUE"):
        m.publier(j(4, 3), ["BOAMP"], j(5, 4))
    with pytest.raises(Irregularite, match="03/05/2026"):
        m.publier(j(4, 3), ["BOAMP", "JOUE"], j(5, 2))
    assert m.evenements == []  # a refused step leaves no trace


def test_offers_stay_closed_until_the_last_day_and_late_ones_are_refused():
    m = formalise()
    with pytest.raises(Irregularite, match="fermées"):
        m.offres(j(5, 4))
    assert "montant" not in m.evenements[-1]
    with pytest.raises(Irregularite, match="après la date limite"):
        m.recevoir(j(5, 5), "Delta", 1)
    assert len(m.offres(j(5, 5))) == 3


def test_the_ranking_can_be_done_by_hand():
    m = formalise(criteres=(Critere("prix", "3/5"), Critere("qualité", "2/5")))
    with pytest.raises(Irregularite, match="pas de note"):
        m.classement(j(5, 5))
    for entreprise, notes in (("Alpha", (50, 60)), ("Beta", (90, 80)), ("Gamma", (100, 100))):
        for auteur, note in zip(("a", "b"), notes, strict=True):
            m.noter(j(5, 5), entreprise, "qualité", note, auteur)
    notes = dict(m.classement(j(5, 5)))
    assert float(notes["Alpha"]) == 0.6 * 100 + 0.4 * 55
    assert float(notes["Beta"]) == pytest.approx(60 * 200 / 210 + 0.4 * 85)
    assert float(notes["Gamma"]) == pytest.approx(60 * 200 / 250 + 40)
    with pytest.raises(Irregularite, match="mieux classée est celle de Beta"):
        m.attribuer(j(5, 6), "Alpha", MAIRIE)


def test_a_tie_is_settled_by_a_person_who_says_why():
    m = Marche(ASSO, "", "Tentes", "achat", j(4, 2), 2000)
    for e in ("Alpha", "Beta"):
        m.recevoir(j(4, 3), e, 1500)
    with pytest.raises(Irregularite, match="Égalité entre Alpha, Beta"):
        m.attribuer(j(4, 4), "Beta", "bureau")
    m.attribuer(j(4, 4), "Beta", "bureau", "Livre plus tôt, et seulement deux réponses")
    assert m._dernier("choix")["entreprise"] == "Beta"


def test_too_few_quotes_must_be_explained():
    m = Marche(ASSO, "", "Tentes", "achat", j(4, 2), 2000)
    m.recevoir(j(4, 3), "Alpha", 1500)
    with pytest.raises(Irregularite, match="1 offres pour 3 attendues"):
        m.attribuer(j(4, 4), "Alpha", "bureau")


def test_nobody_signs_before_the_others_were_told_and_the_wait_is_over():
    comptes = ouvrir_comptes()
    m = formalise()
    m.attribuer(j(5, 6), "Alpha", MAIRIE)
    with pytest.raises(Irregularite, match="Informer d'abord"):
        m.signer(j(5, 7), MAIRIE, comptes, "60632")
    lettres = m.informer(j(5, 7))
    assert set(lettres) == {"Beta", "Gamma"} and "95,2 sur 100" in lettres["Beta"]
    with pytest.raises(Irregularite, match="après le 18/05/2026"):
        m.signer(j(5, 18), MAIRIE, comptes, "60632")


def test_a_contract_without_credits_is_not_signed():
    comptes = ouvrir_comptes()
    m = formalise()
    m.attribuer(j(5, 6), "Alpha", MAIRIE)
    m.informer(j(5, 7))
    with pytest.raises(Irregularite, match="disponibles"):
        m.signer(j(5, 19), MAIRIE, comptes, "60632")
    assert m.titulaire is None and m.depense is None and comptes.engagements == {}


def test_a_price_over_the_threshold_needs_the_competition_it_skipped():
    m = direct(montant=61000, estimation=59000)
    with pytest.raises(Irregularite, match="sans mise en concurrence"):
        m.signer(j(4, 4), MAIRIE, ouvrir_comptes(), "60632")
    m = Marche(FR, "collectivite", "Pompe", "fournitures", j(4, 2), 95000)
    with pytest.raises(Irregularite, match="Cas de dispense inconnu"):
        m.dispenser(j(4, 2), "ami", "Je le connais", MAIRIE)
    m.dispenser(j(4, 2), "urgence", "Inondation du 1er avril", MAIRIE)
    m.recevoir(j(4, 2), "Alpha", 70000)
    m.attribuer(j(4, 2), "Alpha", MAIRIE)
    m.signer(j(4, 2), MAIRIE, ouvrir_comptes(), "60632")
    assert m.fiche()["dispense"].startswith("Urgence")


def test_small_lots_may_be_bought_apart_up_to_a_fifth_of_the_whole():
    lots = (Lot(300000), Lot(50000, a_part=True), Lot(20000, a_part=True))
    apart = Marche(FR, "collectivite", "Lot 2", "services", j(4, 2), 50000, lots=lots, lot=1)
    entier = Marche(FR, "collectivite", "Lot 1", "services", j(4, 2), 300000, lots=lots, lot=0)
    assert (apart.code_procedure, entier.code_procedure) == ("libre", "formalisee")
    with pytest.raises(Irregularite, match="20 %"):
        Marche(FR, "collectivite", "Lot 2", "services", j(4, 2), 70000, lots=(Lot(200000), Lot(70000, a_part=True)), lot=1)


def test_changes_add_up_and_stay_strictly_under_their_limit():
    comptes, m = ouvrir_comptes(), direct()
    m.signer(j(4, 4), MAIRIE, comptes, "60632")
    m.modifier(j(4, 5), 600, "faible", "Deux de plus", MAIRIE)
    with pytest.raises(Irregularite, match="10 % du montant de départ"):
        m.modifier(j(4, 6), 400, "faible", "Encore", MAIRIE)
    m.modifier(j(4, 6), 5000, "supplement", "Une salle de plus", MAIRIE)
    assert m.montant == 15600 and m.depense.promis == 1560000
    assert sum(e.reste for e in comptes.engagements.values()) == 1560000


def test_a_change_without_credits_leaves_the_promise_as_it_was():
    comptes, m = ouvrir_comptes(), direct(montant=55000, estimation=55000)
    m.signer(j(4, 4), MAIRIE, comptes, "60632")
    with pytest.raises(Irregularite, match="disponibles"):
        m.modifier(j(4, 5), 27000, "supplement", "Bien plus", MAIRIE)
    assert m.montant == 55000 and sum(e.reste for e in comptes.engagements.values()) == 5500000


def test_nothing_is_billed_before_it_is_done_and_tax_adds_up_to_the_cent():
    comptes, m = ouvrir_comptes(), direct(montant="100.01", estimation=100)
    m.signer(j(4, 4), MAIRIE, comptes, "60632", tva="55/1000")
    with pytest.raises(Irregularite, match="livré"):
        m.facturer(j(4, 5), 10, "F1", MAIRIE)
    for k in range(3):
        m.constater(j(4, 6), "33.33" if k else "33.35", "livraison", "service")
        m.payer(j(4, 6), m.facturer(j(4, 6), "33.33" if k else "33.35", f"F{k}", MAIRIE), "515", "comptable")
    assert m.depense.verse == m.depense.promis == 10551
    m.terminer(j(4, 7), MAIRIE)
    with pytest.raises(Irregularite, match="Il reste 0"):
        m.constater(j(4, 8), 1, "de trop", "service")


def test_whoever_orders_does_not_pay():
    comptes, m = ouvrir_comptes(), direct()
    m.signer(j(4, 4), MAIRIE, comptes, "60632")
    m.constater(j(4, 6), 10000, "livraison", "service")
    with pytest.raises(Irregularite, match="ne la règle pas"):
        m.payer(j(4, 7), m.facturer(j(4, 6), 10000, "F1", MAIRIE), "515", MAIRIE)


def test_late_payment_costs_interest_by_day_and_a_flat_sum():
    p = FR.paiement
    assert p.penalite(Decimal(36500), j(9, 30), j(9, 30)) == 0
    assert p.penalite(Decimal(36500), j(9, 30), j(10, 10)) == Decimal("104.00") + 40
    assert p.penalite(Decimal(36500), j(5, 1), j(5, 10)) is None  # rate of the first half of 2026 not in the file
    assert p.penalite(Decimal(36500), j(12, 31), j(1, 10, 2027)) is None  # nor the one of 2027


def test_an_interest_in_a_bidder_keeps_its_holder_out():
    registre = Registre(
        nom="Exemple",
        source="Inventé",
        organismes={"Alpha": Organisme("Alpha", "Alpha", "propreté")},
        responsables={"elu": Responsable("elu", "Personne A", "adjointe", j(1, 1))},
        interets=[Interet("elu", "Alpha", "participation", j(1, 1), declare_le=j(1, 5))],
    )
    regles = lire_regles_transparence(RACINE / "regles" / "transparence" / "fr-gouvernement.toml")
    m = formalise(interets=interets_declares(Controle(registre, regles, j(6, 1))))
    with pytest.raises(Irregularite, match="elu doit se retirer : parts dans une société, Alpha"):
        m.attribuer(j(5, 6), "Alpha", "elu")
    m.attribuer(j(5, 6), "Alpha", MAIRIE)


# --- Grants


def demande(montant=24000, sens=ACCORD) -> Dossier:
    d = Dossier(lire_demarche(DEMARCHES / "exemple-subvention-association.toml"), "fr/x", "Club")
    d.deposer(j(3, 2), {"association": "Club", "montant": montant, "objet": "projet"}, ["statuts", "comptes"])
    for etape in d.demarche.etapes:
        d.franchir(j(3, 9), etape)
    d.decider(j(3, 30), sens, "motif", "conseil", montant=montant)
    return d


def subvention(montant=24000, regles="fr-associations", cout=40000) -> Subvention:
    return Subvention(
        lire_regles_subventions(SUBVENTIONS / f"{regles}.toml"), demande(montant), "Stages", j(12, 31), cout and Decimal(cout)
    )


def test_a_grant_starts_from_a_request_that_was_accepted():
    with pytest.raises(Irregularite, match="pas été accordée"):
        Subvention(lire_regles_subventions(SUBVENTIONS / "fr-associations.toml"), demande(sens=REFUS), "x", j(12, 31))
    with pytest.raises(Irregularite, match="80 %"):
        subvention(4500, "exemple-groupe", cout=5000)


def test_the_agreement_is_needed_above_the_amount_not_at_it():
    assert not subvention(23000).convention_requise
    with pytest.raises(Irregularite, match="Au-delà de 23 000 €"):
        subvention(23001).engager(j(4, 1), MAIRIE, ouvrir_comptes(), "65748")


def test_payments_follow_the_agreement_and_the_unused_part_comes_back():
    comptes, s = ouvrir_comptes(), subvention()
    s.convenir(j(4, 8), "Trois stages", {j(4, 20): 16000, j(10, 20): 8000}, proportionnelle=True)
    s.engager(j(4, 8), MAIRIE, comptes, "65748")
    with pytest.raises(Irregularite, match="prévoit 0 €"):
        s.ordonner(j(4, 19), 16000, MAIRIE)
    s.payer(j(4, 21), s.ordonner(j(4, 20), 16000, MAIRIE), "515", "comptable")
    assert s.verse == 16000 and s.compte_rendu_avant() == date(2027, 6, 30)
    assert s.rendre_compte(j(9, 30), 20000) == 12000  # half the planned cost, half the grant
    assert s.a_rendre == 4000
    with pytest.raises(Irregularite, match="subvention est de 12 000 €"):
        s.ordonner(j(10, 20), 8000, MAIRIE)
    s.reclamer(j(10, 21), "75", "Projet réduit de moitié", MAIRIE)
    assert s.a_rendre == 0
    s.terminer(j(10, 22), MAIRIE)
    assert all(not e.reste for e in comptes.engagements.values())


def test_other_funding_lowers_what_the_project_needed():
    comptes, s = ouvrir_comptes(), subvention(20000)
    s.engager(j(4, 8), MAIRIE, comptes, "65748")
    assert s.echeancier() == {j(5, 29): 20000}
    s.payer(j(4, 21), s.ordonner(j(4, 20), 20000, MAIRIE), "515", "comptable")
    assert s.rendre_compte(j(11, 1), 40000, autres_recettes=25000) == 15000 and s.a_rendre == 5000


# --- What only shows across purchases


def test_the_example_shows_each_check():
    e = derouler()
    assert len(e.refus) == 3 and e.comptes.verifier() == []
    contrat = e.marches[0]
    assert contrat.montant == 127000 and contrat.depense.verse == 15240000
    assert [x["retard"] for x in contrat.evenements if x["genre"] == "paiement"] == [Decimal("561.08")]
    (point,) = decoupage(e.marches)
    assert point.qui == "mobilier scolaire" and "64 000 €" in point.quoi
    assert [p.qui for p in habitudes(e.marches)] == ["Meubles Lenoir"]
    assert len(paiements_en_retard(e.marches, JOUR)) == 1 == len(avances(e.marches))
    assert [p.genre for p in subventions(e.subventions, JOUR)] == ["versement en retard"]


def test_small_needs_that_stay_small_together_are_not_reported():
    assert decoupage([direct(famille="mobilier"), direct(famille="mobilier")]) == []


def test_only_contracts_above_the_amount_are_published():
    e = derouler()
    assert [m.fiche() is not None for m in e.marches] == [True, False, False, False]
    assert e.marches[0].fiche()["offres"] == 3


@pytest.mark.parametrize(
    "options, code",
    [
        ([], 0),
        (["travaux", "120000", "au=2026-06-01"], 0),
        (["achat", "20000", "regles=us-marches-federaux"], 0),
        (["achat", "2000", "regles=exemple-association"], 0),
        (["travaux", "beaucoup"], 2),
        (["bleu", "3"], 2),
        (["travaux", "3", "regles=absent"], 2),
        (["travaux"], 2),
    ],
)
def test_the_command_answers(options, code, capsys):
    assert lancer_achats(options) == code and capsys.readouterr().out


def test_a_bill_entered_late_is_still_due_from_the_day_it_came():
    comptes, m = ouvrir_comptes(), direct()
    m.signer(j(6, 1), MAIRIE, comptes, "60632")
    m.constater(j(6, 4), 10000, "livraison", "service")
    comptes.engager(j(6, 10), "depense", "60632", 5, "autre", "Une écriture passée entre-temps", MAIRIE)
    with pytest.raises(Irregularite, match="jour de l'inscription"):
        m.facturer(j(6, 8), 10000, "F1", MAIRIE)
    with pytest.raises(Irregularite, match="avant d'avoir eu lieu"):
        m.facturer(j(6, 8), 10000, "F1", MAIRIE, inscrit_le=j(6, 7))
    facture = m.facturer(j(6, 8), 10000, "F1", MAIRIE, inscrit_le=j(6, 11))
    assert comptes.factures[facture].echeance == j(7, 8) and m._dernier("facture")["inscrit_le"] == j(6, 11)
    with pytest.raises(Irregularite, match="avant le précédent"):
        m.payer(j(6, 9), facture, "515", "comptable", inscrit_le=j(6, 10))
    m.payer(j(6, 12), facture, "515", "comptable", inscrit_le=j(6, 15))
    assert comptes.verifier() == [] and m.depense.verse == 1000000


def test_nothing_is_billed_as_if_it_came_before_the_contract():
    m = direct()
    m.signer(j(6, 1), MAIRIE, ouvrir_comptes(), "60632")
    m.constater(j(6, 4), 10000, "livraison", "service")
    with pytest.raises(Irregularite, match="pas encore signé"):
        m.facturer(j(5, 30), 10000, "F1", MAIRIE, inscrit_le=j(6, 5))


def test_a_grant_can_be_entered_late_too():
    comptes, s = ouvrir_comptes(), subvention(20000)
    s.engager(j(4, 8), MAIRIE, comptes, "65748")
    comptes.engager(j(4, 22), "depense", "60632", 5, "autre", "Entre-temps", MAIRIE)
    ordre = s.ordonner(j(4, 20), 20000, MAIRIE, inscrit_le=j(4, 23))
    s.payer(j(4, 21), ordre, "515", "comptable", inscrit_le=j(4, 24))
    assert s.verse == 20000 and [e["jour"] for e in s.evenements[1:]] == [j(4, 20), j(4, 21)]
