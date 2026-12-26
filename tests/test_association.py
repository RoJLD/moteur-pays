"""An association from day to day: who is a member, who votes, what a meeting decides, and what is left when something fails."""

from datetime import date

import pytest

from modules.association.association import Association, lire_association
from modules.association.exemple import derouler, lancer_association
from modules.association.statuts import REGLES, Periode, lire_statuts
from modules.reglement import Irregularite

TEXTE = (REGLES / "associations" / "exemple-fr-statuts.toml").read_text(encoding="utf-8")
STATUTS = lire_statuts("exemple-fr-statuts")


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


def fonder(statuts=STATUTS):
    a = Association(statuts, "fr/essai")
    bureau = {f: [(fiche(p), "plein")] for f, p in (("presidence", "Lou"), ("tresorerie", "Sacha"), ("secretariat", "Noa"))}
    codes = a.fonder(d(1, 11), {"nom": "Essai"}, bureau, d(1), d(12, 31))
    return a, *(codes[f][0] for f in ("presidence", "tresorerie", "secretariat"))


def appel(a, membre):
    return max((x for x in a.appels.values() if x.membre == membre and not x.annule), key=lambda x: x.debut)


def payer(a, jour, tresorerie, *membres):
    for m in membres:
        a.encaisser(jour, appel(a, m).code, "512", "Remise", tresorerie)


def etat(a):
    return a.vie, a.appels, a.dons, a.recus, a.mandats, a.termes, a.reunions, a.montants, a.a_declarer, a.organisation


# --- Statutes


@pytest.mark.parametrize(
    "avant, apres, attendu",
    [
        ("cumul = false", "cumule = false", "unknown field"),
        ('"cloturer"] }\nsecr', '"clore"] }\nsecr', "unknown acts"),
        ('election = "exemple-election-bureau"', 'election = "exemple-majorite-simple"', "does not fit"),
        ("montant = 40", "montant = -1", "not negative"),
        ('dons = "7541"', 'dons = "999"', "not in the chart"),
        ("debut = [9, 1]", "debut = [13, 1]", "month"),
        ("mois = 12, debut", "mois = 5, debut", "fit in a year"),
    ],
)
def test_broken_statutes_are_refused(tmp_path, avant, apres, attendu):
    with pytest.raises(ValueError, match=attendu):
        variante(tmp_path, (avant, apres))


def test_periods():
    saison = Periode(12, (9, 1))
    assert saison.contenant(d(8, 31)) == d(9, 1, 2026) and saison.contenant(d(9)) == d(9)
    assert saison.fin(d(9)) == d(9, 1, 2028)
    trimestre = Periode(3, (1, 1))
    assert trimestre.contenant(d(5, 20)) == d(4) and trimestre.contenant(d(12, 31)) == d(10)
    assert Periode(12).contenant(d(5, 20)) == d(5, 20)


# --- Members and fees


def test_who_votes_and_why_not():
    a, lou, sacha, noa = fonder()
    nouveau = a.adherer(d(2), fiche("Camille"), "plein", noa)
    jeune = a.adherer(d(2), fiche("Alix", 2012), "jeune", noa)
    ami = a.adherer(d(2), {"prenom": "Dominique", "nom": "Exemple"}, "honneur", noa)
    assert a.empechement(lou, d(2)) == "cotisation à régler"
    payer(a, d(2), sacha, lou, nouveau, jeune)
    assert a.empechement(lou, d(2)) is None and a.empechement(nouveau, d(2)) == "vote à partir du 01/05/2027"
    assert a.empechement(nouveau, d(5)) is None and a.empechement(jeune, d(5)) == "a moins de 16 ans"
    assert a.empechement(ami, d(5)) == "date de naissance à demander"
    # The season ends on 31 August; two more months are tolerated.
    assert a.electeurs(d(10, 31)) == [lou, nouveau] and a.electeurs(d(11)) == []


def test_a_fee_in_parts_and_a_gift_for_the_rest():
    a, lou, sacha, _ = fonder()
    code = appel(a, lou).code
    a.encaisser(d(2), code, "512", "Chèque", sacha, montant=15)
    assert not a.a_jour(lou, d(2)) and appel(a, lou).reste() == 2_500
    with pytest.raises(Irregularite, match="25,00 € à régler"):
        a.encaisser(d(2), code, "512", "Chèque", sacha, montant=30)
    a.encaisser(d(3), code, "512", "Chèque", sacha)
    assert a.a_jour(lou, d(3)) and not a.a_jour(lou, d(2))  # the past does not change
    assert a.comptes.solde("756") == -4_000 and a.comptes.solde("512") == 4_000


def test_the_fee_must_fit_the_member():
    a, _, _, noa = fonder()
    for valeurs, tarif, motif in (
        (fiche("Alix", 2000), "jeune", "26 ans"),
        ({"prenom": "Alix", "nom": "X"}, "jeune", "date de naissance"),
        (fiche("Alix"), "gratuit", "Tarif inconnu"),
    ):
        with pytest.raises(Irregularite, match=motif):
            a.adherer(d(2), valeurs, tarif, noa)
    with pytest.raises(Irregularite, match="5,00 € au moins"):
        a.adherer(d(2), fiche("Alix"), "solidaire", noa, montant=4)
    membre = a.adherer(d(2), fiche("Alix"), "solidaire", noa, montant=12)
    assert appel(a, membre).montant == 1_200
    club = a.adherer(d(2), {"nom": "Club"}, "structure", noa)
    assert appel(a, club).montant == 10_000


def test_a_failed_action_leaves_nothing_behind():
    a, lou, sacha, noa = fonder()
    avant, registre, livre = list(a.vie), a.registres.tete, a.comptes.tete
    with pytest.raises(Irregularite):  # the record is written, then the fee refused
        a.adherer(d(2), fiche("Alix", 2000), "jeune", noa)
    with pytest.raises(Irregularite, match="trésorerie"):
        a.encaisser(d(2), appel(a, lou).code, "606", "x", sacha)
    assert (a.vie, a.registres.tete, a.comptes.tete) == (avant, registre, livre) and len(a.membres(d(2))) == 3


def test_offices_give_rights():
    a, lou, sacha, noa = fonder()
    with pytest.raises(Irregularite, match="ne permet pas d'appeler et encaisser"):
        a.encaisser(d(2), appel(a, lou).code, "512", "x", noa)
    with pytest.raises(Irregularite, match="tenir la liste"):
        a.adherer(d(2), fiche("Alix"), "plein", sacha)
    with pytest.raises(Irregularite, match="payer ou encaisser"):  # the books ask the same question
        a.comptes.comptant(d(2), "depense", "606", 1, "x", "y", "512", noa)


def test_the_right_to_an_act_covers_its_entries_and_no_more(tmp_path):
    statuts = variante(
        tmp_path,
        ("appel_comptabilise = false", "appel_comptabilise = true"),
        ('"encaisser", "budgeter", "engager", "ordonner", "payer", "ecrire", "cloturer"', '"encaisser"'),
    )
    a, _, sacha, noa = fonder(statuts)
    alix = a.adherer(d(2), fiche("Alix"), "plein", noa)  # calls a fee, though Noa cannot bill anyone
    payer(a, d(2), sacha, alix)
    a.rejeter(d(2, 3), a.dons[0].piece, "Rejeté", sacha)
    a.dispenser(d(2, 4), appel(a, alix).code, "Décision du bureau", sacha)
    for qui in (noa, sacha):
        with pytest.raises(Irregularite, match="payer ou encaisser"):
            a.comptes.comptant(d(2, 5), "depense", "606", 1, "x", "y", "512", qui)


def test_a_new_season():
    a, lou, sacha, noa = fonder()
    alix = a.adherer(d(2), fiche("Alix", 2009), "jeune", noa)  # 18 on 2 May 2027
    assert a.renouveler(d(3), sacha) == {} and len(a.appels) == 4  # too early
    ecartes = a.renouveler(d(8), sacha)
    assert list(ecartes) == [alix] and "18 ans" in ecartes[alix]
    assert appel(a, lou).debut == d(9) and appel(a, lou).echeance == d(10)
    assert a.renouveler(d(8), sacha, tarifs={alix: "plein"}) == {} and len(a.appels) == 8
    assert a.renouveler(d(8, 2), sacha) == {} and len(a.appels) == 8  # never twice
    # After a long gap, one starts again without paying for it.
    a.renouveler(d(12, 1, 2029), sacha)
    assert appel(a, lou).debut == d(9, 1, 2029)


def test_reminders():
    a, lou, sacha, _ = fonder()
    payer(a, d(2), sacha, sacha)
    assert a.relances(d(2, 10)) == []
    assert [(x.membre == lou, n) for x, n in a.relances(d(2, 11))] == [(True, 1), (False, 1)]
    assert [n for _, n in a.relances(d(4))] == [2, 2]


def test_a_fee_excused_or_called_by_mistake():
    a, lou, sacha, noa = fonder()
    a.dispenser(d(2), appel(a, lou).code, "Décision du bureau", sacha)
    assert a.a_jour(lou, d(2)) and not a.a_jour(lou, d(1, 31))
    a.renouveler(d(8, 15), sacha)
    assert len([x for x in a.appels.values() if x.membre == lou]) == 2
    nouveau = a.annuler_appel(d(8, 15), appel(a, noa).code, "Erreur de tarif", sacha, tarif="honneur")
    assert a.appels[nouveau].debut == d(9) and a.a_jour(noa, d(9))
    with pytest.raises(Irregularite, match="déjà réglée"):
        a.dispenser(d(8, 15), nouveau, "x", sacha)


def test_a_returned_cheque():
    a, lou, sacha, _ = fonder()
    payer(a, d(2), sacha, lou)
    a.rejeter(d(2, 20), a.dons[0].piece, "Chèque sans provision", sacha)
    assert a.a_jour(lou, d(2, 10)) and not a.a_jour(lou, d(2, 20)) and a.comptes.solde("512") == 0
    payer(a, d(3), sacha, lou)
    assert a.a_jour(lou, d(3)) and len(a.dons) == 1


def test_fees_owed_in_the_books(tmp_path):
    a, lou, sacha, noa = fonder(variante(tmp_path, ("appel_comptabilise = false", "appel_comptabilise = true")))
    assert a.comptes.solde("41") == 12_000 and a.comptes.solde("756") == -12_000
    payer(a, d(2), sacha, lou)
    a.dispenser(d(2), appel(a, noa).code, "Décision du bureau", sacha)
    assert a.comptes.solde("41") == 4_000 and a.comptes.solde("756") == -8_000


def test_leaving_then_being_forgotten():
    a, lou, sacha, noa = fonder()
    payer(a, d(2), sacha, lou)
    a.quitter(d(3), lou, "Démission", noa)
    assert lou not in a.membres(d(3)) and [m.personne for m in a.bureau(d(3))] == [sacha, noa]
    a_faire = [x for _, x in a.a_faire(d(3))]
    assert "Pourvoir une fonction vacante : Présidence" in a_faire and "Déclarer le changement de dirigeants" in a_faire
    a.declarer(d(3), "Récépissé 1", noa)
    assert "Déclarer le changement de dirigeants" not in [x for _, x in a.a_faire(d(3))]
    fin = d(3, 1, 2030)
    assert ("Effacer 1 fiche(s) dont le délai de conservation est passé") in [x for _, x in a.a_faire(fin)]
    a.effacer(fin, lou, noa)
    assert a.verifier() == [] and a.comptes.solde("756") == -4_000  # the payment stays, not the name
    assert "Lou" not in str(a.registres.contenus) and "Lou" not in str(a.vie) + str(a.comptes.entrees)


def test_entered_later_than_it_happened(tmp_path):
    a, lou, sacha, noa = fonder()
    a.encaisser(d(12, 31), appel(a, lou).code, "512", "Virement", sacha, inscrit_le=d(1, 4, 2028))
    a.donner(d(12, 31), 20, "512", "Virement", sacha, donateur=noa, inscrit_le=d(1, 5, 2028))
    a.rejeter(d(12, 31), a.dons[-1].piece, "Double", sacha, inscrit_le=d(1, 6, 2028))
    assert a.comptes.solde("756", 2027) == -4_000 and a.vie[-1]["jour"] == "2028-01-06"
    assert a.dons[0].jour == d(12, 31) and appel(a, lou).reste(d(12, 31)) == 0 < appel(a, lou).reste(d(12, 30))
    with pytest.raises(Irregularite, match="avant d'avoir eu lieu"):
        a.donner(d(1, 9, 2028), 20, "512", "x", sacha, inscrit_le=d(1, 8, 2028))
    a.ecrire(tmp_path)
    assert etat(lire_association(tmp_path, a.statuts, a.institution)) == etat(a)


def test_an_association_that_joins_existing_books_and_registers():
    a = Association(STATUTS, "fr/essai")
    bureau = {f: [(fiche(p), "plein")] for f, p in (("presidence", "Lou"), ("tresorerie", "Sacha"), ("secretariat", "Noa"))}
    with pytest.raises(Irregularite, match="Aucun exercice ouvert"):
        a.fonder(d(3), {"nom": "Essai"}, bureau)
    a.comptes.autorise = None
    a.comptes.ouvrir(d(1), d(12, 31), "groupe")
    organisation = a.registres.inscrire(d(1), "organisations", {"nom": "Essai"}, "groupe")
    lou = a.registres.inscrire(d(1), "personnes", fiche("Lou"), "groupe")
    with pytest.raises(Irregularite, match="organisation active"):
        a.fonder(d(3), lou, bureau)
    codes = a.fonder(d(3), organisation, bureau | {"presidence": [(lou, "plein")]})
    assert a.organisation == organisation and codes["presidence"] == [lou] and list(a.comptes.exercices) == [2027]


# --- Gifts


def test_receipts_only_when_the_association_may(tmp_path):
    a, lou, sacha, _ = fonder()
    a.donner(d(3), 50, "512", "x", sacha, donateur=lou)
    with pytest.raises(Irregularite, match="ne disent pas"):
        a.etablir_recu(d(1, 5, 2028), lou, 2027, sacha)

    a, lou, sacha, noa = fonder(variante(tmp_path, ("habilitee = false", "habilitee = true")))
    payer(a, d(2), sacha, lou)
    a.donner(d(3), 50, "512", "x", sacha, donateur=lou)
    a.donner(d(4), "20.50", "512", "x", sacha, donateur=lou)
    a.donner(d(4), 1000, "512", "x", sacha)  # anonymous
    a.donner(d(5), 7, "512", "x", sacha, donateur=noa)
    a.rejeter(d(5), a.dons[-1].piece, "Rejeté", sacha)
    with pytest.raises(Irregularite, match="une fois l'année finie"):
        a.etablir_recu(d(12, 31), lou, 2027, sacha)
    recu = a.etablir_recu(d(1, 5, 2028), lou, 2027, sacha)
    assert (recu["numero"], recu["montant"]) == ("2027-0001", 7_050)  # fees do not count here
    assert a.dons_a_declarer(2027) == (1, 7_050)
    for qui, motif in ((lou, "déjà établi"), (noa, "Aucun don")):
        with pytest.raises(Irregularite, match=motif):
            a.etablir_recu(d(1, 5, 2028), qui, 2027, sacha)


# --- General meetings


COMPTES = {"code": "comptes", "genre": "comptes", "objet": "Comptes 2027", "annee": 2027}


def prete():
    """A year is over, everyone paid."""
    a, lou, sacha, noa = fonder()
    payer(a, d(2), sacha, lou, sacha, noa)
    a.renouveler(d(9), sacha)
    payer(a, d(9), sacha, lou, sacha, noa)
    return a, lou, sacha, noa


def tenir(a, code, qui, *votes, conclu=None, auteur=None):
    s = a.ouvrir_seance(code, qui[0])
    s.arriver(*qui)
    for point, bulletins in votes:
        s.voter(point, bulletins if isinstance(bulletins, dict) else dict.fromkeys(qui, bulletins))
    pv = s.lever()
    return a.conclure(conclu or a.reunions[code].seance, code, pv, auteur or qui[0])


def election(fonction, *candidats):
    return {"code": fonction, "genre": "election", "objet": f"Élection, {fonction}", "fonction": fonction, "candidats": candidats}


def test_accounts_close_only_when_the_meeting_says_so():
    a, *qui = prete()
    code = a.convoquer(d(1, 10, 2028), d(2, 1, 2028), [COMPTES], qui[0])
    assert tenir(a, code, qui, ("comptes", "contre")) == [] and not a.comptes.exercice(2027).clos
    code = a.convoquer(d(2, 2, 2028), d(3, 1, 2028), [COMPTES], qui[0])
    # The secretary writes it down: the authority comes from the vote.
    assert tenir(a, code, qui, ("comptes", "pour"), auteur=qui[2]) == ["Comptes 2027 approuvés"]
    assert a.comptes.exercice(2027).clos and a.comptes.solde("110") == -24_000
    with pytest.raises(Irregularite, match="ne permet pas d'ouvrir"):  # and goes no further
        a.comptes.ouvrir(d(1, 1, 2029), d(12, 31, 2029), qui[2], inscrit_le=d(3, 1, 2028))


def test_accounts_cannot_change_between_the_notice_and_the_vote():
    a, *qui = prete()
    code = a.convoquer(d(1, 10, 2028), d(2, 1, 2028), [COMPTES], qui[0])
    a.comptes.comptant(d(12, 30), "depense", "606", 5, "Oubli", "F", "512", qui[1], inscrit_le=d(1, 20, 2028))
    with pytest.raises(Irregularite, match="a changé depuis la convocation"):
        a.ouvrir_seance(code, qui[0])


def test_a_notice_is_refused_when_its_decisions_could_not_stand():
    a, lou, _, noa = prete()
    club = a.adherer(d(10), {"nom": "Club"}, "structure", noa)
    budget = {"code": "b", "genre": "budget", "objet": "B", "annee": 2028, "lignes": [("depense", "999", 1)]}
    for points, motif in (
        ([COMPTES | {"parts": {"110": 1}}], "Le résultat à affecter"),
        ([budget], "Aucun chapitre"),
        ([election("presidence", club)], "une organisation"),
        ([election("presidence", "personnes-inconnu")], "n'est pas membre"),
        ([election("tambour", lou)], "Fonction"),
        ([{"code": "x", "genre": "resolution", "objet": "X"}], "il manque texte"),
        ([COMPTES | {"annees": 1}], "champs inconnus"),
        ([], "ordre du jour est vide"),
    ):
        with pytest.raises(Irregularite, match=motif):
            a.convoquer(d(1, 10, 2028), d(2, 1, 2028), points, lou)
    with pytest.raises(Irregularite, match="trop tard"):
        a.convoquer(d(1, 20, 2028), d(2, 1, 2028), [COMPTES], lou)
    assert not a.reunions and 2028 not in a.comptes.exercices


def test_an_election_changes_who_can_act():
    a, lou, sacha, noa = prete()
    camille = a.adherer(d(9), fiche("Camille"), "plein", noa)
    payer(a, d(9), sacha, camille)
    points = [election("presidence", noa), election("tresorerie", camille, sacha), COMPTES]
    code = a.convoquer(d(1, 10, 2028), d(2, 1, 2028), points, lou)
    qui = [lou, sacha, noa, camille]
    faits = tenir(a, code, qui, ("presidence", noa), ("tresorerie", camille), ("comptes", "pour"), conclu=d(2, 9, 2028))
    assert faits[0] == "Comptes 2027 approuvés" and len(faits) == 3
    jour = d(2, 9, 2028)
    assert {m.role: m.personne for m in a.bureau(jour)} == {"presidence": noa, "tresorerie": camille}  # one office each
    assert {m.debut for m in a.bureau(jour)} == {d(2, 1, 2028)}
    assert a.peut(camille, "payer", jour) and not a.peut(sacha, "payer", jour) and a.peut(sacha, "payer", d(1, 31, 2028))
    assert (d(5, 1, 2028), "Déclarer le changement de dirigeants") in a.a_faire(jour)
    assert (d(2, 1, 2030), "Élire de nouveau : Présidence") in a.a_faire(d(12, 1, 2029))


def test_elected_then_gone():
    a, lou, sacha, noa = prete()
    code = a.convoquer(d(1, 10, 2028), d(2, 1, 2028), [election("presidence", noa)], lou)
    s = a.ouvrir_seance(code, lou)
    s.arriver(lou, sacha, noa)
    s.voter("presidence", dict.fromkeys([lou, sacha, noa], noa))
    a.quitter(d(2, 2, 2028), noa, "Déménagement", lou)
    assert "sans effet" in a.conclure(d(2, 3, 2028), code, s.lever(), lou)[0]
    assert a.bureau(d(2, 3, 2028))[0].personne == lou


def test_new_fees_start_on_their_day():
    a, *qui = prete()
    point = {"code": "t", "genre": "tarifs", "objet": "Tarifs", "montants": {"plein": "45.50"}, "depuis": d(9, 1, 2028)}
    code = a.convoquer(d(1, 10, 2028), d(2, 1, 2028), [point], qui[0])
    tenir(a, code, qui, ("t", "pour"))
    assert (a.tarif("plein", d(8, 31, 2028)), a.tarif("plein", d(9, 1, 2028)), a.tarif("jeune", d(9, 1, 2028))) == (
        4000,
        4550,
        1500,
    )
    a.renouveler(d(8, 1, 2028), qui[1])
    assert appel(a, qui[0]).montant == 4_550


def test_two_thirds_to_change_the_statutes():
    a, *qui = prete()
    point = {"code": "s", "genre": "resolution", "objet": "Statuts", "texte": "Article 1. Nouveau nom.", "vote": "statuts"}
    code = a.convoquer(d(1, 10, 2028), d(2, 1, 2028), [point], qui[0])
    assert tenir(a, code, qui, ("s", {qui[0]: "pour", qui[1]: "contre", qui[2]: "contre"})) == []
    code = a.convoquer(d(2, 2, 2028), d(3, 1, 2028), [point], qui[0])
    assert tenir(a, code, qui, ("s", {qui[0]: "pour", qui[1]: "pour", qui[2]: "contre"})) == ["Résolution adoptée"]


def test_a_meeting_without_quorum_is_called_again(tmp_path):
    a, lou, sacha, noa = prete()
    for i in range(8):
        a.adherer(d(9), fiche(f"Membre {i}"), "honneur", noa)
    code = a.convoquer(d(1, 10, 2028), d(2, 1, 2028), [COMPTES], lou)
    s = a.ouvrir_seance(code, lou)
    s.arriver(lou, sacha)
    with pytest.raises(Irregularite, match="Quorum non atteint : 2 membres comptés, 3 requis"):
        s.voter("comptes", {lou: "pour", sacha: "pour"})
    assert a.conclure(d(2, 1, 2028), code, s.lever(), lou) == []
    with pytest.raises(Irregularite, match="15 jours après"):
        a.convoquer(d(1, 31, 2028), d(2, 15, 2028), [COMPTES], lou, apres_defaut_de_quorum=d(2, 1, 2028))
    code = a.convoquer(d(2, 1, 2028), d(2, 20, 2028), [COMPTES], lou, apres_defaut_de_quorum=d(2, 1, 2028))
    assert tenir(a, code, [lou, sacha], ("comptes", "pour")) == ["Comptes 2027 approuvés"]


def test_false_minutes_are_refused():
    a, *qui = prete()
    code = a.convoquer(d(1, 10, 2028), d(2, 1, 2028), [COMPTES], qui[0])
    s = a.ouvrir_seance(code, qui[0])
    s.arriver(*qui)
    s.voter("comptes", dict.fromkeys(qui, "contre"))
    pv = s.lever()
    pv["points"][0]["issue"] = "adopté"
    with pytest.raises(Irregularite, match="modifié"):
        a.conclure(d(2, 1, 2028), code, pv, qui[0])


# --- Another body, without any law, whose registers have their own words

VOISINAGE = """
nom = "Registres des voisins"
source = "Exemple"
[registres.habitants]
nom = "Habitants"
personnel = true
conservation = { mois = 1 }
champs = [{ code = "surnom", nom = "Surnom", raison = "Se reconnaître" }, { code = "ne", nom = "Né le", type = "date", obligatoire = false, raison = "Âge" }]
[registres.groupes]
nom = "Groupes"
champs = [{ code = "nom", nom = "Nom" }]
[liens.participe]
nom = "participe à"
de = ["habitants", "groupes"]
vers = ["groupes"]
"""
VOISINS = """
nom = "Caisse des voisins"
source = "Exemple"
registres = "REGISTRES"
fiches = { personnes = "habitants", organisations = "groupes", lien = "participe", naissance = "ne" }
comptabilite = "exemple-caisse-commune"
assemblee = "exemple-groupe"
votes = { ordinaire = "exemple-majorite-simple", election = "exemple-election-bureau" }
comptes = { cotisations = "R1", dons = "R2", excedent = "F", deficit = "F" }
periode = { mois = 1 }
[tarifs]
foyer = { nom = "Foyer", montant = 500 }
[fonctions]
garde = { nom = "Garde de la caisse", minimum = 1, gestes = ["convoquer", "inscrire", "encaisser", "ecrire", "cloturer"] }
"""


def test_a_body_without_law_nor_cents(tmp_path):
    (tmp_path / "registres.toml").write_text(VOISINAGE, encoding="utf-8")
    voisins = VOISINS.replace("REGISTRES", (tmp_path / "registres").as_posix())
    (tmp_path / "voisins.toml").write_text(voisins, encoding="utf-8")
    a = Association(lire_statuts(tmp_path / "voisins.toml"), "xx/voisins")
    garde = a.fonder(d(1, 11), {"nom": "Voisins"}, {"garde": [({"surnom": "Mina"}, "foyer")]}, d(1), d(12, 31))["garde"][0]
    a.encaisser(d(1, 12), appel(a, garde).code, "B2", "Espèces", garde)
    assert a.comptes.solde("B2") == 500 and a.a_jour(garde, d(2, 10)) and not a.a_jour(garde, d(2, 11))
    autre = a.adherer(d(2, 15), {"surnom": "Ravi"}, "foyer", garde)
    assert a.empechement(autre, d(2, 15)) is None  # paying is not a condition here
    with pytest.raises(Irregularite, match="à régler"):
        a.encaisser(d(2, 15), appel(a, autre).code, "B2", "x", garde, montant=600)
    assert not [x for _, x in a.a_faire(d(12)) if "Déclarer" in x]


# --- Files


def test_it_reads_back_the_same(tmp_path):
    a, _, _ = derouler()
    a.ecrire(tmp_path)
    relue = lire_association(tmp_path, a.statuts, a.institution)
    assert etat(relue) == etat(a) and relue.comptes.mouvements == a.comptes.mouvements
    assert relue.a_faire(d(4, 1, 2028)) == a.a_faire(d(4, 1, 2028))
    # An older copy of the books beside a newer journal.
    lignes = (tmp_path / "comptes.jsonl").read_text(encoding="utf-8").splitlines()
    (tmp_path / "comptes.jsonl").write_text("\n".join(lignes[:-1]) + "\n", encoding="utf-8")
    with pytest.raises(Irregularite, match="altérés"):
        lire_association(tmp_path, a.statuts, a.institution)


def test_the_example_reads_well(capsys):
    assert lancer_association([]) == 0
    page = capsys.readouterr().out
    assert "Présidence : Noa" in page and "Camille : cotisation à régler" in page and "personnes-" not in page
