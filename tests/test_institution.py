"""An institution made from a file: the pieces for money fit together, whichever are chosen."""

from datetime import date
from itertools import combinations

import pytest

from modules.association import exemple as exemple_association
from modules.cooperative.cooperative import Cooperative
from modules.institution.exemple import derouler, lancer_institution
from modules.institution.fabrique import PIECES, assembler, creer, lire_statuts, relire
from modules.institution.institution import Institution
from modules.institution.statuts import REGLES
from modules.reglement import Irregularite

CAFE = (REGLES / "institutions" / "exemple-fr-cafe-associatif.toml").read_text(encoding="utf-8")
TABLES = {
    "cotisations": '[tarifs]\nplein = { nom = "Plein", montant = 10 }',
    "parts": "[parts]\nvaleur = 20",
    "partage": '[partage]\nreserve = "3/20"\ninteret_max = "3/100"',
}
COMPTES = {
    "cotisations": 'cotisations = "75"', "dons": 'dons = "75"', "ventes": 'ventes = "707"', "report": 'excedent = "110"',
    "parts": 'capital = "1013", banque = "512"', "partage": 'legale = "1061", statutaire = "1063", dus = "457"',
}  # fmt: skip
VALIDES = [
    [*libres, resultat]
    for n in range(5)
    for libres in combinations(("cotisations", "dons", "parts", "ventes"), n)
    for resultat in ("report", "partage")
    if resultat == "report" or {"parts", "ventes"} <= set(libres)
]


def d(mois, jour=1, annee=2027):
    return date(annee, mois, jour)


def fiche(prenom):
    return {"prenom": prenom, "nom": "Exemple", "naissance": date(1980, 5, 2)}


def ecrire(tmp_path, pieces):
    """The statutes of an institution with these pieces, on the accounts of a cooperative, which name them all."""
    gestes = ["convoquer", "inscrire", "encaisser", "declarer", "budgeter", "engager", "ordonner", "payer", "ecrire", "cloturer"]
    texte = f"""
nom = "Essai"
source = "Essai"
pieces = {pieces}
registres = "fr-association"
comptabilite = "fr-cooperative"
assemblee = "exemple-cooperative"
votes = {{ ordinaire = "exemple-majorite-simple", election = "exemple-election-bureau" }}
comptes = {{ {", ".join([COMPTES[p] for p in pieces] + ['deficit = "119"'])} }}
vote = {{ a_jour = true }}
[fonctions]
gestion = {{ nom = "Gestion", nombre = 2, minimum = 1, gestes = {gestes + ["vendre"] * ("ventes" in pieces)} }}
"""
    chemin = tmp_path / "statuts.toml"
    chemin.write_text("\n".join([texte, *(TABLES[p] for p in pieces if p in TABLES)]), encoding="utf-8")
    return chemin


@pytest.mark.parametrize("pieces", VALIDES, ids="+".join)
def test_every_set_of_pieces_lives_a_year(tmp_path, pieces):
    chemin = ecrire(tmp_path, pieces)
    x = creer(chemin, "essai")
    voulu = {k: v for k, v in {"tarif": "plein", "parts": 2}.items() if k in x.ENTREE} or None
    lou, noa = x.fonder(d(1), {"nom": "Essai"}, {"gestion": [(fiche("Lou"), voulu), (fiche("Noa"), voulu)]}, d(1), d(12, 31))[
        "gestion"
    ]
    alix = x.adherer(d(2), fiche("Alix"), voulu, lou)
    attendu = 0
    if "cotisations" in pieces:
        assert x.empechement(alix, d(2)) == "cotisation à régler"
        for appel in list(x.appels):
            x.encaisser(d(2, 2), appel, "512", f"Reçu {appel}", lou)
        attendu += 3_000
    if "dons" in pieces:
        x.donner(d(2, 3), 7, "512", "Virement", lou)
        attendu += 700
    if "ventes" in pieces:
        x.vendre(d(2, 4), 100, "512", "Caisse", lou, alix)
        attendu += 10_000
    assert x.electeurs(d(3)) == [lou, noa, alix] and x.comptes.resultat(2027) == attendu
    assert x.comptes.solde("512") == attendu + 12_000 * ("parts" in pieces)

    point = {"code": "c", "genre": "comptes", "objet": "Comptes", "annee": 2027} | (
        {"ristournes": 40} if "partage" in pieces else {}
    )
    if "report" in pieces:
        with pytest.raises(Irregularite, match="champs inconnus"):
            x.convoquer(d(1, 5, 2028), d(1, 31, 2028), [point | {"ristournes": 40}], lou)
    code = x.convoquer(d(1, 5, 2028), d(1, 25, 2028), [point], lou)
    if "cotisations" in pieces:
        x.comptes.ouvrir(d(1, 1, 2028), d(12, 31, 2028), lou, inscrit_le=d(1, 6, 2028))
        x.renouveler(d(1, 6, 2028), lou)
        for appel in [a.code for a in x.appels.values() if a.reste()]:
            x.encaisser(d(1, 7, 2028), appel, "512", f"Reçu {appel}", lou)
    s = x.ouvrir_seance(code, lou)
    s.arriver(lou, noa, alix)
    s.voter("c", dict.fromkeys([lou, noa, alix], "pour"))
    x.conclure(d(1, 26, 2028), code, s.lever(), lou)
    if "report" in pieces:
        assert -x.comptes.solde("110") == attendu
    else:
        assert x.a_verser == {alix: 4_000} and x.reserves() == attendu - 4_000
        x.verser(d(2, 1, 2028), alix, "Virement 2", lou)
    x.quitter(d(2, 2, 2028), alix, "Départ", lou)
    if "parts" in pieces:
        with pytest.raises(Irregularite, match="Il reste une somme"):
            x.effacer(d(2, 3, 2028), alix, lou)
        assert x.rembourser(d(2, 3, 2028), alix, "Virement 3", lou) == 4_000

    x.ecrire(tmp_path / "dossier")
    y = relire(tmp_path / "dossier", chemin, "essai")
    assert (y.tete, y.membres(d(3, 1, 2028)), y.a_faire(d(3, 1, 2028))) == (x.tete, [lou, noa], x.a_faire(d(3, 1, 2028)))


@pytest.mark.parametrize(
    "pieces, attendu",
    [
        ([], "needs one of"),
        (["dons"], "needs one of"),
        (["report", "partage", "parts", "ventes"], "needs one of"),
        (["parts", "partage"], "partage needs ventes"),
        (["impots", "report"], "unknown impots"),
        (["dons", "dons", "report"], "each one once"),
        ("report", "list of names"),
    ],
)
def test_pieces_that_do_not_fit_are_refused(pieces, attendu):
    with pytest.raises(ValueError, match=attendu):
        assembler(pieces)


def test_a_setting_without_its_piece_is_refused(tmp_path):
    for avant, apres, attendu in (
        ('"ventes", ', "", "unknown field clients"),
        ('"cotisations", ', "", "unknown field"),
        ('ventes = "70", ', "", "comptes: give"),
        ("pieces =", "morceaux =", "needs one of"),
    ):
        assert avant in CAFE
        (tmp_path / "s.toml").write_text(CAFE.replace(avant, apres, 1), encoding="utf-8")
        with pytest.raises(ValueError, match=attendu):
            lire_statuts(tmp_path / "s.toml")


def test_the_order_of_the_pieces_changes_nothing():
    assert assembler(["report", "dons", "ventes"]) is assembler(["ventes", "report", "dons"])


def test_no_piece_hides_an_action_of_another():
    """A method found in two pieces must be one of those that `Institution` gathers, or a piece would silently lose its own."""
    pour_tous = {n for n in dir(Institution)}
    classes = {c for _, i in PIECES.values() for c in i.__mro__ if issubclass(c, Institution) and c is not Institution}
    for a, b in combinations(classes, 2):
        if not issubclass(a, b) and not issubclass(b, a):
            assert not set(vars(a)) & set(vars(b)) - pour_tous - {"POINTS_EN_PLUS", "ENTREE_EN_PLUS"}
            assert not {n for n in set(vars(a)) & set(vars(b)) if n.startswith("_a_") and n != "_a_regler"}


def test_joining_asks_for_what_each_piece_needs(tmp_path):
    x = creer(ecrire(tmp_path, ["cotisations", "parts", "report"]), "essai")
    tout = {"tarif": "plein", "parts": 1}
    lou = x.fonder(d(1), {"nom": "Essai"}, {"gestion": [(fiche("Lou"), tout)]}, d(1), d(12, 31))["gestion"][0]
    for voulu in ("plein", {"tarif": "plein"}, tout | {"cadeau": 1}, None):
        with pytest.raises(Irregularite, match="indiquer : parts, tarif"):
            x.adherer(d(2), fiche("Noa"), voulu, lou)
    assert x.membres(d(2)) == [lou]
    assert x.empechement(lou, d(2)) == "cotisation à régler"


def test_earlier_surpluses_absorb_a_loss_before_the_shares(tmp_path):
    x = creer(ecrire(tmp_path, ["dons", "parts", "report"]), "essai")
    lou = x.fonder(d(1), {"nom": "Essai"}, {"gestion": [(fiche("Lou"), 10)]}, d(1), d(12, 31))["gestion"][0]
    x.donner(d(2), 30, "512", "Virement", lou)
    for annee, depense in ((2027, 0), (2028, 50)):
        if depense:
            x.comptes.comptant(d(2, 1, annee), "depense", "61", depense, "Loyer", "Facture", "512", lou)
        code = x.convoquer(
            d(1, 5, annee + 1), d(1, 25, annee + 1), [{"code": "c", "genre": "comptes", "objet": "C", "annee": annee}], lou
        )
        s = x.ouvrir_seance(code, lou)
        s.arriver(lou)
        s.voter("c", {lou: "pour"})
        x.conclure(d(1, 26, annee + 1), code, s.lever(), lou)
    assert x.valeur_de_retrait(10) == 18_000  # 50 € lost, 30 € kept from the year before


def test_the_association_is_what_its_pieces_make(monkeypatch, tmp_path):
    """The same year, with the class written by hand and with the one made from the pieces, ends in the same place."""
    texte = (REGLES / "associations" / "exemple-fr-statuts.toml").read_text(encoding="utf-8")
    (tmp_path / "s.toml").write_text('pieces = ["cotisations", "dons", "report"]\n' + texte, encoding="utf-8")
    statuts, faite = lire_statuts(tmp_path / "s.toml")
    ecrite, _, _ = exemple_association.derouler()
    monkeypatch.setattr(exemple_association, "Association", lambda _, code: faite(statuts, code))
    assemblee, _, _ = exemple_association.derouler()
    assert [e["genre"] for e in assemblee.vie] == [e["genre"] for e in ecrite.vie]
    assert all(assemblee.comptes.solde(c) == ecrite.comptes.solde(c) for c in ecrite.comptes.regles.comptes)


def test_the_cooperative_adds_only_its_review_to_the_pieces():
    assert assembler(["parts", "ventes", "partage"])[1].__bases__ == Cooperative.__bases__
    assert {n for n in vars(Cooperative) if not n.startswith("__")} - {"POINTS", "ENTREE"} == {
        "noter_revision",
        "_a_revision",
        "_taches",
    }


def test_the_cafe_needs_no_code():
    c, noms, faits = derouler()
    assert type(c).__module__ == "modules.institution.fabrique" and c.verifier() == []
    assert len(faits) == 1 and "approuvés" in faits[0]
    # 75 € of fees, 200 € given, 3 200 € sold, 3 000 € spent.
    assert c.comptes.resultat(2027) == 47_500 == -c.comptes.solde("110")
    assert c.part_des_clients(2027) * 800 == 375 and c.electeurs(d(3, 10, 2028)) == list(noms.values())


def test_the_example_can_be_read(capsys):
    assert lancer_institution([]) == 0
    sortie = capsys.readouterr().out
    assert "475,00 €" in sortie and "Noa : 225,00 €" in sortie
    assert lancer_institution(["x"]) == 2
