import http.client
import json
import re
import threading
from urllib.parse import urlencode

import pytest

from app.cles import b64
from app.exemple import groupe_invente
from app.groupe import Groupe
from app.magasin import Magasin
from app.pages import md, nommer
from app.serveur import serveur
from tests.test_app_cles import Appareil
from tests.test_app_groupe import PRIME, REGLES


class Navigateur:
    """A browser with a passkey, reduced to what the server sees of it."""

    def __init__(self, port, secret=7):
        self.port, self.appareil, self.biscuit, self.jeton = port, Appareil(secret), None, ""

    def demander(self, methode, chemin, champs=None, brut=None, **entetes):
        # The first visit to /simulateur builds the page: 6 to 9 seconds on a fast machine, more on a busy one.
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        entetes = {"Host": f"localhost:{self.port}"} | {k.replace("_", "-"): v for k, v in entetes.items()}
        if self.biscuit:
            entetes["Cookie"] = self.biscuit
        corps = None
        if methode == "POST":
            entetes = {"Origin": f"http://localhost:{self.port}"} | entetes
            corps = urlencode({"jeton": self.jeton} | (champs or {}), doseq=True) if brut is None else brut
        c.request(methode, chemin, corps, entetes)
        r = c.getresponse()
        texte = r.read().decode(errors="replace")
        if biscuit := r.getheader("Set-Cookie"):
            self.biscuit = biscuit.split(";")[0]
        if m := re.search(r'name="jeton" value="([^"]+)"', texte):
            self.jeton = m[1]
        c.close()
        return r, texte

    def lire(self, chemin):
        r, texte = self.demander("GET", chemin)
        assert r.status == 200, (r.status, texte)
        return texte

    def envoyer(self, chemin, **champs):
        return self.demander("POST", chemin, champs)

    def faire(self, chemin, **champs):
        """Do something that must work, and return the page it leads to."""
        r, texte = self.envoyer(chemin, **champs)
        assert r.status == 303, (r.status, re.sub(r"<[^>]+>", " ", texte)[-300:])
        return r.getheader("Location")

    def _defi(self, usage):
        return json.loads(self.envoyer("/cles/defi", usage=usage)[1])["defi"]

    def creer(self, chemin, **champs):
        defi = self._defi("creation")
        client, donnees, publique = self.appareil.creer(defi, f"http://localhost:{self.port}")
        return self.envoyer(chemin, defi=defi, client=b64(client), donnees=b64(donnees), publique=b64(publique), **champs)

    def entrer(self):
        defi = self._defi("connexion")
        client, donnees, signature = self.appareil.connecter(defi, f"http://localhost:{self.port}")
        cle = b64(self.appareil.identifiant)
        return self.envoyer("/entree", defi=defi, cle=cle, client=b64(client), donnees=b64(donnees), signature=b64(signature))


def lancer(groupe, **options):
    s = serveur(groupe, 0, **options)
    threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    return s


@pytest.fixture
def neuf(tmp_path):
    s = lancer(Groupe(Magasin(tmp_path / "g.db")), fondation="secret")
    yield s.server_address[1], s.RequestHandlerClass.app
    s.shutdown()
    s.server_close()


@pytest.fixture
def essai():
    g, gens = groupe_invente()
    s = lancer(g, essai=gens)
    navigateurs = []
    for compte in gens:
        n = Navigateur(s.server_address[1])
        n.faire("/essai", compte=compte)
        n.lire("/moi")
        navigateurs.append(n)
    yield g, navigateurs
    s.shutdown()
    s.server_close()


def fonder(port, **champs):
    n = Navigateur(port)
    r, texte = n.creer("/fonder", **{"lien": "secret", "groupe": "Les voisins", "nom": "Ada"} | REGLES | champs)
    return n, r, texte


def test_founding_inviting_and_signing_in(neuf):
    port, app = neuf
    assert fonder(port, lien="autre")[1].status == 409
    ada, r, _ = fonder(port)
    assert r.status == 200 and "HttpOnly" in r.getheader("Set-Cookie") and "SameSite" in r.getheader("Set-Cookie")
    assert fonder(port)[1].status == 409  # once only
    ada.lire("/membres")
    page = ada.envoyer("/invitations", role=["membre"])[1]
    lien = re.search(r"/invitation#([\w-]+)", page)[1]
    bob = Navigateur(port, 11)
    assert bob.creer("/invitation", lien=lien, nom="Bob <b>")[0].status == 200
    assert "Bob &lt;b&gt;" in ada.lire("/membres") and "<b>Bob <b>" not in ada.lire("/membres")
    bob.biscuit = None
    assert bob.demander("GET", "/")[0].getheader("Location") == "/entree"
    assert bob.entrer()[0].status == 200 and "Propositions" in bob.lire("/")
    assert Navigateur(port, 13).entrer()[0].status == 409  # a key nobody knows
    assert lien not in json.dumps([tuple(x) for x in app.m._lire("SELECT * FROM liens")])


def test_a_way_back_closes_the_lost_key(neuf):
    port, app = neuf
    ada, *_ = fonder(port)
    ada.lire("/membres")
    lien = re.search(r"/invitation#([\w-]+)", ada.envoyer("/invitations", role="membre")[1])[1]
    bob = Navigateur(port, 11)
    bob.creer("/invitation", lien=lien, nom="Bob")
    compte = next(c for c, n in app.m.noms().items() if n == "Bob")
    retour = re.search(r"/retour#([\w-]+)", ada.envoyer("/retours", personne=compte)[1])[1]
    nouveau = Navigateur(port, 17)
    assert nouveau.creer("/retour", lien=retour)[0].status == 200
    assert "Bob" in nouveau.lire("/moi") and "lien de retour" in nouveau.lire("/moi")
    assert bob.demander("GET", "/moi")[0].status == 303 and bob.entrer()[0].status == 409
    assert nouveau.demander("GET", "/acces.csv")[0].status == 409  # for organisers
    assert "lien de retour" in ada.lire("/acces.csv")


def test_a_whole_sitting_through_the_pages(essai):
    g, (alix, noa, sacha, lou) = essai
    seance = alix.faire("/seances", jour=g.m.aujourdhui().isoformat(), proposition="P1")
    alix.faire(f"{seance}/ouvrir")
    lou.faire(f"{seance}/pouvoir", porteur=noa_id(g))
    for n in (noa, sacha):
        n.faire(f"{seance}/arriver")
    v = g.etat.seances[seance.rsplit("/", 1)[1]]
    while point := v.suivant():
        alix.faire(f"{seance}/scrutin", point=point)
        assert "Le vote de Lou, par pouvoir" in noa.lire(seance)
        for n in (alix, noa, sacha):
            n.faire(f"{seance}/voter", scrutin=v.scrutin["code"], choix="pour")
        alix.faire(f"{seance}/clore")
    alix.faire(f"{seance}/lever")
    assert "Procès-verbal" in sacha.lire(seance) and "Lou à Noa" in sacha.lire(seance)
    json.loads(alix.lire(f"{seance}/proces-verbal.json"))
    assert "Signer la décision" in alix.lire("/propositions/P1") and "Signer la décision" not in noa.lire("/propositions/P1")
    alix.faire("/propositions/P1/signer", type="resolution", qualite="présidente")
    alix.faire("/actes/formalite", numero=g.etat.propositions["P1"].numero, formalite="publication", retour="/propositions/P1")
    public = Navigateur(alix.port).lire("/journal")
    assert "Signé : Alix, présidente" in public and "Rien n&#x27;a été modifié" in public
    assert "En vigueur depuis" in noa.lire("/propositions/P1")


def noa_id(g):
    return next(c for c, n in g.m.noms().items() if n == "Noa")


def test_what_people_write_stays_text(essai):
    _, (alix, noa, *_) = essai
    mechant = "<script>alert(1)</script>\"'><img src=x onerror=alert(1)>"
    p = noa.faire("/propositions", titre=mechant, corps=f"{mechant} **gras** ~~barré~~", expose=mechant)
    noa.faire(f"{p}/arguments", article="1", alinea="1", sens="pour", propos=mechant)
    noa.faire(f"{p}/amender", corps=f"Autre {mechant}", expose=mechant)
    for chemin in ("/", p, f"{p}/amender", "/seances"):
        page = alix.lire(chemin)
        assert "<script>alert" not in page and "<img" not in page and "&lt;script&gt;" in page


def test_a_refused_text_is_given_back(essai):
    _, (_, noa, *_) = essai
    r, page = noa.envoyer("/propositions", titre="Mon titre", corps="Mon texte", expose="", reforme='nom = "x"')
    assert r.status == 409 and "Mon texte" in page and "de 1 à 20 mesures" in page
    r, page = noa.envoyer("/propositions/P1/amender", corps="## Article 9\n\nx\n\n## Article 9\n\ny")
    assert r.status == 409 and "Article 9" in page


def test_requests_from_elsewhere_are_refused(essai):
    g, (alix, noa, *_) = essai
    rang = g.etat.rang
    champs = {"titre": "x", "corps": "y"}
    assert noa.demander("POST", "/propositions", champs, Origin="http://ailleurs.example")[0].status == 403
    assert noa.demander("POST", "/propositions", champs, Origin="null")[0].status == 403
    assert noa.demander("POST", "/propositions", champs | {"jeton": alix.jeton})[0].status == 403
    assert noa.demander("GET", "/", Host="ailleurs.example")[0].status == 421
    assert Navigateur(noa.port).envoyer("/propositions", **champs)[0].status == 403
    assert Navigateur(noa.port).demander("POST", "/propositions", champs, Content_Length="999999999")[0].status == 413
    assert g.etat.rang == rang


def test_reading_needs_a_role(essai):
    g, (alix, noa, *_) = essai
    prives = [
        "/",
        "/propositions/P1",
        "/seances",
        "/membres",
        "/simulateur",
        "/propositions/nouvelle",
        "/propositions/P1/amender",
    ]
    for chemin in prives:
        assert Navigateur(noa.port).demander("GET", chemin)[0].status == 303
    alix.faire("/roles/retirer", code=next(m.code for m in g.etat.mandats.de(noa_id(g))))
    for chemin in prives:
        assert noa.demander("GET", chemin)[0].status == 403
    noa.lire("/moi")  # one's own account stays open, to close it


def test_every_page_carries_its_protections(essai):
    _, (alix, *_) = essai
    for chemin in ("/", "/journal", "/membres", "/moi", "/simulateur", "/rien", "/propositions/P99", "/seances/S0"):
        r, page = alix.demander("GET", chemin)
        assert r.getheader("X-Frame-Options") == "DENY" and "default-src 'none'" in r.getheader("Content-Security-Policy")
        assert "Traceback" not in page
    assert "'unsafe-inline'" not in alix.demander("GET", "/")[0].getheader("Content-Security-Policy")


def test_the_trial_door_does_not_exist_in_a_real_group(neuf):
    port, app = neuf
    fonder(port)
    assert Navigateur(port).envoyer("/essai", compte=next(iter(app.m.noms())))[0].status == 404


def test_names_replace_identifiers_in_text_only():
    page = '<input value="p_0123456789ab"> p_0123456789ab p_ffffffffffff'
    assert nommer(page, {"p_0123456789ab": "<Ada>"}) == '<input value="p_0123456789ab"> &lt;Ada&gt; Compte fermé'


def test_the_small_markdown():
    assert (
        md("# T\n\na **b** <i>\n- `c`\n- d") == "<h2>T</h2><p>a <b>b</b> &lt;i&gt;</p><ul><li><code>c</code></li><li>d</li></ul>"
    )


def test_acting_for_an_organisation_from_the_pages(essai):
    g, (alix, noa, *_) = essai
    noa_ = noa_id(g)
    alix.lire("/membres")
    alix.faire("/organisations", nom="Club <b>", role="membre", personne=noa_)
    club = next(c for c, nom in g.m.noms().items() if nom == "Club <b>")
    assert "Représentée par Noa" in alix.lire("/membres")
    assert alix.envoyer("/moi/agir", pour=club)[0].status == 409
    noa.faire("/moi/agir", pour=club)
    assert "Vous agissez au nom de Club &lt;b&gt;" in noa.lire("/")
    noa.faire("/propositions", titre="Au nom du club", corps="Un texte.")
    assert list(g.etat.propositions.values())[-1].auteur == club
    assert noa.envoyer("/roles", personne=noa_, role="presidence")[0].status == 409
    alix.faire("/pouvoirs/clore", code="d2", retour="membres")
    assert "Vous agissez" not in noa.lire("/")  # back to oneself as soon as it ends


def test_delegating_from_one_s_page(essai):
    g, (alix, noa, *_) = essai
    assert "Déléguer" not in noa.lire("/moi")
    assert "Déléguer" in alix.lire("/moi")
    alix.faire(
        "/delegations",
        personne=noa_id(g),
        droit=["publier"],
        fin=str(g.m.aujourdhui().replace(day=1).replace(year=g.m.aujourdhui().year + 1)),
    )
    assert g.peut(noa_id(g), "publier") and "De Alix" in noa.lire("/moi")
    noa.faire("/pouvoirs/clore", code="d2")
    assert not g.peut(noa_id(g), "publier")


def test_participation_from_the_pages(essai):
    _, (alix, noa, *_) = essai
    assert "Éclairer le chemin" in noa.lire("/participation")
    noa.faire("/petitions/T1/signer")
    assert "doit répondre au plus tard" in noa.lire("/petitions/T1")
    alix.faire("/petitions/T1/repondre", propos="Une lampe <b>solaire</b>.")
    assert "&lt;b&gt;solaire" in noa.lire("/petitions/T1")
    lien = noa.faire("/propositions", origine="T1", titre="Éclairer", corps="Une lampe est posée.")
    assert 'href="/petitions/T1"' in noa.lire(lien) and lien in noa.lire("/petitions/T1")
    noa.faire("/consultations/C1/repondre", r0="Lundi")
    assert "Votre réponse est déposée" in noa.lire("/consultations/C1")
    r, page = alix.envoyer("/consultations", titre="X", fin="2099-01-01", q0="Où ?", g0="un", o0="ici")
    assert r.status == 409 and "deux réponses différentes" in page and "Où ?" in page
    assert alix.envoyer("/consultations", titre="X", fin="2099-01-01", q0="Où ?", g0="x")[0].status == 409
    alix.faire("/consultations", titre="X", fin="2099-01-01", q0="Où ?", g0="un", o0="ici\r\nlà", q1="Pourquoi ?", g1="libre")
    alix.lire("/consultations/C2")
    noa.faire("/budgets/B1/projets", titre="Une fresque", cout="2 500")
    alix.faire("/budgets/B1/ecarter", projet="J2", motif="Trop de bruit")
    alix.faire("/budgets/B1/voter")
    noa.lire("/budgets/B1")
    noa.faire("/budgets/B1/choisir", projet=["J1", "J4"])
    alix.faire("/budgets/B1/clore")
    assert "3\u202f700" in noa.lire("/budgets/B1")
    assert "Une fresque, pour 2500 euros." in noa.lire("/propositions/nouvelle?depuis=B1")
    for page in ("/petitions/nouvelle", "/consultations/nouvelle", "/budgets/nouveau"):
        alix.lire(page)
    for page in ("/petitions/T9", "/budgets/C1", "/petitions/T1/voler"):
        assert noa.demander("GET", page)[0].status == 404
    assert noa.demander("GET", "/propositions/nouvelle?depuis=B9")[0].status == 409


def test_a_coded_rule_from_the_pages(essai):
    _, (_, noa, *_) = essai
    lien = noa.faire("/propositions", titre="Prime", corps="Elle vaut 481,26 euros, et le taux 3 %.", reforme=PRIME)
    page = noa.lire(lien)
    assert "Bonification maximale" in page and "240,63" in page and "Article 1, alinéa 1" in page
    assert "ne reprend pas : 3\u00a0% (article 1, alinéa 1)" in page
    assert noa.demander("GET", f"{lien}/regle.toml")[0].status == 409
    lien = noa.faire("/propositions", titre="Prime", corps="Elle est doublée.", reforme=PRIME)
    assert "Le texte ne dit pas 481,26" in noa.lire(lien)
    assert noa.envoyer(f"{lien}/regle", reforme=PRIME)[0].status == 409


def envoyer_fichier(nav, chemin, contenu, nom="a.bin", **champs):
    marque = "----marque42"
    morceaux = [
        f'--{marque}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        for k, v in ({"jeton": nav.jeton} | champs).items()
    ]
    tete = f'--{marque}\r\nContent-Disposition: form-data; name="fichier"; filename="{nom}"\r\nContent-Type: text/html\r\n\r\n'
    corps = b"".join(morceaux) + tete.encode() + contenu + f"\r\n--{marque}--\r\n".encode()
    c = http.client.HTTPConnection("127.0.0.1", nav.port, timeout=10)
    entetes = {
        "Origin": f"http://localhost:{nav.port}",
        "Host": f"localhost:{nav.port}",
        "Content-Type": f"multipart/form-data; boundary={marque}",
    }
    c.request("POST", chemin, corps, entetes | ({"Cookie": nav.biscuit} if nav.biscuit else {}))
    r = c.getresponse()
    return r, r.read().decode()


def test_a_file_goes_in_and_out_unchanged(essai):
    g, (alix, noa, *_) = essai
    alix.lire("/documents")
    contenu = b"\r\n--faux\r\n\x00\xff<script>alert(1)</script>" + b"x" * 1_000_000 + b"\r\n"
    r, _ = envoyer_fichier(alix, "/documents", contenu, "é\u202f<b>.html", titre="Une <b>page", serie="courant", depart="")
    lien = r.getheader("Location")
    assert r.status == 303 and "Une &lt;b&gt;page" in noa.lire(lien)
    c = http.client.HTTPConnection("127.0.0.1", noa.port, timeout=10)
    c.request("GET", f"{lien}/fichier", headers={"Host": f"localhost:{noa.port}", "Cookie": noa.biscuit})
    r = c.getresponse()
    assert r.read() == contenu and r.getheader("Content-Type") == "application/octet-stream"
    assert r.getheader("Content-Disposition") == "attachment; filename*=UTF-8''%C3%A9%3Cb%3E.html"
    assert "identique" in envoyer_fichier(noa, "/documents/verifier", contenu)[1]
    assert "n'est aucun" in envoyer_fichier(noa, "/documents/verifier", contenu[:-1])[1]
    assert "evenement" in noa.lire(f"{lien}/preuve.json")
    assert envoyer_fichier(noa, "/documents", b"x", titre="x", serie="courant")[0].status == 409
    assert alix.envoyer(f"{lien}/eliminer")[0].status == 409
    alix.faire(f"{lien}/geler", motif="Litige")
    assert "Litige" in noa.lire(lien) and g.etat.documents["D2"].gel


def test_only_people_signed_in_send_large_files(essai):
    _, (_, noa, *_) = essai
    noa.lire("/documents")
    inconnu = Navigateur(noa.port)
    assert inconnu.demander("POST", "/documents", {}, Content_Length="1000000")[0].status == 413
    assert noa.demander("POST", "/propositions", {}, Content_Length="1000000")[0].status == 413
    assert noa.demander("POST", "/documents", {}, Content_Length="30000000")[0].status == 413


def test_the_search_page(essai):
    _, (_, noa, *_) = essai
    page = noa.lire("/recherche?q=four+partage")
    assert "<b>four</b> partagé" in page and "Compte rendu" in page
    assert 'value="&quot;&gt;&lt;b&gt;"' in noa.lire("/recherche?q=%22%3E%3Cb%3E")
