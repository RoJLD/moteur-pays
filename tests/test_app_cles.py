import hashlib
import json

import pytest

from app.cles import (
    ENTETE_P256,
    CleRefusee,
    G,
    N,
    _fois,
    b64,
    lire_cle,
    signature_valable,
    verifier_connexion,
    verifier_creation,
)

SITE = ("http://localhost:8000", "localhost")


def der(r, s):
    def entier(x):
        o = x.to_bytes(x.bit_length() // 8 + 1)
        return b"\x02" + bytes([len(o)]) + o

    corps = entier(r) + entier(s)
    return b"\x30" + bytes([len(corps)]) + corps


class Appareil:
    """A device with a key, for tests only: the nonce is not random."""

    def __init__(self, secret=0xC9AFA9D845BA75166B5C215767B1D6934E50C3DB36E89B127B8A622B120F6721):
        self.secret, self.identifiant = secret, hashlib.sha256(str(secret).encode()).digest()
        x, y = _fois(secret, G)
        self.spki, self.compteur = ENTETE_P256 + x.to_bytes(32) + y.to_bytes(32), 0

    def signer(self, message):
        e = int.from_bytes(hashlib.sha256(message).digest())
        k = int.from_bytes(hashlib.sha256(message + b"k").digest()) % N
        r = _fois(k, G)[0] % N
        return der(r, pow(k, -1, N) * (e + r * self.secret) % N)

    def _client(self, genre, defi, origine):
        return json.dumps({"type": genre, "challenge": defi, "origin": origine, "crossOrigin": False}).encode()

    def _donnees(self, domaine, drapeaux):
        self.compteur += 1
        return hashlib.sha256(domaine.encode()).digest() + bytes([drapeaux]) + self.compteur.to_bytes(4)

    def creer(self, defi, origine=SITE[0], domaine=SITE[1], drapeaux=0x45):
        donnees = self._donnees(domaine, drapeaux) + bytes(16) + (32).to_bytes(2) + self.identifiant + b"cose"
        return self._client("webauthn.create", defi, origine), donnees, self.spki

    def connecter(self, defi, origine=SITE[0], domaine=SITE[1], drapeaux=0x05):
        client, donnees = self._client("webauthn.get", defi, origine), self._donnees(domaine, drapeaux)
        return client, donnees, self.signer(donnees + hashlib.sha256(client).digest())


def test_the_published_example_of_rfc_6979():
    a = Appareil()
    assert a.spki.endswith(bytes.fromhex("7903FE1008B8BC99A41AE9E95628BC64F2F1B20C2D7E9F5177A3C294D4462299"))
    r = 0xEFD48B2AACB6A8FD1140DD9CD45E81D69D2C877B56AAF991C34D0EA84EAF3716
    s = 0xF7CB1C942D657C41D436C7A1B6E29F65F3E900DBB9AFF4064DC4AB2F843ACDA8
    assert signature_valable(a.spki, der(r, s), b"sample")
    assert not signature_valable(a.spki, der(r, s), b"Sample")
    assert not signature_valable(Appareil(5).spki, der(r, s), b"sample")
    assert not signature_valable(a.spki, der(0, s), b"sample")


def test_creating_then_signing_in():
    a = Appareil()
    identifiant, compteur = verifier_creation(*a.creer("defi"), "defi", *SITE)
    assert identifiant == b64(a.identifiant)
    client, donnees, signature = a.connecter("autre")
    assert verifier_connexion(client, donnees, signature, a.spki, compteur, "autre", *SITE) == 2
    with pytest.raises(CleRefusee, match="copiée"):
        verifier_connexion(client, donnees, signature, a.spki, 2, "autre", *SITE)


@pytest.mark.parametrize(
    ("options", "raison"),
    [
        ({"defi": "vieux"}, "défi"),
        ({"origine": "http://ailleurs.example"}, "autre page"),
        ({"domaine": "ailleurs.example"}, "autre site"),
        ({"drapeaux": 0x01}, "vérifié"),
    ],
)
def test_a_reply_meant_for_something_else_is_refused(options, raison):
    a = Appareil()
    for faire, verifier in ((a.creer, "creation"), (a.connecter, "connexion")):
        drapeaux = {"drapeaux": options["drapeaux"] | (0x40 if verifier == "creation" else 0)} if "drapeaux" in options else {}
        reponse = faire(**{"defi": "defi"} | options | drapeaux)
        with pytest.raises(CleRefusee, match=raison):
            if verifier == "creation":
                verifier_creation(*reponse, "defi", *SITE)
            else:
                verifier_connexion(*reponse, a.spki, 0, "defi", *SITE)


def test_malformed_keys_are_refused():
    a = Appareil()
    for spki in (b"", b"\x30", a.spki[:-1], a.spki[:-1] + bytes([a.spki[-1] ^ 1]), b"\x30\x84\xff\xff\xff\xff"):
        with pytest.raises(CleRefusee):
            lire_cle(spki)


# A key made once by openssl, and its signature of "hello"
CLE_RSA = bytes.fromhex(
    "30820122300d06092a864886f70d01010105000382010f003082010a0282010100e236e7606338dd28f2f207bec65d82cc09e128ee5d16"
    "e574261aefdc28d95f372b1e4fe837b9f0210cc70f3c0184f6d43bb2c1f6973ff15fae5b22748f2c7b6fee3455bcc6bafb788549f8ecbb"
    "827c676a9579b66144228183d3bfb78239921286b5b3c7bc359f1569849988ef56d20b833c9126b3db68f7c09f8ff1a6db6c0a150e9156"
    "f6e4876ee3eae8cd73c9ba281c30d34ad004467ac9d89ad36edbcfb12ab6d4988894573ef8ff597ae9a78ee2ca22120450088e55881037"
    "eff4e6ca5aaa8dc7a42b75b38e31587b78c8650cd51c5a9a699ec8229dbca0ab1b329afbb330896bb6900a3525e03b6f43584f3d382092"
    "e23ca224e9cac43d2c011e2e76970203010001"
)
SIGNATURE_RSA = bytes.fromhex(
    "6de9a488592802e8205a0cf56c9dd1ac73debe50d4822c3bfbc05ee98db1249dbfb9319d4aa3d8368351a8419bb671b3ab7a2d9b8245bb"
    "dfd31f730eaa7395e096e1beebea7cd95a7c3cfee5fbc567663b45d6c4d36429838064b1b2f7331b918c3f47b745a844789c63d9192d9e"
    "75441dc94d0cb1a67a496d3465bd86a3e46223466ec1b52f2745dc50247e97726120958af49ad4a60f7e537c3d9fbbfcc3b81ad052018c"
    "b91fa553c7ca1f72006ebaf132defd46233445dd14615280523b50fdc7bfd37cab0930a7067782b98883fa597820ec43bb40d98cc2b125"
    "f243bdde58f2a034b95053d937d624836ff62191b6650189ec4e7bd51d7995996d2bce61"
)


def test_a_windows_key():
    assert lire_cle(CLE_RSA)[0] == "RS256"
    assert signature_valable(CLE_RSA, SIGNATURE_RSA, b"hello")
    assert not signature_valable(CLE_RSA, SIGNATURE_RSA, b"hellO")
    assert not signature_valable(CLE_RSA, SIGNATURE_RSA[:-1], b"hello")
