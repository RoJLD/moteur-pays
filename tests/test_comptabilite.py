"""The books of a small institution: what they refuse, and what must stay true whatever is entered."""

import json
import random
from datetime import date
from decimal import Decimal

import pytest

from modules.comptabilite.commande import EXEMPLES, jouer, lancer_comptes
from modules.comptabilite.etats import alertes, balance, bilan, compte_de_resultat, echeances, en_flux, execution, rediger
from modules.comptabilite.livre import Comptes, Ligne, lire_comptes
from modules.comptabilite.regles import DOSSIER, lire_exact, lire_regles
from modules.comptabilite.tresorerie import Mouvement, position, prevoir, rapprocher, retards
from modules.reglement import Irregularite
from socle.institutions import Acteur, Institutions

COMMUNE, ASSOCIATION, QUARTIER = (lire_regles(x) for x in ("fr-commune-m57", "fr-association", "exemple-caisse-commune"))
BUDGET = [
    ("depense", "611", 60_000), ("depense", "6411", 40_000), ("depense", "023", 20_000),
    ("recette", "73111", 120_000),
    ("depense", "1641", 10_000), ("depense", "2151", 40_000),
    ("recette", "021", 20_000), ("recette", "1641", 30_000),
]  # fmt: skip


def d(mois, jour=1, annee=2027):
    return date(annee, mois, jour)


def commune(*, vote=True, caisse=100_000):
    c = Comptes(COMMUNE, "fr/essai")
    c.ouvrir(d(1), d(12, 31), "maire")
    c.reprendre(d(1), {"515": caisse, "102": -caisse}, "balance", "comptable")
    if vote:
        c.voter(2027, d(1, 2), BUDGET, "DEL-1", "maire", delegation="75/1000")
    return c


def facture(c, montant=1000, compte="611", jour=None, tiers="t", **suite):
    return c.ordonner(jour or d(3), "depense", compte, montant, tiers, "Objet", "F1", "maire", **suite)


def association():
    a = Comptes(ASSOCIATION, "fr/club")
    a.ouvrir(d(1), d(12, 31), "tresoriere")
    return a


def equilibre(c, annee):
    b = bilan(c, annee)
    return sum(b["actif"].values()) == sum(b["passif"].values())


# --- Amounts and rules


def test_amounts_are_exact():
    assert COMMUNE.lire_montant("12.34") == 1234 and COMMUNE.lire_montant(Decimal("0.1")) == 10
    with pytest.raises(TypeError):
        COMMUNE.lire_montant(0.1)
    for faux in ("0.001", "dix", "NaN", "Infinity"):
        with pytest.raises(ValueError):
            COMMUNE.lire_montant(faux)
    with pytest.raises(ValueError):
        QUARTIER.lire_montant("1.5")  # no cents in this currency
    assert COMMUNE.ecrire_montant(-123456789) == "−1 234 567,89 €" and QUARTIER.ecrire_montant(1500) == "1 500 ¥"


@pytest.mark.parametrize(
    "avant, apres, attendu",
    [
        ("limitatif = true", "limitatf = true", "unknown field"),
        ('B = "actif"', 'B = "actifs"', "unknown kinds"),
        ('section = "caisse", sens = "recette"', 'section = "casse", sens = "recette"', "unknown section"),
        ('tresorerie = ["B"]', 'tresorerie = ["Z"]', "tresorerie"),
        ('D = "T1"', 'D = "X1"', "X1"),
    ],
)
def test_broken_rules_are_refused(tmp_path, avant, apres, attendu):
    texte = (DOSSIER / "exemple-caisse-commune.toml").read_text(encoding="utf-8")
    assert avant in texte
    (tmp_path / "r.toml").write_text(texte.replace(avant, apres, 1), encoding="utf-8")
    with pytest.raises(ValueError, match=attendu):
        lire_regles(tmp_path / "r.toml")


# --- Voting a budget


def sans(compte):
    return [x for x in BUDGET if x[1] != compte]


@pytest.mark.parametrize(
    "lignes, motif",
    [
        ([*sans("73111"), ("recette", "73111", 119_000)], "il manque 1 000,00 €"),
        ([*sans("73111"), ("recette", "73111", 121_000)], "dépasse l'excédent reporté"),
        ([*sans("021"), ("recette", "021", 19_000), ("recette", "1321", 1000)], "doit égaler"),
        ([("depense", "999", 1)], "Aucun chapitre"),
        ([("depense", "73111", 1)], "pas un chapitre de depenses"),
        ([("depense", "611", -1)], "négatif"),
    ],
)
def test_an_unlawful_budget_is_refused(lignes, motif):
    with pytest.raises(Irregularite, match=motif):
        commune(vote=False).voter(2027, d(1, 2), lignes, "DEL-1", "maire")


def test_a_loan_is_not_repaid_by_a_loan():
    lignes = [("depense", "1641", 10_000), ("recette", "10226", 9_999), ("recette", "1641", 1)]
    with pytest.raises(Irregularite, match="ressources propres"):
        commune(vote=False).voter(2027, d(1, 2), lignes, "DEL-1", "maire")
    # A grant tied to a building does not count either; the tax does.
    lignes = [("depense", "1641", 10_000), ("recette", "1321", 10_000)]
    with pytest.raises(Irregularite, match="ressources propres"):
        commune(vote=False).voter(2027, d(1, 2), lignes, "DEL-1", "maire")
    commune(vote=False).voter(2027, d(1, 2), [("depense", "1641", 10_000), ("recette", "10226", 10_000)], "DEL-1", "maire")


def test_a_surplus_carried_over_may_stay_unspent():
    lignes = [("recette", "002", 500), ("recette", "73111", 100), ("depense", "611", 100)]
    commune(vote=False).voter(2027, d(1, 2), lignes, "DEL-1", "maire")


def test_a_change_must_balance_too_and_keep_what_is_spent():
    c = commune()
    facture(c, 59_000)
    with pytest.raises(Irregularite, match="il manque"):
        c.modifier(2027, d(4), [("depense", "611", 500)], "DEL-2", "maire")
    with pytest.raises(Irregularite, match="déjà dépensés"):
        c.modifier(2027, d(4), [("depense", "611", -5_000), ("depense", "6411", 5_000)], "DEL-2", "maire")
    c.modifier(2027, d(4), [("depense", "611", 500), ("recette", "73111", 500)], "DEL-2", "maire")
    assert c.disponible(2027, "011") == 150_000
    with pytest.raises(Irregularite, match="déjà voté"):
        c.voter(2027, d(4), BUDGET, "DEL-3", "maire")


# --- Spending it


def test_nothing_is_spent_beyond_a_chapter():
    c = commune()
    e = c.engager(d(2), "depense", "611", 50_000, "t", "Marché", "maire")
    with pytest.raises(Irregularite, match="10 000,00 € disponibles"):
        facture(c, 10_001)
    facture(c, 55_000, engagement=e)  # 50,000 held for it, and 5,000 still free
    assert c.disponible(2027, "011") == 500_000 and c.engagements[e].reste == 0
    with pytest.raises(Irregularite, match="déjà soldé"):
        facture(c, 1, engagement=e)


def test_a_commitment_gives_back_what_is_not_spent():
    c = commune()
    e = c.engager(d(2), "depense", "611", 50_000, "t", "Marché", "maire")
    facture(c, 30_000, engagement=e, solde=True)
    assert c.disponible(2027, "011") == 3_000_000
    e2 = c.engager(d(3), "depense", "611", 30_000, "t", "Marché", "maire")
    c.degager(d(4), e2, "Abandon", "maire")
    assert c.disponible(2027, "011") == 3_000_000
    e3 = c.engager(d(4), "depense", "611", 10, "t", "Marché", "maire")
    with pytest.raises(Irregularite, match="autre tiers"):
        facture(c, 5, jour=d(4), engagement=e3, tiers="quelqu'un d'autre")


def test_the_mayor_moves_credits_within_limits():
    c = commune()
    with pytest.raises(Irregularite, match="seul un vote"):
        c.virer(2027, d(3), "6411", "611", 100, "maire")
    c.modifier(2027, d(3), [("depense", "65748", 1000), ("recette", "73111", 1000)], "DEL-2", "maire")
    # 7.5 % of 101,000 of real expenses; the transfer to investment is not one.
    with pytest.raises(Irregularite, match="7 575,00 €"):
        c.virer(2027, d(3), "611", "65748", 7_576, "maire")
    c.virer(2027, d(3), "611", "65748", 7_575, "maire")
    with pytest.raises(Irregularite, match="limités"):
        c.virer(2027, d(3), "611", "65748", 1, "maire")
    c.virer(2027, d(3), "611", "60612", 20_000, "maire")  # inside a chapter, no limit
    for ailleurs in ("2151", "023"):  # the other section, or the transfer that balances it
        with pytest.raises(Irregularite, match="même section"):
            c.virer(2027, d(3), "611", ailleurs, 1, "maire")


def test_the_council_cannot_delegate_more_than_the_law():
    with pytest.raises(Irregularite, match="dépasse"):
        commune(vote=False).voter(2027, d(1, 2), BUDGET, "DEL-1", "maire", delegation="1/10")


def test_before_the_vote_only_a_share_of_last_year():
    c = commune()
    c.ouvrir(d(1, annee=2028), d(12, 31, 2028), "maire")
    janvier, mai = d(1, 5, 2028), d(5, 2, 2028)
    with pytest.raises(Irregularite, match="100 000,00 € disponibles"):  # not the transfer to investment
        facture(c, 100_001, jour=janvier)
    facture(c, 1_000, jour=janvier)
    with pytest.raises(Irregularite, match="n'a pas autorisé"):
        facture(c, 100, "2151", janvier)
    with pytest.raises(Irregularite, match="1/4"):
        c.autoriser(2028, janvier, "investissement", "1/3", "DEL-9", "maire")
    c.autoriser(2028, janvier, "investissement", "1/4", "DEL-9", "maire")
    facture(c, 9_000, "2151", janvier)
    with pytest.raises(Irregularite, match="1 000,00 € disponibles"):  # a quarter of 40,000, loan left out
        facture(c, 1_001, "2151", janvier)
    facture(c, 10_000, "1641", janvier)  # a loan instalment does not wait
    with pytest.raises(Irregularite, match="pris fin le 15/04/2028"):
        facture(c, 100, "2151", mai)


def test_without_any_budget_nothing_is_spent():
    with pytest.raises(Irregularite, match="n'est pas voté"):
        facture(commune(vote=False))


def test_who_orders_does_not_pay():
    c = commune()
    f = facture(c)
    with pytest.raises(Irregularite, match="ne la règle pas"):
        c.regler(d(3, 2), f, "515", "maire")
    with pytest.raises(Irregularite, match="d'une autre"):
        c.comptant(d(3, 2), "depense", "611", 1, "x", "y", "515", "maire")
    with pytest.raises(Irregularite, match="d'une autre"):
        c.ecrire(d(3, 2), "x", [Ligne("611", debit=1), Ligne("515", credit=1)], "y", "maire")
    c.regler(d(3, 2), f, "515", "comptable")
    with pytest.raises(Irregularite, match="il reste 0,00 €"):
        c.regler(d(3, 2), f, "515", "comptable")


def test_no_payment_without_cash():
    c = commune(caisse=500)
    f = facture(c)
    with pytest.raises(Irregularite, match="Trésorerie insuffisante"):
        c.regler(d(3, 2), f, "515", "comptable")
    c.regler(d(3, 2), f, "515", "comptable", montant=500)
    assert c.factures[f].reste == 50_000 and position(c, d(3, 2)) == 0


def test_rights_are_checked_when_given():
    c = Comptes(COMMUNE, "fr/essai", autorise=lambda qui, geste, jour: (qui, geste) == ("maire", "cloturer"))
    c.ouvrir(d(1), d(12, 31), "maire")
    with pytest.raises(Irregularite, match="ne permet pas de passer une écriture"):
        c.reprendre(d(1), {"515": 1, "102": -1}, "x", "maire")


# --- Entries


@pytest.mark.parametrize(
    "lignes, motif",
    [
        ([Ligne("611", debit=2), Ligne("401", credit=1)], "équilibrée"),
        ([Ligne("611", debit=1, credit=1)], "un débit ou un crédit"),
        ([Ligne("999", debit=1), Ligne("401", credit=1)], "plan de comptes"),
        ([Ligne("6811", debit=1, chapitre="042"), Ligne("28", credit=1)], "même montant"),
        ([], "vide"),
    ],
)
def test_a_wrong_entry_is_refused(lignes, motif):
    c = commune()
    avant = c.tete
    with pytest.raises(Irregularite, match=motif):
        c.ecrire(d(3), "x", lignes, "y", "maire")
    assert c.tete == avant


def test_volunteer_work_balances_apart_and_never_moves_the_result():
    a = association()
    with pytest.raises(Irregularite, match="équilibrée"):
        a.ecrire(d(3), "x", [Ligne("864", debit=5), Ligne("756", credit=5)], "y", "t")
    a.ecrire(d(3), "x", [Ligne("864", debit=5), Ligne("875", credit=5)], "y", "t")
    assert a.resultat(2027) == 0 and compte_de_resultat(a, 2027)["pied"] == {"864": 500, "875": -500} and equilibre(a, 2027)


def test_a_mistake_is_undone_not_erased():
    c = commune()
    e = c.engager(d(2), "depense", "611", 2_000, "t", "Marché", "maire")
    f = facture(c, 1_500, engagement=e)
    r = c.regler(d(3, 2), f, "515", "comptable")
    with pytest.raises(Irregularite, match="annuler d'abord son règlement"):
        c.contrepasser(d(3, 3), f, "erreur", "maire")
    c.contrepasser(d(3, 3), r, "erreur", "comptable")
    assert c.factures[f].reste == 150_000 and position(c, d(3, 3)) == 10_000_000
    c.contrepasser(d(3, 3), f, "erreur", "maire")
    assert c.engagements[e].reste == 200_000 and c.disponible(2027, "011") == 5_800_000 and not retards(c, d(12))
    assert c.solde("611") == 0 and len(c.pieces) == 5
    with pytest.raises(Irregularite, match="déjà annulée"):
        c.contrepasser(d(3, 3), f, "erreur", "maire")


def test_days_only_go_forward():
    c = commune()
    facture(c, jour=d(5))
    with pytest.raises(Irregularite, match="jour de l'inscription"):
        facture(c, jour=d(4))
    facture(c, jour=d(4), inscrit_le=d(5))
    with pytest.raises(Irregularite, match="avant d'avoir eu lieu"):
        facture(c, jour=d(6), inscrit_le=d(5))
    with pytest.raises(Irregularite, match="Aucun exercice"):
        facture(c, jour=d(1, annee=2030))


# --- The register


def test_the_register_shows_any_change(tmp_path):
    c = commune()
    c.regler(d(3, 2), facture(c), "515", "comptable")
    chemin = tmp_path / "r.jsonl"
    c.ecrire_fichier(chemin)
    relu = lire_comptes(chemin, COMMUNE, "fr/essai")
    assert relu.tete == c.tete and relu.verifier(c.tete) == []
    entrees = [json.loads(x) for x in chemin.read_text(encoding="utf-8").splitlines()]
    entrees[-1]["contenu"]["libelle"] = "Autre chose"
    chemin.write_text("\n".join(json.dumps(x) for x in entrees), encoding="utf-8")
    with pytest.raises(Irregularite, match="altéré"):
        lire_comptes(chemin, COMMUNE, "fr/essai")
    ancienne, c.entrees = c.tete, c.entrees[:-1]
    assert c.verifier() == [] and "coupée" in c.verifier(ancienne)[0]


def etat(c):
    return c.exercices, c.mouvements, c.clotures, c.engagements, c.factures, c.caisse, c.annulees


@pytest.mark.parametrize("graine", range(12))
def test_whatever_happens_the_books_hold(tmp_path, graine):
    """Random operations, lawful or not: balances, credits and a second reading must agree at the end."""
    hasard, c, jour, refus = random.Random(graine), commune(caisse=20_000), 3, 0
    for _ in range(150):
        jour = min(jour + hasard.randrange(4), 360)
        quand = date.fromordinal(d(1).toordinal() + jour)
        montant, compte = hasard.randrange(1, 6_000), hasard.choice(["611", "6411", "2151", "1641"])
        ouvert = hasard.choice([None, *(e.numero for e in c.engagements.values() if e.reste)])
        try:
            match hasard.randrange(7):
                case 0:
                    c.engager(quand, "depense", compte, montant, "t", "o", "maire")
                case 1 | 2:
                    compte = c.engagements[ouvert].poste[2] if ouvert else compte
                    facture(c, montant, compte, quand, engagement=ouvert, solde=ouvert is not None and hasard.random() < 0.3)
                case 3:
                    c.ordonner(quand, "recette", hasard.choice(["73111", "1641"]), montant, "t", "o", "p", "maire")
                case 4 | 5:
                    c.regler(quand, hasard.choice([*c.factures, "rien"]), "515", "comptable")
                case 6:
                    c.contrepasser(quand, hasard.choice([*c.pieces]), "erreur", "comptable")
        except Irregularite:
            refus += 1
    assert 0 < refus < 150
    assert equilibre(c, 2027) and all(c.disponible(2027, ch) >= 0 for ch in ("011", "012", "16", "21"))
    assert position(c, d(12, 31)) == c.solde("515") >= 0
    assert sum(x for x, _ in balance(c, 2027).values()) == sum(x for _, x in balance(c, 2027).values())
    # What is owed in the books is what the open bills say.
    assert sum(f.reste for f in c.factures.values() if f.sens == "depense") == -(c.solde("40") + c.solde("421"))
    assert c.resultat(2027) == c.resultats_budget(2027)["fonctionnement"]
    c.ouvrir(d(1, annee=2028), d(12, 31, 2028), "maire")
    c.cloturer(2027, d(2, annee=2028), "DEL-5", "comptable")
    assert equilibre(c, 2027) and equilibre(c, 2028) and c.solde("6") == c.solde("7") == 0
    c.ecrire_fichier(tmp_path / "r.jsonl")
    assert etat(lire_comptes(tmp_path / "r.jsonl", COMMUNE, "fr/essai")) == etat(c)


# --- The end of a year


def test_the_surplus_covers_investment_first():
    c = jouer(lire_exact(EXEMPLES / "commune.toml"))
    # 105,000 spent, 10,000 of depreciation; works and grant still to come cancel out.
    assert c.proposer_affectation(2027) == {"besoin": 9_500_000, "reserve": 7_280_000, "libre": 0}
    assert c.solde("1068") == -7_280_000 and c.solde("12") == 0
    assert [e.annee for e in c.engagements.values()] == [2028, 2028]
    # The works promised last year go on before any vote.
    f = c.ordonner(d(3, annee=2028), "depense", "2151", 50_000, "entreprise_voirie", "Solde", "V-40", "mairie",
                   engagement="E-2027-0001")  # fmt: skip
    assert c.factures[f].reste == 5_000_000
    report = [("depense", "001", 95_000), ("recette", "1068", 72_800), ("recette", "10226", 22_200)]
    c.voter(2028, d(3, 2, 2028), report, "DEL-2028-9", "mairie")
    assert c.resultats_budget(2028)["investissement"] == -9_500_000 + 7_280_000 - 5_000_000


def test_a_surplus_kept_for_running_costs_too_soon_is_refused():
    fiche = lire_exact(EXEMPLES / "commune.toml")
    fiche["operations"][-1]["parts"] = {"110": 72_800}
    with pytest.raises(Irregularite, match="couvrir la section investissement"):
        jouer(fiche)
    fiche["operations"][-1]["parts"] = {"1068": 72_801}
    with pytest.raises(Irregularite, match="résultat à affecter est de 72 800,00 €"):
        jouer(fiche)


def test_a_closed_year_stays_closed():
    c = commune()
    f = facture(c)
    with pytest.raises(Irregularite, match="une fois terminé"):
        c.cloturer(2027, d(12), "DEL-5", "comptable")
    apres = d(2, annee=2028)
    with pytest.raises(Irregularite, match="Ouvrir d'abord"):
        c.cloturer(2027, apres, "DEL-5", "comptable")
    c.ouvrir(d(1, annee=2028), d(12, 31, 2028), "maire")
    facture(c, 200, jour=d(12, 31), inscrit_le=d(1, 15, 2028))  # a late bill still reaches its own year
    c.cloturer(2027, apres, "DEL-5", "comptable")
    with pytest.raises(Irregularite, match="est clos"):
        facture(c, jour=d(12), inscrit_le=apres)
    with pytest.raises(Irregularite, match="propre exercice"):
        c.contrepasser(apres, f, "erreur", "maire")
    c.regler(apres, f, "515", "comptable")  # what was owed is still paid
    c.affecter(2027, apres, {"119": -1200}, "DEL-6", "comptable")
    with pytest.raises(Irregularite, match="déjà affecté"):
        c.affecter(2027, apres, {"119": -1200}, "DEL-6", "comptable")
    assert c.solde("119") == 120_000 and c.solde("12") == 0 and equilibre(c, 2028)


def test_money_given_for_a_project_waits_for_it():
    a = association()

    def argent(jour, sens, compte, montant):
        a.comptant(jour, sens, compte, montant, "x", "y", "512", "t", projet="jardin")

    argent(d(2), "recette", "741", 1000)
    argent(d(2), "recette", "7541", 300)
    argent(d(3), "depense", "606", 400)
    a.mettre_de_cote(2027, "t", inscrit_le=d(12, 31))
    assert (a.solde("194"), a.solde("196"), a.resultat(2027)) == (-60_000, -30_000, 0)
    assert a.mettre_de_cote(2027, "t", inscrit_le=d(12, 31)) == []  # twice changes nothing
    a.ouvrir(d(1, annee=2028), d(12, 31, 2028), "t")
    a.cloturer(2027, d(2, annee=2028), "AG", "t")
    argent(d(3, annee=2028), "depense", "606", 700)
    a.mettre_de_cote(2028, "t", inscrit_le=d(12, 31, 2028))
    assert (a.solde("194"), a.solde("196"), a.resultat(2028)) == (0, -20_000, 0) and equilibre(a, 2028)
    argent_de_plus = a.comptant(d(12, 31, 2028), "depense", "606", 900, "x", "y", "512", "t", projet="jardin")
    a.mettre_de_cote(2028, "t", inscrit_le=d(12, 31, 2028))
    assert argent_de_plus and a.solde("196") == 0 and a.resultat(2028) == -70_000  # beyond what was given, the body pays


def test_an_association_is_warned_not_stopped():
    a = association()
    a.voter(2027, d(1), [("depense", "606", 100)], "RES-1", "t")
    a.comptant(d(2), "depense", "606", 150, "x", "y", "512", "t")
    assert alertes(a, 2027) == ["Achats : 50,00 € de plus que prévu"] and position(a, d(2)) == -15_000


# --- Cash


def test_cash_ahead():
    c = commune(caisse=1_000)
    facture(c, 800, jour=d(3))
    c.ordonner(d(3), "recette", "73111", 500, "etat", "Impôts", "p", "maire", echeance=d(3, 20))
    p = prevoir(c, d(3), d(6), [Mouvement(d(4, 5), -90_000, "Paie"), Mouvement(d(9), -1, "Trop loin")])
    assert [(m.jour, x) for m, x in p.mouvements] == [(d(3, 20), 150_000), (d(3, 31), 70_000), (d(4, 5), -20_000)]
    assert p.creux == (d(4, 5), -20_000) and p.decouvert == d(4, 5) and p.fin == -20_000
    assert [f.echeance for f in retards(c, d(4))] == [d(3, 20), d(3, 31)] and retards(c, d(3, 20)) == []
    assert prevoir(c, d(5), d(6)).mouvements[0][0].jour == d(5)  # late bills count from today


def test_the_bank_and_the_books():
    a = association()
    for jour, montant in ((d(2, 1), 50), (d(2, 3), 50), (d(2, 10), 70)):
        a.comptant(jour, "recette", "756", montant, "Cotisation", "r", "512", "t")
    releve = [Mouvement(d(2, 4), 5_000, "VIR"), Mouvement(d(2, 2), 5_000, "VIR"), Mouvement(d(2, 28), -300, "FRAIS")]
    r = rapprocher(a, "512", releve, d(2), d(2, 28))
    assert [(b.jour, m.jour) for b, m in r.trouves] == [(d(2, 2), d(2, 1)), (d(2, 4), d(2, 3))]
    assert [m.libelle for m in r.banque_seule] == ["FRAIS"] and [m.montant for m in r.livre_seul] == [7_000]


def test_legal_dates():
    c = commune(vote=False)
    assert echeances(c, d(3)) == ["À faire avant le 15/04/2027 : voter le budget 2027"]
    assert len(echeances(c, d(7, annee=2028))) == 2 and "En retard" in echeances(c, d(7, annee=2028))[1]


# --- Other bodies, other formats


def test_a_body_unlike_the_french_ones():
    q = Comptes(QUARTIER, "xx/quartier")
    q.ouvrir(date(2027, 4, 1), date(2028, 3, 31), "a")
    q.voter(2027, date(2027, 4, 1), [("depense", "D1", 5_000), ("recette", "R1", 8_000)], "1", "a")
    q.comptant(date(2027, 5, 1), "recette", "R1", 8_000, "Contributions", "r", "B1", "a")
    with pytest.raises(Irregularite, match="Fêtes : 0 ¥ disponibles"):
        q.comptant(date(2027, 6, 1), "depense", "D2", 1, "Fête", "r", "B1", "a")
    q.comptant(date(2028, 1, 9), "depense", "D1", 4_500, "Toit", "r", "B1", "a")
    assert q.exercice(2027).nom == "2027-2028" and q.resultat(2027) == 3_500 and equilibre(q, 2027)
    with pytest.raises(ValueError, match="flux"):
        en_flux(q, 2027)


@pytest.mark.parametrize("nom, recu, verse", [("association", 10_120, 6_573.15), ("commune", 316_500, 338_700)])
def test_the_books_feed_the_shared_ledger(nom, recu, verse):
    c = jouer(lire_exact(EXEMPLES / f"{nom}.toml"))
    code = c.institution.partition("/")[2]
    acteurs = {k: Acteur(k, "association", "communal", source="inventé") for k in (code, "etat")}
    pays = Institutions(acteurs=acteurs)
    for vote in (False, True):
        assert en_flux(c, 2027, vote=vote).erreurs(pays) == []
    jeu = en_flux(c, 2027)
    assert sum(x.montant for x in jeu.recettes({code}, 2027)) * 1e6 == pytest.approx(recu)
    assert sum(x.montant for x in jeu.depenses({code}, 2027)) * 1e6 == pytest.approx(verse)


@pytest.mark.parametrize("nom", ["association", "commune"])
def test_the_examples_read_well(nom, capsys, tmp_path):
    assert lancer_comptes([nom, str(tmp_path / "r.jsonl")]) == 0
    page = capsys.readouterr().out
    assert "Compte de résultat" in page and "Bilan au 31/12/2027" in page and (tmp_path / "r.jsonl").is_file()
    c = jouer(lire_exact(EXEMPLES / f"{nom}.toml"))
    assert rediger(c, 2027) in page and execution(c, 2027) and equilibre(c, 2027)


def test_a_file_says_which_operation_fails():
    fiche = lire_exact(EXEMPLES / "association.toml")
    fiche["operations"][3]["montant"] = -5
    with pytest.raises(Irregularite, match="Opération 4, comptant"):
        jouer(fiche)
    fiche["operations"][3]["geste"] = "effacer"
    with pytest.raises(ValueError, match="unknown `geste`"):
        jouer(fiche)
