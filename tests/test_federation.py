"""Institutions on separate machines: signatures, the list of members, readings, and what a dishonest one can try."""

import json
import stat
from dataclasses import replace
from datetime import date, timedelta
from threading import Thread

import pytest

from modules.echanges.echanges import LECTURE, REFUS
from modules.echanges.exemple import AGENT
from modules.federation import signature
from modules.federation.annuaire import (
    ADMISSION,
    ADRESSE,
    CLE,
    DEPART,
    EXCLUSION,
    SECOURS,
    Annuaire,
    approuver,
    lire_federation,
)
from modules.federation.exemple import JOUR, LOU, REGLES, demander, fonder, ouvrir
from modules.federation.noeud import Injoignable
from modules.federation.reseau import envoyer, servir
from modules.federation.signature import nouvelle_cle, publique, signer, valable
from modules.reglement import Irregularite

# --- Signatures


@pytest.mark.parametrize(
    "cle, attendue, message, signature_attendue",
    [  # RFC 8032, 7.1, tests 1 to 3
        (
            "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
            "",
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
        ),
        (
            "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
            "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
            "72",
            "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00",
        ),
        (
            "c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
            "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
            "af82",
            "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a",
        ),
    ],
)
def test_the_vectors_of_the_standard(cle, attendue, message, signature_attendue):
    cle, message = bytes.fromhex(cle), bytes.fromhex(message)
    assert publique(cle).hex() == attendue
    s = signer(cle, message)
    assert s.hex() == signature_attendue and valable(publique(cle), message, s)
    assert not valable(publique(cle), message + b"x", s)
    assert not valable(publique(nouvelle_cle()), message, s)
    # Adding the order of the group gives another number that would pass a careless check.
    autre = s[:32] + (int.from_bytes(s[32:], "little") + signature.L).to_bytes(32, "little")
    assert not valable(publique(cle), message, autre)


def test_a_key_that_signs_anything_is_refused():
    neutre = (1).to_bytes(32, "little")
    assert not valable(neutre, b"n'importe quoi", neutre + bytes(32))


def test_a_key_file_is_private_and_never_replaced(tmp_path):
    f = tmp_path / "cle"
    signature.ecrire_cle(f, nouvelle_cle())
    assert stat.S_IMODE(f.stat().st_mode) == 0o600
    with pytest.raises(FileExistsError):
        signature.ecrire_cle(f, nouvelle_cle())


# --- The list of members


@pytest.fixture
def liste():
    cles = {k: nouvelle_cle() for k in ("a", "b", "c", "d")}
    regles = lire_federation(REGLES / "federation" / "exemple.toml")
    return Annuaire.relire([fonder(regles, cles, {k: f"https://{k}.exemple/" for k in cles})]), cles


def signe(e, cles, *qui):
    for k in qui:
        approuver(e, k, lambda m, k=k: signer(cles[k], m))
    return e


def test_more_than_half_let_a_newcomer_in(liste):
    a, cles = liste
    cles["nouvelle"] = nouvelle_cle()
    e = a.proposer(JOUR, ADMISSION, code="e", nom="E", adresse="https://e.exemple/", cle=publique(cles["nouvelle"]).hex())
    signe(e, cles, "a", "b", "c")
    with pytest.raises(Irregularite, match="nouvelle clé"):
        a.ajouter(e)
    signe(e, cles, "nouvelle")
    deux = json.loads(json.dumps(e))
    del deux["signatures"]["c"]
    with pytest.raises(Irregularite, match="2 accords sur 4"):
        a.ajouter(deux)
    a.ajouter(e)
    assert "e" in a.membres and Annuaire.relire(a.evenements).tete == a.tete


def test_nobody_acts_for_another(liste):
    a, cles = liste
    for e in (
        a.proposer(JOUR, ADRESSE, code="b", adresse="https://pirate.exemple/"),
        a.proposer(JOUR, DEPART, code="b"),
        a.proposer(JOUR, CLE, code="b", cle=publique(cles["a"])[::-1].hex()),
    ):
        with pytest.raises(Irregularite, match="signature"):
            a.ajouter(signe(e, cles, "a", "c", "d"))
    e = a.proposer(JOUR, EXCLUSION, code="b", motif="Données revendues")
    signe(e, cles, "b", "a")
    assert "1 accord sur 3" in a.manquantes(e)  # one does not vote on oneself
    a.ajouter(signe(e, cles, "c"))
    with pytest.raises(Irregularite, match="déjà servi"):
        a.proposer(JOUR, ADMISSION, code="b", nom="B", adresse="https://b.exemple/", cle=publique(cles["b"]).hex())


def test_a_key_changes_with_the_old_one_or_with_the_others(liste):
    a, cles = liste
    anciennes = dict(cles)
    cles["nouvelle"] = nouvelle_cle()
    a.ajouter(signe(a.proposer(JOUR, CLE, code="b", cle=publique(cles["nouvelle"]).hex()), cles, "b", "nouvelle"))
    cles["b"], cles["nouvelle"] = cles["nouvelle"], nouvelle_cle()
    e = a.proposer(JOUR, SECOURS, code="b", cle=publique(cles["nouvelle"]).hex(), motif="Clé perdue")
    a.ajouter(signe(e, cles, "nouvelle", "a", "c"))
    with pytest.raises(Irregularite):
        a.ajouter(signe(a.proposer(JOUR, DEPART, code="b"), anciennes, "b"))


def test_two_lists_that_part_ways_are_noticed(liste):
    a, cles = liste
    autre = Annuaire.relire(a.evenements)
    a.ajouter(signe(a.proposer(JOUR, ADRESSE, code="a", adresse="https://un.exemple/"), cles, "a"))
    assert Annuaire.relire(autre.evenements).suivre(a.evenements) == 1
    autre.ajouter(signe(autre.proposer(JOUR, ADRESSE, code="a", adresse="https://deux.exemple/"), cles, "a"))
    with pytest.raises(Irregularite, match="Deux listes"):
        a.suivre(autre.evenements)


@pytest.mark.parametrize("change", [{"rang": 1}, {"genre": "coup d'État"}, {"contenu": {}}, {"jour": "hier"}, {"precedent": "0"}])
def test_an_unreadable_line_is_refused(liste, change):
    a, cles = liste
    e = signe(a.proposer(JOUR, DEPART, code="a"), cles, "a") | change
    with pytest.raises(Irregularite):
        a.ajouter(e)
    a.ajouter(signe(a.proposer(JOUR, DEPART, code="a"), cles, "a"))
    assert "a" not in a.membres


# --- Readings


class Fil:
    """The network, in memory: it can be cut, listened to, or tampered with."""

    def __init__(self):
        self.noeuds, self.envois, self.coupe, self.retour = {}, [], None, lambda x: x

    def __call__(self, adresse, message):
        self.envois.append(message)
        if self.coupe == "avant":
            raise OSError
        r = self.noeuds[adresse].recevoir(message)
        if self.coupe == "après" or r is None:
            raise OSError
        return self.retour(r)


@pytest.fixture
def cas():
    fil = Fil()
    noeuds, fiche, horloge = ouvrir(fil)
    fil.noeuds = {n.annuaire.membres[k].adresse: n for k, n in noeuds.items()}
    return fil, noeuds["mairie"], noeuds["transports"], fiche, horloge


def genres(n):
    return [e["genre"] for e in n.institution.journal.journal]


def test_a_request_from_one_machine_to_another(cas):
    _fil, mairie, transports, fiche, _ = cas
    dossier = demander(transports)
    assert dossier.evenements[0]["reponses"]["voie"] == "3 rue des Tilleuls"
    age = transports.lire("soixante_ans", AGENT, dossier)
    assert age.oui is True and not age.valeurs
    vues = mairie.institution.journal.lectures_de(fiche, JOUR)
    assert [v["code"] for v in vues][-1] == age.code and "votre demande" in vues[-1]["pourquoi"]
    assert not transports.comparer("mairie") and not mairie.comparer("transports")
    assert transports.tetes["mairie"] == mairie.institution.journal.tete
    assert not mairie.institution.journal.verifier() and not transports.institution.journal.verifier()


def test_what_the_asking_side_refuses_never_leaves(cas):
    fil, mairie, transports, *_ = cas
    with pytest.raises(Irregularite, match="demande en cours"):
        transports.lire("soixante_ans", AGENT, identite=LOU)
    with pytest.raises(Irregularite):
        transports.lire("soixante_ans", "inconnu", demander(transports))
    assert len(fil.envois) == 1  # the one that filled the form in
    with pytest.raises(Irregularite, match="Aucune règle"):
        mairie.lire("soixante_ans", AGENT)


def test_the_holder_applies_its_own_rules(cas):
    _fil, mairie, transports, *_ = cas
    dossier = demander(transports)
    sienne = mairie.echanges.lectures["soixante_ans"]
    mairie.echanges = replace(
        mairie.echanges, lectures={**mairie.echanges.lectures, "soixante_ans": replace(sienne, age_minimum=65)}
    )
    with pytest.raises(Irregularite, match="même règle"):
        transports.lire("soixante_ans", AGENT, dossier)
    mairie.echanges = replace(mairie.echanges, lectures={})
    with pytest.raises(Irregularite, match="Aucune règle"):
        transports.lire("soixante_ans", AGENT, dossier)
    assert genres(mairie)[-1] == REFUS


def test_an_unknown_person_is_a_refusal_on_both_sides(cas):
    _, mairie, transports, *_ = cas
    dossier = demander(transports)
    dossier.evenements[0]["reponses"]["nom"] = "Autre"
    with pytest.raises(Irregularite, match="introuvable"):
        transports.lire("soixante_ans", AGENT, dossier)
    assert genres(mairie)[-1] == genres(transports)[-1] == REFUS and not transports.comparer("mairie")


@pytest.mark.parametrize("quand, chez_mairie", [("avant", 1), ("après", 2)])
def test_a_cut_line_leaves_no_gap_between_the_logs(cas, quand, chez_mairie):
    fil, mairie, transports, *_ = cas
    dossier = demander(transports)
    fil.coupe = quand
    with pytest.raises(Injoignable, match="Mairie ne répond pas"):
        transports.lire("soixante_ans", AGENT, dossier)
    fil.coupe = None
    assert len(genres(mairie)) == chez_mairie and genres(transports) == [LECTURE, REFUS]
    ecarts = transports.comparer("mairie")
    assert len(ecarts) == (quand == "avant")  # the holder never heard of it: that shows, and harms nobody


def test_a_log_that_hides_a_reading_is_found_out(cas):
    _, mairie, transports, *_ = cas
    demander(transports)
    code = transports.institution.journal.journal[-1]["code"]
    transports.institution.journal.journal.clear()
    assert mairie.comparer("transports") == [f"{code} : absente du journal de transports"]


def test_messages_that_deserve_no_answer(cas):
    fil, mairie, transports, _, horloge = cas
    demander(transports)
    envoi = fil.envois[-1]
    assert mairie.recevoir(envoi) is None  # said twice
    faux = json.loads(envoi)
    faux["message"]["corps"]["type"] = "contact_urgent"
    assert mairie.recevoir(json.dumps(faux).encode()) is None
    assert transports.recevoir(envoi) is None  # "transports" did write it, but to someone else
    horloge.instant += timedelta(seconds=121)
    assert mairie.recevoir(envoi) is None
    horloge.instant += timedelta(days=1)
    for x in (b"", b"[]", b"{}", b'{"message": 3}', b"\xff", b"[" * 60000, b"x" * 70000, envoi):
        assert mairie.recevoir(x) is None
    assert mairie.rejets["déjà reçu"] == 1 and mairie.rejets["mal signé"] == 1 and mairie.rejets["trop long"] == 1
    assert len(genres(mairie)) == 1


def test_a_restart_does_not_let_an_old_message_through(cas):
    fil, mairie, transports, *_ = cas
    demander(transports)
    mairie._vues.clear()
    reponse = json.loads(mairie.recevoir(fil.envois[-1]))
    assert "déjà servi" in reponse["message"]["refus"] and "corps" not in reponse["message"]


def test_an_answer_from_someone_else_is_not_used(cas):
    fil, _mairie, transports, *_ = cas
    premieres = []
    fil.retour = lambda r: premieres.append(r) or r
    dossier = demander(transports)
    fil.retour = lambda r: premieres[0]  # an old answer, rightly signed
    with pytest.raises(Irregularite, match="ne vient pas de"):
        transports.lire("soixante_ans", AGENT, dossier)
    fil.retour = lambda r: r.replace(b'"oui":true', b'"oui":false')
    with pytest.raises(Irregularite, match="ne vient pas de"):
        transports.lire("soixante_ans", AGENT, dossier)


def test_an_excluded_member_gets_no_answer(cas):
    _fil, mairie, transports, *_ = cas
    dossier = demander(transports)
    e = mairie.annuaire.proposer(JOUR, EXCLUSION, code="transports", motif="Données revendues")
    mairie.approuver(e)
    mairie.annuaire.ajouter(e)
    with pytest.raises(Injoignable):
        transports.lire("soixante_ans", AGENT, dossier)
    assert mairie.rejets["inconnu"] == 1


def test_the_log_is_saved_before_anything_goes_out(cas):
    _fil, mairie, transports, *_ = cas

    def disque_plein():
        raise OSError("disk full")

    mairie.garder = disque_plein
    with pytest.raises(Injoignable):
        demander(transports)


def test_an_emergency_is_marked_on_both_sides(cas):
    _, mairie, transports, *_ = cas
    r = transports.lire("contact_urgent", AGENT, identite=LOU, urgence="Malaise dans un bus")
    assert r.valeurs == {"contact": "06 00 00 00 00"}
    assert r.code in mairie.institution.journal.a_examiner() and r.code in transports.institution.journal.a_examiner()


# --- Over the web


def test_two_real_servers():
    noeuds, *_ = ouvrir()
    mairie = noeuds["mairie"]
    serveur = servir(mairie)
    Thread(target=serveur.serve_forever, daemon=True).start()
    adresse = f"http://127.0.0.1:{serveur.server_port}/"
    try:
        e = mairie.annuaire.proposer(JOUR, ADRESSE, code="mairie", adresse=adresse)
        mairie.approuver(e)
        for n in noeuds.values():
            n.annuaire.ajouter(e)
        assert demander(noeuds["transports"]).evenements[0]["reponses"]["localite"] == "Exempleville"
        assert noeuds["transports"].actualiser("mairie") == 0
        for message in (b"{}", b"x" * 70000):
            with pytest.raises(OSError):
                envoyer(adresse, message)
    finally:
        serveur.shutdown()
        serveur.server_close()


def test_nothing_travels_in_the_clear():
    with pytest.raises(Irregularite, match="https"):
        envoyer("http://mairie.exemple/", b"")
    with pytest.raises(ValueError, match="certificate"):
        servir(ouvrir()[0]["mairie"], "0.0.0.0")


def test_a_date_survives_the_trip(cas):
    _, mairie, transports, *_ = cas
    x = replace(
        transports.echanges.lectures["soixante_ans"], reponse="valeurs", age_minimum=None, procedures=(), identite={"nom": "nom"}
    )
    for n in (mairie, transports):
        n.echanges = replace(n.echanges, lectures={"naissance": x})
    assert transports.lire("naissance", AGENT, identite=LOU).valeurs == {"naissance": date(1960, 5, 4)}
