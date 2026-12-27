import hashlib
import json
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from app.chiffrage import chiffrer
from app.groupe import ADOPTEE, DEBAT, FACULTATIFS, INSCRITE, PUBLIEE, REJETEE, Etat, Groupe, choix_de_regles
from app.magasin import Magasin
from app.pages import Pages
from modules.dette_publique.scenarios import RACINE
from modules.participation.consultations import Question
from modules.reglement import Irregularite
from modules.regles.cas_types import loi_du_pays

REGLES = {
    "droits": "exemple-groupe",
    "assemblee": "exemple-groupe",
    "vote": "exemple-majorite-simple",
    "actes": "exemple-association",
    "participation": "exemple-groupe",
    "conservation": "exemple-groupe",
    "vie_privee": "exemple-groupe",
    "registres": "exemple-petite-institution",
    "comptabilite": "fr-association",
}
CORPS = "## Article 1\n\nLe repas coûte 4 euros.\n\nLe tarif est revu chaque année.\n\n## Article 2\n\nCe texte vaut dès demain."
REGLE = (RACINE / "reformes" / "regles" / "prime-doublee.toml").read_text(encoding="utf-8")
SECOND = "\n\n# reformes/regles/ma-reforme.toml, dans un second fichier\n"
PRIME = (RACINE / "reformes" / "prime-doublee.toml").read_text(encoding="utf-8") + SECOND + REGLE
REFORME = (RACINE / "reformes" / "tva-contre-prime.toml").read_text(encoding="utf-8")


class Horloge:
    def __init__(self):
        self.instant = datetime(2027, 1, 11, 12, tzinfo=UTC)

    def __call__(self):
        return self.instant


@pytest.fixture
def monde(tmp_path):
    """A group of four: Ada founded it, and the others only have the role of a member."""
    h = Horloge()
    m = Magasin(tmp_path / "groupe.db", h)
    g = Groupe(m)
    ada = m.creer_compte("Ada")
    g.fonder("Les voisins", REGLES, ada)
    autres = [g.accueillir(g.inviter(ada, ["membre"]), nom) for nom in ("Bob", "Chloé", "Dan")]
    return g, h, [ada, *autres]


def seance(g, gens, code, secret=False, presents=3):
    s = g.convoquer(gens[0], g.m.aujourdhui(), [code], secret)
    g.ouvrir(gens[0], s)
    for x in gens[1:presents]:
        g.arriver(x, s)
    return s


def scrutin(g, gens, s, voix):
    v = g.etat.seances[s]
    g.ouvrir_scrutin(gens[0], s, v.suivant())
    for x, choix in zip(gens, voix, strict=False):
        g.voter(x, s, g.etat.seances[s].scrutin["code"], choix)
    g.clore_scrutin(gens[0], s)


def relire(g):
    """The same group, read again from the file by a new process."""
    return Groupe(Magasin(g.m.base.execute("PRAGMA database_list").fetchone()["file"], g.m.maintenant))


def test_a_costed_proposal_is_amended_voted_signed_and_published(monde):
    g, _, gens = monde
    ada, bob, chloe, _ = gens
    p = g.proposer(bob, "Cantine", CORPS, "Trop cher aujourd'hui", REFORME)
    g.argumenter(chloe, p, "1", 1, "contre", "Qui paie ?")
    g.amender(chloe, p, CORPS.replace("4 euros", "3 euros"))
    g.amender(ada, p, CORPS.replace("Le repas coûte 4 euros.", "Le repas est gratuit pour tous."))
    g.amender(bob, p, CORPS + "\n\nIl est affiché à l'entrée.")
    s = seance(g, gens, p)
    assert g.etat.propositions[p].statut == INSCRITE
    with pytest.raises(Irregularite, match="n'est plus ouverte"):
        g.amender(bob, p, CORPS + "\n\nEncore.")
    assert list(g.etat.seances[s].points) == ["P1-2", "P1-1", "P1-3", "P1"]  # the furthest from the text first
    scrutin(g, gens, s, ["pour", "contre", "contre"])
    scrutin(g, gens, s, ["pour", "pour", "contre"])
    scrutin(g, gens, s, ["pour", "pour", "abstention"])
    scrutin(g, gens, s, ["pour", "pour", "contre"])
    g.lever(ada, s)
    prop = g.etat.propositions[p]
    assert prop.statut == ADOPTEE and prop.adoptes == ("1", "3")
    assert prop.final.articles["1"][0] == "Le repas coûte 3 euros." and len(prop.final.articles["2"]) == 2
    assert prop.chiffrage_final["annee"] == 2035
    g.signer(ada, p, "resolution", "présidente")
    g.accomplir(ada, prop.numero, "publication")
    assert g.etat.propositions[p].statut == PUBLIEE
    assert g.etat.registre.en_vigueur(date(2027, 1, 11)) == ["RES-2027-001"]
    assert g.m.verifier() == [] and g.etat.registre.verifier() == []
    autre = relire(g)
    assert autre.etat.registre.tete == g.etat.registre.tete and autre.etat.propositions == g.etat.propositions


def test_an_amendment_falls_when_another_took_its_place(monde):
    g, _, gens = monde
    p = g.proposer(gens[1], "Cantine", CORPS)
    g.amender(gens[1], p, CORPS.replace("4 euros", "3 euros"))
    g.amender(gens[2], p, CORPS.replace("Le repas coûte 4 euros.", "Gratuit pour tous."))
    s = seance(g, gens, p)
    scrutin(g, gens, s, ["pour"] * 3)
    v = g.etat.seances[s]
    assert "déjà été modifié" in v.tombes["P1-1"] and v.suivant() == "P1"


def test_everyone_does_only_what_their_role_allows(monde):
    g, _, (ada, bob, chloe, _) = monde
    p = g.proposer(bob, "Cantine", CORPS)
    s = g.convoquer(ada, g.m.aujourdhui(), [p])
    interdits = [
        lambda: g.convoquer(bob, g.m.aujourdhui(), [p]),
        lambda: g.ouvrir(bob, s),
        lambda: g.inviter(bob, ["organisateur"]),
        lambda: g.donner_role(bob, bob, "organisateur"),
        lambda: g.retirer_role(bob, "m1"),
        lambda: g.rouvrir(bob, ada),
        lambda: g.signer(bob, p, "resolution", "x"),
        lambda: g.accomplir(bob, "RES-2027-001", "publication"),
        lambda: g.proposer("p_inconnu", "x", "y"),
    ]
    rang = g.etat.rang
    for essai in interdits:
        with pytest.raises(Irregularite, match="Votre rôle"):
            essai()
    with pytest.raises(Irregularite, match="Seul son auteur"):
        g.annuler_seance(ada, s) or g.retirer(chloe, p)
    assert g.etat.rang == rang + 1  # only the cancelled sitting


def test_nobody_votes_for_someone_else_without_a_proxy(monde):
    g, _, gens = monde
    ada, bob, chloe, dan = gens
    p = g.proposer(bob, "Cantine", CORPS)
    s = g.convoquer(ada, g.m.aujourdhui(), [p])
    g.donner_pouvoir(dan, s, bob)
    with pytest.raises(Irregularite, match="au plus 1"):
        g.donner_pouvoir(chloe, s, bob)
    g.ouvrir(ada, s)
    assert g.etat.seances[s].s.pouvoirs == {}
    g.arriver(bob, s)
    g.ouvrir_scrutin(ada, s, p)
    v = g.etat.seances[s].scrutin["code"]
    for qui, pour in ((ada, bob), (chloe, None), (ada, dan)):
        with pytest.raises(Irregularite, match="Vous ne pouvez voter"):
            g.voter(qui, s, v, "pour", pour)
    g.voter(bob, s, v, "contre")
    g.voter(bob, s, v, "pour")  # changed their mind before the end
    g.voter(bob, s, v, "pour", dan)
    with pytest.raises(Irregularite, match="Un vote est en cours"):
        g.arriver(chloe, s)
    with pytest.raises(Irregularite, match="qui préside"):
        g.clore_scrutin(bob, s)
    g.clore_scrutin(ada, s)
    assert g.etat.seances[s].resultats[p].decompte["pour"] == 2


def test_a_secret_ballot_ties_nobody_to_a_vote(monde):
    g, _, gens = monde
    p = g.proposer(gens[1], "Cantine", CORPS)
    s = seance(g, gens, p, secret=True)
    g.ouvrir_scrutin(gens[0], s, p)
    v = g.etat.seances[s].scrutin["code"]
    for x, choix in zip(gens, ["contre", "pour", "pour"], strict=False):
        g.voter(x, s, v, choix)
    with pytest.raises(Irregularite, match="déjà dans l'urne"):
        g.voter(gens[0], s, v, "pour")
    assert g.ont_vote(g.etat.seances[s]) == sorted(gens[:3])
    avant = [e for e in g.m.evenements() if e["genre"] == "bulletin.depose"]
    g.clore_scrutin(gens[0], s)
    g.lever(gens[0], s)
    clos = next(e for e in g.m.evenements() if e["genre"] == "scrutin.clos")["contenu"]
    assert avant == [] and clos["bulletins"] == ["contre", "pour", "pour"] and clos["votants"] == sorted(gens[:3])
    assert g.etat.seances[s].pv["points"][0]["votes"][0]["bulletins"] is None
    assert g.m._lire("SELECT * FROM urne") == [] and g.etat.propositions[p].statut == ADOPTEE


def test_no_quorum_then_a_proposal_goes_back_to_the_debate(monde):
    g, _, gens = monde
    p = g.proposer(gens[1], "Cantine", CORPS)
    s = seance(g, gens, p, presents=1)
    with pytest.raises(Irregularite, match="1 membres comptés, 2 requis"):
        g.ouvrir_scrutin(gens[0], s, p)
    g.lever(gens[0], s)
    assert g.etat.propositions[p].statut == DEBAT and g.etat.seances[s].sans_quorum
    s = seance(g, gens, p)
    scrutin(g, gens, s, ["contre", "contre", "pour"])
    g.lever(gens[0], s)
    assert g.etat.propositions[p].statut == REJETEE


def test_links_expire_serve_once_and_die_with_the_rights_of_their_author(monde):
    g, h, (ada, bob, *_) = monde
    lien = g.inviter(ada, ["membre"])
    g.accueillir(lien, "Eve")
    with pytest.raises(Irregularite, match="plus valable"):
        g.accueillir(lien, "Eve 2")
    vieux = g.inviter(ada, ["membre"])
    h.instant += timedelta(days=31)
    with pytest.raises(Irregularite, match="plus valable"):
        g.accueillir(vieux, "Fay")
    g.donner_role(ada, bob, "organisateur")
    de_bob = g.inviter(bob, ["membre"])
    g.retirer_role(ada, next(m.code for m in g.etat.mandats.de(bob) if m.role == "organisateur"))
    with pytest.raises(Irregularite, match="Votre rôle"):
        g.accueillir(de_bob, "Gus")
    assert "Gus" not in g.m.noms().values()  # nothing is kept of a failed attempt
    with pytest.raises(Irregularite, match="déjà pris"):
        g.accueillir(g.inviter(ada, ["membre"]), "  bob ")


def test_leaving_erases_the_person_not_the_votes(monde):
    g, _, gens = monde
    ada, bob, *_ = gens
    p = g.proposer(bob, "Cantine", CORPS)
    g.m.tracer("connexion", bob)
    s = seance(g, gens, p)
    scrutin(g, gens, s, ["pour"] * 3)
    with pytest.raises(Irregularite, match="Quittez d'abord"):
        g.partir(bob)
    g.lever(ada, s)
    g.partir(bob)
    assert bob not in g.m.noms() and g.m.acces(bob) == [] and not g.peut(bob, "lire")
    assert g.m.verifier() == [] and relire(g).etat.propositions[p].auteur == bob
    contenu = Path(g.m.base.execute("PRAGMA database_list").fetchone()["file"]).read_bytes()
    assert b"Bob" not in contenu
    with pytest.raises(Irregularite, match="au moins une personne"):
        g.partir(ada)
    assert ada in g.m.noms()


def test_the_chain_refuses_changes_and_shows_them(monde):
    g, *_ = monde
    with pytest.raises(sqlite3.IntegrityError, match="append only"):
        g.m.base.execute("UPDATE evenements SET auteur = 'x' WHERE rang = 2")
    g.m.base.execute("DROP TRIGGER evenements_fixes")
    g.m.base.execute("UPDATE evenements SET auteur = 'x' WHERE rang = 2")
    assert g.m.verifier() == ["L'événement 2 a été modifié, ou ne suit pas le précédent"]


def test_a_challenge_serves_once_and_a_session_ends(monde):
    g, h, (ada, *_) = monde
    d = g.m.nouveau_defi("connexion")
    assert not g.m.consommer_defi(d, "creation") and g.m.consommer_defi(d, "connexion") and not g.m.consommer_defi(d, "connexion")
    s = g.m.ouvrir_session(ada)
    assert g.m.session(s)["compte"] == ada and s not in json.dumps([tuple(x) for x in g.m._lire("SELECT * FROM sessions")])
    h.instant += timedelta(hours=13)
    assert g.m.session(s) is None


def test_the_rules_on_offer():
    choix = choix_de_regles()
    assert "ue-majorite-qualifiee" not in choix["vote"]  # needs a weight that members do not have
    assert all(REGLES[g] in choix[g] for g in REGLES) and set(choix) - set(REGLES) == FACULTATIFS


@pytest.mark.parametrize(
    ("texte", "raison"),
    [
        ("[[", "pas lisible"),
        ('nom = "x"', "de 1 à 20 mesures"),
        ('cas = ["/etc/hostname"]\n' + REFORME, "d'autres fichiers"),
        (PRIME.split(SECOND)[0], "second fichier"),
        (REFORME + SECOND + REGLE, "second fichier"),
        (PRIME.replace("481.26", "nan"), "un sens"),
        (PRIME + '\n[regles.rsa]\nformule = "1"', "réécrit des règles"),
        ('pays = "../secret"\n' + REFORME, "que la France"),
        (REFORME.replace("0.5", "nan"), "refuse|sortent"),
        (REFORME.replace("0.5", "1e300"), "refuse|sortent"),
        (REFORME.replace('"tva"', '"magie"'), "refuse"),
        (REFORME.replace("2027", '"demain"'), "refuse"),
    ],
)
def test_a_bad_costing_file_is_refused_with_a_reason(texte, raison):
    with pytest.raises(Irregularite, match=raison):
        chiffrer(texte)


def test_an_organisation_votes_through_the_person_who_represents_it(monde):
    g, _, gens = monde
    ada, bob, *_ = gens
    club = g.creer_organisation(ada, "Club de la Rive", "membre", bob)
    with g.agissant(bob, club):
        p = g.proposer(club, "Cantine", CORPS)
    assert g.etat.propositions[p].auteur == club
    assert g.m.evenements()[-1]["contenu"]["par"] == bob
    s = seance(g, gens, p)
    with g.agissant(bob, club):
        g.arriver(club, s)
    g.ouvrir_scrutin(ada, s, p)
    v = g.etat.seances[s].scrutin["code"]
    g.voter(bob, s, v, "contre")
    with g.agissant(bob, club):
        g.voter(club, s, v, "pour")
    assert relire(g).etat.seances[s].scrutin["bulletins"] == {bob: "contre", club: "pour"}
    with pytest.raises(Irregularite, match="ne représentez pas"), g.agissant(ada, club):
        pass
    with pytest.raises(Irregularite, match="Compte introuvable"):
        g.rouvrir(ada, club)


def test_a_delegate_signs_and_the_act_says_for_whom(monde):
    g, _, gens = monde
    ada, bob, chloe, _ = gens
    p = g.proposer(bob, "Cantine", CORPS)
    s = seance(g, gens, p)
    scrutin(g, gens, s, ["pour", "pour", "pour"])
    g.lever(ada, s)
    with pytest.raises(Irregularite, match="date de fin"):
        g.deleguer(ada, chloe, ["signer"], None)
    g.deleguer(ada, chloe, ["signer"], date(2027, 6, 1))
    with pytest.raises(Irregularite, match="pas le vôtre"):
        g.cesser(bob, "d1")
    g.signer(chloe, p, "resolution", "Vice-présidence")
    acte = next(iter(g.etat.registre.actes().values()))
    assert (acte["signataire"], acte["qualite"]) == (chloe, f"Vice-présidence, par délégation de {ada}")
    g.partir(chloe)
    assert not g.peut(chloe, "signer") and relire(g).etat.mandats.delegations[0].fin == g.m.aujourdhui()


def test_a_file_from_before_organisations_opens(tmp_path):
    m = Magasin(tmp_path / "g.db")
    m.base.executescript("ALTER TABLE sessions DROP COLUMN pour")
    m = Magasin(tmp_path / "g.db")
    assert m.session(m.ouvrir_session(m.creer_compte("Ada")))["pour"] is None


def test_a_petition_reaches_its_threshold_and_gets_an_answer(monde):
    g, h, gens = monde
    ada, bob, chloe, dan = gens
    t = g.lancer_petition(bob, "Un banc", "Pour s'asseoir.")
    p = g.etat.petitions[t]
    assert (p.requis, p.fin, len(p.soutiens)) == (2, date(2027, 4, 11), 1)
    with pytest.raises(Irregularite, match="déjà signé"):
        g.soutenir(bob, t)
    with pytest.raises(Irregularite, match="nombre de signatures"):
        g.repondre_petition(ada, t, "Oui")
    g.soutenir(chloe, t)
    g.soutenir(chloe, t, False)
    p = g.etat.petitions[t]
    assert p.statut(g.m.aujourdhui()) == "en attente de réponse" and p.reponse_avant == date(2027, 2, 11)
    with pytest.raises(Irregularite, match="présider"):
        g.repondre_petition(bob, t, "Oui")
    g.repondre_petition(ada, t, "Nous l'inscrivons à la prochaine séance.")
    with pytest.raises(Irregularite, match="plus ouverte"):
        g.soutenir(dan, t)
    code = g.proposer(bob, **g.brouillon(t))
    assert relire(g).etat.propositions[code].origine == t
    autre = g.lancer_petition(dan, "Un arbre", "De l'ombre.")
    h.instant += timedelta(days=120)
    assert g.etat.petitions[autre].statut(g.m.aujourdhui()) == "close"


def test_a_consultation_keeps_no_link_between_people_and_answers(monde):
    g, h, gens = monde
    ada, *autres = gens
    q = [Question("Quel jour ?", "un", ("lundi", "mardi")), Question("Autre chose ?", "libre")]
    c = g.ouvrir_consultation(ada, "Réunion", "", q, date(2027, 1, 20))
    for x, jour in zip(autres, ("lundi", "mardi", "lundi"), strict=True):
        g.repondre(x, c, [[jour], [f"Avis pour {jour}"]])
    with pytest.raises(Irregularite, match="déjà dans l'urne"):
        g.repondre(autres[0], c, [["mardi"], []])
    with pytest.raises(Irregularite, match="20/01/2027"):
        g.depouiller(ada, c)
    h.instant += timedelta(days=10)
    with pytest.raises(Irregularite, match="terminée"):
        g.repondre(ada, c, [["mardi"], []])
    g.depouiller(ada, c)
    x = relire(g).etat.consultations[c]
    assert x.participants == 3 and x.reponses[0] == ["lundi", "lundi", "mardi"]
    trace = json.dumps([e for e in g.m.evenements() if e["genre"].startswith("consultation")])
    assert not any(a in trace for a in autres) and g.m.emarges(c) == []


def test_too_few_answers_are_forgotten_unread(monde):
    g, h, gens = monde
    c = g.ouvrir_consultation(gens[0], "Réunion", "", [Question("Un mot ?", "libre")], date(2027, 1, 12))
    g.repondre(gens[1], c, [["mot-jamais-lu"]])
    h.instant += timedelta(days=2)
    g.depouiller(gens[0], c)
    assert g.etat.consultations[c].reponses is None and g.etat.consultations[c].participants == 1
    assert "mot-jamais-lu" not in "\n".join(g.m.base.iterdump())


def test_a_participatory_budget_from_projects_to_a_proposal(monde):
    g, _, gens = monde
    ada, bob, chloe, dan = gens
    b = g.ouvrir_budget(ada, "Quartier", "", 1000)
    for x, titre, cout in ((bob, "Banc", 500), (chloe, "Four", 500), (dan, "Fresque", 250), (dan, "Pont", 900)):
        g.deposer_projet(x, b, titre, "", cout)
    for cout in (0, 1001):
        with pytest.raises(Irregularite, match="euros entiers"):
            g.deposer_projet(bob, b, "Trop", "", cout)
    g.ecarter_projet(ada, b, "J4", "La rivière n'est pas à nous.")
    g.ouvrir_vote_budget(ada, b)
    with pytest.raises(Irregularite, match="autre étape"):
        g.deposer_projet(bob, b, "Tard", "", 10)
    with pytest.raises(Irregularite, match="pas au vote"):
        g.choisir_projets(bob, b, ["J4"])
    for x, choix in ((ada, ["J1", "J2"]), (bob, ["J1", "J2"]), (chloe, ["J1", "J2"]), (dan, ["J3"])):
        g.choisir_projets(x, b, choix)
    g.clore_budget(ada, b)
    r = relire(g).etat.budgets[b].resultat
    assert set(r.finances) == {"J1", "J3"} and r.servis == 4  # three quarters of the voters cannot take it all
    code = g.proposer(bob, **g.brouillon(b))
    assert "Fresque, pour 250 euros." in g.etat.propositions[code].texte.articles["1"]


def test_a_group_founded_before_still_opens(monde):
    """Its rules say nothing of participation: the rest works, and this part says why it does not."""
    g, h, _ = monde
    m = Magasin(":memory:", h)
    vieux = Groupe(m)
    eve = m.creer_compte("Eve")
    c = dict(g.m.evenements()[0]["contenu"])
    c["regles"] = {k: v for k, v in c["regles"].items() if k != "participation"}
    vieux._noter(eve, "groupe.cree", **c)
    vieux._donner(eve, eve, "membre", m.aujourdhui(), None)
    assert vieux.proposer(eve, "Cantine", CORPS) == "P1"
    with pytest.raises(Irregularite, match="avant la participation"):
        vieux.lancer_petition(eve, "Un banc", "Pour s'asseoir.")


def test_the_simulator_still_separates_its_two_files_the_same_way():
    assert SECOND.strip() in (RACINE / "ecran" / "simulateur.html").read_text(encoding="utf-8")


def test_from_the_text_adopted_to_the_rule_a_computer_applies(monde, tmp_path):
    g, _, gens = monde
    ada, bob, chloe, _ = gens
    texte = "## Article 1\n\nLa bonification de la prime d'activité vaut au plus {} euros."
    p = g.proposer(bob, "Doubler la bonification", texte.format("481,26"), "", PRIME)
    x = g.etat.propositions[p]
    assert g.concordance(x, x.texte, x.chiffrage).complete and x.chiffrage["foyers"][0] > 0
    g.amender(chloe, p, texte.format("400"))
    s = seance(g, gens, p)
    scrutin(g, gens, s, ["pour", "pour", "pour"])
    scrutin(g, gens, s, ["pour", "pour", "pour"])
    g.lever(ada, s)
    x = g.etat.propositions[p]
    assert g.regle_a_accorder(x)  # the amendment changed the text and not the code
    with pytest.raises(Irregularite, match="Bonification maximale"):
        g.accorder_regle(bob, p, PRIME)
    with pytest.raises(Irregularite, match="signer"):
        g.accorder_regle(chloe, p, PRIME.replace("481.26", "400"))
    g.accorder_regle(bob, p, PRIME.replace("481.26", "400"))
    g.signer(ada, p, "resolution", "Présidence")
    with pytest.raises(Irregularite, match="en vigueur"):
        g.regle_codee(p)
    g.accomplir(ada, "RES-2027-001", "publication")
    fichier = tmp_path / "loi.toml"
    fichier.write_text(relire(g).regle_codee(p), encoding="utf-8")
    v = loi_du_pays("fr", fichier).parametres["prime_bonification"].au(g.m.aujourdhui())
    assert (v.contenu, v.source) == (400, "RES-2027-001, article 1, alinéa 1")


def test_a_document_is_filed_proved_frozen_then_destroyed(monde):
    g, h, gens = monde
    ada, bob, *_ = gens
    contenu = b"Le loyer est de 300 euros.\n"
    with pytest.raises(Irregularite, match="verser des documents"):
        g.verser(bob, "Rapport", "courant", None, "a.txt", contenu)
    d = g.verser(ada, "Rapport annuel", "courant", None, "C:\\privé\\rapport.txt", contenu)
    assert g.etat.documents[d].fichier == "rapport.txt" and g.lire_document(bob, d) == contenu
    assert [x.code for x in g.reconnaitre(bob, contenu)] == [d] and g.reconnaitre(bob, contenu + b" ") == []
    g.dater_document(ada, d, date(2027, 1, 1))
    with pytest.raises(Irregularite, match="délai court"):
        g.eliminer(ada, d)
    g.geler(ada, d, "Litige en cours")
    h.instant += timedelta(days=6 * 365)
    with pytest.raises(Irregularite, match="gelé"):
        g.eliminer(ada, d)
    g.geler(ada, d, "")
    g.eliminer(ada, d)
    x = relire(g)
    assert "300 euros" not in "\n".join(x.m.base.iterdump()) and x.m.verifier() == []
    assert [y.code for y in x.reconnaitre(bob, contenu)] == [d]  # its fingerprint still vouches for a copy
    with pytest.raises(Irregularite, match="éliminé le"):
        x.lire_document(bob, d)


def test_a_reserved_document_is_hidden_and_its_reading_logged(monde):
    g, _, (ada, bob, *_) = monde
    d = g.verser(ada, "Courrier reçu", "personnel", None, "lettre.txt", b"introuvable")
    with pytest.raises(Irregularite, match="introuvable"):
        g.document(bob, d)
    assert g.documents_de(bob) == [] and g.reconnaitre(bob, b"introuvable") == [] and g.chercher(bob, "courrier") == []
    g.lire_document(ada, d)
    assert g.m.acces(ada)[0]["genre"] == f"document réservé {d} ouvert"


def test_a_file_changed_behind_the_app_is_not_given(monde):
    g, _, (ada, *_) = monde
    d = g.verser(ada, "Rapport", "courant", None, "a.txt", b"vrai")
    g.m.base.execute("UPDATE pieces SET contenu = ? WHERE code = ?", (b"faux", d))
    with pytest.raises(Irregularite, match="modifié hors"):
        g.lire_document(ada, d)


def test_the_proof_can_be_checked_without_the_app(monde):
    g, _, (ada, bob, *_) = monde
    d = g.verser(ada, "Rapport", "courant", None, "a.txt", b"vrai")
    g.proposer(bob, "Cantine", CORPS)
    preuve = json.loads(g.preuve(bob, d))
    e = preuve["evenement"]
    corps = json.dumps(
        {k: v for k, v in e.items() if k != "empreinte"}, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    assert hashlib.sha256(corps.encode()).hexdigest() == e["empreinte"]
    assert e["contenu"]["empreinte"] == hashlib.sha256(b"vrai").hexdigest()
    assert len(preuve["suite"]) == 1 and "Cantine" not in json.dumps(preuve)


def test_the_search_reads_everything_the_group_wrote(monde):
    g, _, gens = monde
    ada, bob, chloe, _ = gens
    p = g.proposer(bob, "Cantine", CORPS, "Un exposé sur les légumes")
    g.argumenter(chloe, p, "1", 1, "pour", "Les légumes du potager.")
    g.amender(chloe, p, CORPS + "\n\nLes légumes sont locaux.")
    g.lancer_petition(bob, "Des légumes", "Chaque jour.")
    g.verser(ada, "Menu", "courant", None, "menu.txt", "Légumes à volonté".encode())
    g.verser(ada, "Photo", "courant", None, "photo.png", "Légumes".encode())
    s = seance(g, gens, p)
    g.lever(ada, s)
    genres = [t.fiche.genre for t in g.chercher(bob, "LEGUMES")]
    assert genres[0] == "Pétition" and sorted(genres) == ["Amendement", "Argument", "Document", "Proposition", "Pétition"]
    assert g.chercher(bob, "séance")[0].fiche.genre == "Procès-verbal"


@pytest.mark.parametrize("classe", [Groupe, Etat, Pages])
def test_no_part_of_the_app_hides_a_method_of_another(classe):
    vus = {}
    for k in classe.__mro__[:-1]:
        for nom in vars(k):
            if not nom.startswith("__"):
                vus.setdefault(nom, []).append(k.__name__)
    assert {nom: ou for nom, ou in vus.items() if len(ou) > 1} == {}
