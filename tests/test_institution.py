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
    "formalites": '[formalites]\nactes = "fr-commune"\ntype = "deliberation"\nsignataire = "gestion"',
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
VALIDES += [[*pieces, "formalites"] for pieces in VALIDES]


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
comptes = {{ {", ".join([COMPTES[p] for p in pieces if p in COMPTES] + ['deficit = "119"'])} }}
vote = {{ a_jour = true }}
[fonctions]
gestion = {{ nom = "Gestion", nombre = 2, minimum = 1, gestes = {gestes + ["vendre"] * ("ventes" in pieces) + ["publier"] * ("formalites" in pieces)} }}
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
    if "formalites" in pieces:
        assert x.comptes.exercices[2027].clos is None
        for formalite in ("publication", "transmission"):
            x.accomplir(d(1, 27, 2028), "DEL-2028-001", formalite, lou)
        x.executer(d(1, 28, 2028), "DEL-2028-001", lou)
    assert x.comptes.exercices[2027].clos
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


# --- Votes that wait for their formalities


def voter(x, qui, jour, *points):
    """A meeting where all vote for, and its minutes recorded the day after."""
    code = x.convoquer(date.fromordinal(jour.toordinal() - 20), jour, points, qui[0])
    s = x.ouvrir_seance(code, qui[0])
    s.arriver(*qui)
    for p in points:
        s.voter(p["code"], dict.fromkeys(qui, p["candidats"][0] if p["genre"] == "election" else "pour"))
    return x.conclure(date.fromordinal(jour.toordinal() + 1), code, s.lever(), qui[0])


def caisse(tmp_path, *changements):
    texte = (REGLES / "institutions" / "exemple-caisse-de-quartier.toml").read_text(encoding="utf-8")
    for avant, apres in changements:
        assert avant in texte
        texte = texte.replace(avant, apres, 1)
    (tmp_path / "caisse.toml").write_text(texte, encoding="utf-8")
    x = creer(tmp_path / "caisse.toml", "essai")
    bureau = {"presidence": [(fiche("Lou"), "foyer")], "tresorerie": [(fiche("Noa"), "foyer")]}
    codes = x.fonder(d(1), {"nom": "Essai"}, bureau, d(1), d(12, 31))
    return x, (codes["presidence"][0], codes["tresorerie"][0])


def tarif(montant, depuis, code="t"):
    return {"code": code, "genre": "tarifs", "objet": "Cotisation", "montants": {"foyer": montant}, "depuis": depuis}


def test_a_vote_changes_nothing_until_it_is_published_and_sent(tmp_path):
    x, qui = caisse(tmp_path, ('"exemple-association"  #', '"fr-commune"  #'), ('type = "resolution"', 'type = "deliberation"'))
    faits = voter(x, qui, d(2, 10), tarif(25, d(3)))
    assert faits == ["DEL-2027-001, Cotisation : publication, transmission à faire"] and x.tarif("foyer", d(4)) == 2_000
    assert x.accomplir(d(2, 12), "DEL-2027-001", "publication", qui[0]) is None
    with pytest.raises(Irregularite, match="transmission à faire"):
        x.executer(d(2, 13), "DEL-2027-001", qui[0])
    assert (None, "DEL-2027-001, Cotisation : transmission à faire") in x.a_faire(d(2, 13))
    with pytest.raises(Irregularite, match="ne permet pas de publier"):
        x.accomplir(d(2, 14), "DEL-2027-001", "transmission", qui[1])
    assert x.accomplir(d(2, 14), "DEL-2027-001", "transmission", qui[0]) == d(2, 14)
    assert (None, "Exécuter DEL-2027-001, Cotisation") in x.a_faire(d(2, 14))
    assert x.executer(d(2, 15), "DEL-2027-001", qui[0]) == "Cotisations fixées"
    assert (x.tarif("foyer", d(2, 28)), x.tarif("foyer", d(3))) == (2_000, 2_500)
    with pytest.raises(Irregularite, match="déjà fait"):
        x.executer(d(2, 16), "DEL-2027-001", qui[0])
    assert not any("DEL-" in t for _, t in x.a_faire(d(2, 16)))


def test_a_decision_does_not_reach_back_before_it_was_published(tmp_path):
    x, qui = caisse(tmp_path)
    voter(x, qui, d(2, 10), tarif(25, d(3)))
    x.accomplir(d(3, 15), "RES-2027-001", "publication", qui[0])
    x.executer(d(4, 2), "RES-2027-001", qui[0])
    assert (x.tarif("foyer", d(3, 14)), x.tarif("foyer", d(3, 15))) == (2_000, 2_500)


def test_a_cancelled_act_never_takes_effect(tmp_path):
    x, qui = caisse(tmp_path)
    voter(x, qui, d(2, 10), tarif(25, d(3)))
    with pytest.raises(Irregularite, match="dit pourquoi"):
        x.annuler_acte(d(2, 12), "RES-2027-001", " ", qui[0])
    x.annuler_acte(d(2, 12), "RES-2027-001", "Erreur de montant", qui[0])
    with pytest.raises(Irregularite, match="rien à exécuter"):
        x.executer(d(3), "RES-2027-001", qui[0])
    assert not any("RES-" in t for _, t in x.a_faire(d(3))) and x.tarif("foyer", d(4)) == 2_000


def test_elections_count_at_once_and_words_have_nothing_to_carry_out(tmp_path):
    x, qui = caisse(tmp_path)
    election = {"code": "p", "genre": "election", "objet": "Présidence", "fonction": "presidence", "candidats": [qui[1]]}
    voeu = {"code": "v", "genre": "resolution", "objet": "Un vœu", "texte": "Planter un arbre."}
    faits = voter(x, qui, d(2, 10), election, voeu)
    assert faits == ["RES-2027-001, Un vœu : publication à faire", "Présidence : nouveau mandat"]
    # The act is signed by whoever presided over the institution that day, by a code: the name can still be erased.
    assert x.actes.actes()["RES-2027-001"]["signataire"] == qui[0] and x.effets == {}
    x.accomplir(d(2, 12), "RES-2027-001", "publication", qui[1])
    assert "Planter un arbre." in x.actes.journal(d(2), d(2, 28)) and not any("RES" in t for _, t in x.a_faire(d(2, 12)))
    with pytest.raises(Irregularite, match="écrire ce qui est décidé"):
        x.convoquer(d(3), d(3, 25), [voeu | {"texte": " "}], qui[1])


def test_the_next_meeting_may_build_on_what_still_waits(tmp_path):
    x, qui = caisse(tmp_path)
    voter(x, qui, d(1, 25, 2028), {"code": "c", "genre": "comptes", "objet": "Comptes", "annee": 2027})
    assert not any("Faire approuver les comptes" in t for _, t in x.a_faire(d(1, 27, 2028)))
    # The year 2028 opens with the accounts, and those wait: the budget is still accepted on the agenda.
    lignes = [["recette", "756", 40], ["depense", "61", 40]]
    code = x.convoquer(d(1, 27, 2028), d(2, 20, 2028), [{"code": "b", "genre": "budget", "objet": "Budget", "annee": 2028, "lignes": lignes}], qui[0])  # fmt: skip
    assert x.reunions[code].textes["b"] and 2028 not in x.comptes.exercices


def test_accounts_changed_after_the_vote_go_back_to_the_meeting(tmp_path):
    x, qui = caisse(tmp_path)
    voter(x, qui, d(1, 25, 2028), {"code": "c", "genre": "comptes", "objet": "Comptes", "annee": 2027})
    x.accomplir(d(1, 27, 2028), "RES-2028-001", "publication", qui[0])
    x.encaisser(d(12, 30), next(iter(x.appels)), "512", "Reçu oublié", qui[1], inscrit_le=d(1, 28, 2028))
    with pytest.raises(Irregularite, match="voter de nouveau"):
        x.executer(d(1, 29, 2028), "RES-2028-001", qui[0])


def test_shares_taken_after_the_year_do_not_change_what_was_voted(tmp_path):
    x = creer(ecrire(tmp_path, ["parts", "ventes", "partage", "formalites"]), "essai")
    lou = x.fonder(d(1), {"nom": "Essai"}, {"gestion": [(fiche("Lou"), 1)]}, d(1), d(12, 31))["gestion"][0]
    x.vendre(d(2), 1_000, "512", "Caisse", lou, lou)
    voter(x, [lou], d(1, 25, 2028), {"code": "c", "genre": "comptes", "objet": "Comptes", "annee": 2027, "ristournes": 100})
    x.comptes.ouvrir(d(1, 1, 2028), d(12, 31, 2028), lou, inscrit_le=d(1, 27, 2028))
    x.souscrire(d(1, 27, 2028), lou, 50, lou)
    for formalite in ("publication", "transmission"):
        x.accomplir(d(1, 28, 2028), "DEL-2028-001", formalite, lou)
    x.executer(d(1, 29, 2028), "DEL-2028-001", lou)
    assert x.a_verser == {lou: 10_000} and x.comptes.solde("1061") == -2_000


@pytest.mark.parametrize(
    "avant, apres, attendu",
    [
        ('type = "resolution"', 'type = "loi"', "`type` is one of"),
        ('signataire = "presidence"', 'signataire = "maire"', "`signataire` is one of"),
        ('"publier", ', "", "no office may"),
    ],
)
def test_formalities_that_could_never_be_done_are_refused(tmp_path, avant, apres, attendu):
    with pytest.raises(ValueError, match=attendu):
        caisse(tmp_path, (avant, apres))


def test_an_altered_register_of_acts_is_refused(tmp_path):
    x, qui = caisse(tmp_path)
    voter(x, qui, d(2, 10), tarif(25, d(3)))
    x.ecrire(tmp_path / "dossier")
    y = relire(tmp_path / "dossier", tmp_path / "caisse.toml", "essai")
    assert list(y.effets) == ["RES-2027-001"] and y.a_faire(d(2, 12)) == x.a_faire(d(2, 12))
    (tmp_path / "dossier" / "actes.jsonl").write_text("", encoding="utf-8")
    with pytest.raises(Irregularite, match="altérés"):
        relire(tmp_path / "dossier", tmp_path / "caisse.toml", "essai")


def test_the_fund_can_be_read(capsys):
    assert lancer_institution(["caisse"]) == 0
    sortie = capsys.readouterr().out
    assert "Le 14/03/2027 : 20,00 €" in sortie and "Le 15/03/2027 : 25,00 €" in sortie
