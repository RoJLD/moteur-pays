"""A cooperative from day to day: one voice each whatever the shares, and a surplus shared out by what each member bought."""

from datetime import date
from fractions import Fraction

import pytest

from modules.comptabilite.etats import en_flux
from modules.cooperative.cooperative import Cooperative, lire_cooperative
from modules.cooperative.exemple import derouler, lancer_cooperative
from modules.cooperative.statuts import REGLES, lire_statuts
from modules.reglement import Irregularite

TEXTE = (REGLES / "cooperatives" / "exemple-fr-cooperative.toml").read_text(encoding="utf-8")
STATUTS = lire_statuts("exemple-fr-cooperative")


def d(mois, jour=1, annee=2027):
    return date(annee, mois, jour)


def fiche(prenom, annee=1980):
    return {"prenom": prenom, "nom": "Exemple", "naissance": date(annee, 5, 2)}


def variante(tmp_path, *changements):
    texte = TEXTE
    for avant, apres in changements:
        assert avant in texte
        texte = texte.replace(avant, apres, 1)
    (tmp_path / "statuts.toml").write_text(texte, encoding="utf-8")
    return lire_statuts(tmp_path / "statuts.toml")


def fonder(statuts=STATUTS, parts=(10, 10)):
    """Lou presides, Sacha runs the shop."""
    c = Cooperative(statuts, "fr/essai")
    bureau = {"presidence": [(fiche("Lou"), parts[0])], "gestion": [(fiche("Sacha"), parts[1])]}
    codes = c.fonder(d(1), {"nom": "Essai"}, bureau, d(1), d(12, 31))
    return c, codes["presidence"][0], codes["gestion"][0]


def vendre(c, qui, jour, *ventes):
    for membre, montant in ventes:
        c.vendre(jour, montant, "512", "Caisse", qui, membre)


def approuver(c, qui, annee=2027, **partage):
    """The meeting adopts the accounts and the share-out."""
    lou, sacha = qui
    point = {"code": "comptes", "genre": "comptes", "objet": "Comptes", "annee": annee} | partage
    code = c.convoquer(d(1, 10, annee + 1), d(2, 1, annee + 1), [point], lou)
    s = c.ouvrir_seance(code, lou)
    s.arriver(lou, sacha)
    s.voter("comptes", {lou: "pour", sacha: "pour"})
    return c.conclure(d(2, 1, annee + 1), code, s.lever(), lou)


@pytest.mark.parametrize(
    "avant, apres, attendu",
    [
        ("valeur = 20", "valeur = 0", "worth something"),
        ("minimum = 1 ", "minimum = 0 ", "one share at least"),
        ('reserve = "3/20"', "reserve = 0.15", "fraction"),
        ('banque = "512"', 'banque = "1013"', "cash or bank"),
        ('dus = "457", ', "", "comptes: give"),
        ('"vendre", ', '"solder", ', "unknown acts"),
        ("[clients]", "[tiers]", "unknown field"),
    ],
)
def test_broken_statutes_are_refused(tmp_path, avant, apres, attendu):
    with pytest.raises(ValueError, match=attendu):
        variante(tmp_path, (avant, apres))


# --- Shares


def test_shares_are_paid_at_once_and_give_no_more_votes():
    c, lou, sacha = fonder(parts=(1, 100))
    assert c.montant_capital() == 202_000 == c.comptes.solde("512")
    assert c.electeurs(d(1)) == [lou, sacha]
    with pytest.raises(Irregularite, match="5 part"):
        c.adherer(d(2), {"nom": "Club"}, 4, lou, organisation=True)
    with pytest.raises(Irregularite, match="nombre entier"):
        c.souscrire(d(2), lou, 0, sacha)
    with pytest.raises(Irregularite, match="ne permet pas"):
        c.souscrire(d(2), lou, 1, lou)
    c.souscrire(d(2), lou, 3, sacha)
    assert c.parts(lou) == 4 and c.parts(lou, d(1, 31)) == 1 and c.electeurs(d(2)) == [lou, sacha]


def test_a_member_joins_once():
    c, lou, _ = fonder()
    with pytest.raises(Irregularite, match="déjà celle d'un membre"):
        c.adherer(d(2), lou, 1, lou)


def test_leaving_gives_the_shares_back_at_their_value():
    c, lou, sacha = fonder()
    camille = c.adherer(d(2), fiche("Camille"), 5, lou)
    c.quitter(d(3), camille, "Démission", lou)
    assert (None, "Rembourser les parts de 1 ancien(s) membre(s)") in c.a_faire(d(3))
    with pytest.raises(Irregularite, match="Il reste une somme"):
        c.effacer(d(3, 1, 2031), camille, lou)
    assert c.rembourser(d(4), camille, "Virement", sacha) == 10_000
    assert c.montant_capital() == 40_000 and c.parts(camille) == 0
    with pytest.raises(Irregularite, match="Aucune part"):
        c.rembourser(d(4), camille, "Virement", sacha)
    c.effacer(d(3, 1, 2031), camille, lou)
    assert c.verifier() == []


def test_capital_stays_above_its_floor():
    c, lou, sacha = fonder(parts=(1, 1))
    camille = c.adherer(d(2), fiche("Camille"), 20, lou)
    c.quitter(d(3), camille, "Démission", lou)
    with pytest.raises(Irregularite, match="plancher"):  # 40 € left of 440, where 110 must stay
        c.rembourser(d(3), camille, "Virement", sacha)
    c.souscrire(d(4), sacha, 4, sacha)  # 120 € left of 520: still short of 130
    with pytest.raises(Irregularite, match="plancher"):
        c.rembourser(d(4), camille, "Virement", sacha)
    c.souscrire(d(5), sacha, 1, sacha)  # 140 € left of 540, where 135 must stay
    assert c.rembourser(d(5), camille, "Virement", sacha) == 40_000


def test_whoever_leaves_bears_a_share_of_the_losses():
    c, lou, sacha = fonder()
    camille = c.adherer(d(2), fiche("Camille"), 10, lou)
    c.comptes.comptant(d(3), "depense", "613", 150, "Loyer", "Q", "512", sacha)
    assert approuver(c, (lou, sacha)) == ["Comptes 2027 approuvés"]
    assert c.comptes.solde("119") == 15_000
    c.quitter(d(3, 1, 2028), camille, "Démission", lou)
    assert c.rembourser(d(3, 2, 2028), camille, "Virement", sacha) == 15_000  # a third of 150 € is lost
    assert c.montant_capital() == 40_000 and c.comptes.solde("119") == 10_000


# --- Sales and the surplus


def test_a_surplus_follows_purchases_not_shares():
    c, lou, sacha = fonder(parts=(1, 99))
    vendre(c, sacha, d(6), (lou, 750), (sacha, 250))
    r = c.repartir(2027, "3/100", 400)
    assert r.legale == 15_000  # 3/20 of 1000 €
    assert r.interets == {lou: 60, sacha: 5_940}
    assert r.ristournes == {lou: 30_000, sacha: 10_000}
    assert r.legale + r.dus + r.statutaire == c.comptes.resultat(2027) == 100_000


def test_what_the_law_and_the_statutes_forbid():
    c, lou, sacha = fonder()
    with pytest.raises(Irregularite, match="Sans excédent"):
        c.repartir(2027, "1/100")
    vendre(c, sacha, d(6), (lou, 600), (None, 400))
    assert c.part_des_clients(2027) == Fraction(2, 5)
    with pytest.raises(Irregularite, match="ne dépasse pas 3 %"):
        c.repartir(2027, "4/100")
    with pytest.raises(Irregularite, match="ne dépassent pas 600,00"):  # the rest was made with other customers
        c.repartir(2027, 0, "600.01")
    with pytest.raises(Irregularite, match="négative"):
        c.repartir(2027, 0, -1)
    assert c.repartir(2027, 0, 600).statutaire == 25_000
    assert (None, "Ventes 2027 aux non-membres : 40 % du total, pour 20 % permis") in c.a_faire(d(7))


def test_the_reserve_stops_once_it_reaches_the_capital():
    c, lou, sacha = fonder(parts=(1, 1))
    vendre(c, sacha, d(6), (lou, 1000))
    assert c.repartir(2027).legale == 4_000  # the capital, less than 3/20 of the surplus


def test_interest_cannot_eat_the_reserve():
    c, lou, sacha = fonder(parts=(100, 100))
    vendre(c, sacha, d(6), (lou, 100))
    with pytest.raises(Irregularite, match="après la réserve : 85,00"):
        c.repartir(2027, "3/100")


def test_interest_counts_the_days_a_share_was_held():
    c, lou, sacha = fonder()
    camille = c.adherer(d(7, 2), fiche("Camille"), 10, lou)  # 183 days of 365
    vendre(c, sacha, d(8), (lou, 1000))
    assert c.repartir(2027, "3/100").interets == {lou: 600, sacha: 600, camille: 300}


def test_past_losses_are_made_good_first():
    c, lou, sacha = fonder()
    c.comptes.comptant(d(3), "depense", "613", 100, "Loyer", "Q", "512", sacha)
    approuver(c, (lou, sacha))
    vendre(c, sacha, d(3, 1, 2028), (lou, 300))
    r = c.repartir(2028, 0, 100)
    assert (r.pertes, r.legale, r.dus, r.statutaire) == (10_000, 3_000, 10_000, 7_000)
    approuver(c, (lou, sacha), 2028, ristournes=100)
    assert [c.comptes.solde(x) for x in ("119", "1061", "457", "1063")] == [0, -3_000, -10_000, -7_000]


def test_voted_then_paid():
    c, lou, sacha = fonder()
    vendre(c, sacha, d(6), (lou, 750), (sacha, 250))
    approuver(c, (lou, sacha), interet="1/100", ristournes=400)
    assert c.a_verser == {lou: 30_200, sacha: 10_200} and c.comptes.solde("457") == -40_400
    avant = c.comptes.solde("512")
    assert c.verser(d(3, 1, 2028), lou, "Virement", sacha) == 30_200
    assert c.comptes.solde("512") == avant - 30_200 and c.comptes.solde("457") == -10_200
    with pytest.raises(Irregularite, match="Rien à verser"):
        c.verser(d(3, 1, 2028), lou, "Virement", sacha)


def test_a_share_out_that_could_not_stand_is_refused_before_the_vote():
    c, lou, sacha = fonder()
    vendre(c, sacha, d(6), (lou, 100))
    point = {"code": "c", "genre": "comptes", "objet": "C", "annee": 2027, "ristournes": 100}
    with pytest.raises(Irregularite, match="ne dépassent pas 85,00"):
        c.convoquer(d(1, 10, 2028), d(2, 1, 2028), [point], lou)
    assert not c.reunions


def test_the_share_out_voted_is_the_one_sent():
    c, lou, sacha = fonder()
    vendre(c, sacha, d(6), (lou, 100), (sacha, 100))
    point = {"code": "c", "genre": "comptes", "objet": "C", "annee": 2027, "ristournes": 100}
    code = c.convoquer(d(1, 10, 2028), d(2, 1, 2028), [point], lou)
    c.ventes = [v for v in c.ventes if v.membre != lou]  # same books, other buyers
    with pytest.raises(Irregularite, match="a changé depuis la convocation"):
        c.ouvrir_seance(code, lou)


def test_a_sale_undone():
    c, lou, sacha = fonder()
    piece = c.vendre(d(2), 50, "512", "Caisse", sacha, lou)
    c.annuler_vente(d(2, 2), piece, "Erreur de caisse", sacha)
    assert c.achats(2027) == {} and c.comptes.solde("707") == 0
    with pytest.raises(Irregularite, match="Aucune vente"):
        c.annuler_vente(d(2, 2), piece, "x", sacha)
    with pytest.raises(Irregularite, match="enregistrer une vente à un client"):
        c.vendre(d(2, 3), 5, "512", "Caisse", sacha, "personnes-inconnu")


def test_the_review_comes_back():
    c, lou, _ = fonder()
    assert "Faire faire la révision coopérative" not in [x for _, x in c.a_faire(d(1, 1, 2031))]
    assert (d(1, 1, 2032), "Faire faire la révision coopérative") in c.a_faire(d(12, 1, 2031))
    c.noter_revision(d(12, 2, 2031), "Rapport 1", lou)
    assert "Faire faire la révision coopérative" not in [x for _, x in c.a_faire(d(12, 3, 2031))]


# --- The whole


def test_saved_then_read_again(tmp_path):
    c, _, _ = derouler()
    c.ecrire(tmp_path)
    lue = lire_cooperative(tmp_path, c.statuts, c.institution)
    champs = ("vie", "capital", "ventes", "a_rembourser", "a_verser", "mandats", "termes", "reunions", "revue", "organisation")
    assert all(getattr(lue, x) == getattr(c, x) for x in champs)
    (tmp_path / "vie.jsonl").write_text((tmp_path / "vie.jsonl").read_text().replace('"parts": 50', '"parts": 60'))
    with pytest.raises(Irregularite, match="altérés"):
        lire_cooperative(tmp_path, c.statuts, c.institution)


def test_the_example(capsys):
    assert lancer_cooperative([]) == 0
    page = capsys.readouterr().out
    assert "Présidence : nouveau mandat" in page and "Rembourser les parts de 1 ancien(s) membre(s)" in page
    assert lancer_cooperative(["x"]) == 2


def test_its_books_read_as_flows():
    c, _, _ = derouler()
    assert en_flux(c.comptes, 2027).ecritures
