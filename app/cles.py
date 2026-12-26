"""Check a passkey, with nothing but the standard library. Only signatures are verified here: no secret is ever held.

The browser proves that it holds the private key by signing a challenge used once. The two algorithms cover the usual devices:
ES256 for most, RS256 for Windows Hello.
"""

import base64
import hashlib
import hmac
import json

P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
G = (
    0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
    0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5,
)
ENTETE_P256 = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200") + b"\x04"
OID_RSA = bytes.fromhex("300d06092a864886f70d0101010500")
SHA256_DER = bytes.fromhex("3031300d060960864801650304020105000420")
PRESENT, VERIFIE, AVEC_CLE = 0x01, 0x04, 0x40


class CleRefusee(ValueError):
    pass


def b64(donnees: bytes) -> str:
    return base64.urlsafe_b64encode(donnees).rstrip(b"=").decode()


def de_b64(texte: str) -> bytes:
    try:
        return base64.b64decode(texte + "=" * (-len(texte) % 4), altchars=b"-_", validate=True)
    except (ValueError, TypeError) as e:
        raise CleRefusee("données illisibles") from e


# --- Elliptic curve P-256


def _somme(a, b):
    if a is None or b is None:
        return a or b
    if a[0] == b[0]:
        if (a[1] + b[1]) % P == 0:
            return None
        pente = (3 * a[0] * a[0] - 3) * pow(2 * a[1], -1, P)
    else:
        pente = (b[1] - a[1]) * pow(b[0] - a[0], -1, P)
    x = (pente * pente - a[0] - b[0]) % P
    return x, (pente * (a[0] - x) - a[1]) % P


def _fois(k: int, point):
    resultat = None
    while k:
        if k & 1:
            resultat = _somme(resultat, point)
        point, k = _somme(point, point), k >> 1
    return resultat


def _ecdsa(point, signature: bytes, message: bytes) -> bool:
    (r, s), e = _entiers(signature), int.from_bytes(hashlib.sha256(message).digest())
    if not (0 < r < N and 0 < s < N):
        return False
    w = pow(s, -1, N)
    x = _somme(_fois(e * w % N, G), _fois(r * w % N, point))
    return x is not None and x[0] % N == r


# --- The little DER that keys and signatures need


def _lire(d: bytes, genre: int) -> tuple[bytes, bytes]:
    """The content of the first element, which must be of this kind, and what follows it."""
    if len(d) < 2 or d[0] != genre:
        raise CleRefusee("clé ou signature mal formée")
    taille, debut = d[1], 2
    if taille & 0x80:
        n = taille & 0x7F
        taille, debut = int.from_bytes(d[2 : 2 + n]), 2 + n
        if not 1 <= n <= 2:
            raise CleRefusee("clé ou signature mal formée")
    if len(d) < debut + taille:
        raise CleRefusee("clé ou signature mal formée")
    return d[debut : debut + taille], d[debut + taille :]


def _entiers(d: bytes) -> tuple[int, int]:
    corps, reste = _lire(d, 0x30)
    a, suite = _lire(corps, 0x02)
    b, fin = _lire(suite, 0x02)
    if reste or fin:
        raise CleRefusee("clé ou signature mal formée")
    return int.from_bytes(a, signed=True), int.from_bytes(b, signed=True)


def lire_cle(spki: bytes):
    """A public key as the browser gives it: a point of P-256, or a modulus and exponent."""
    if spki.startswith(ENTETE_P256) and len(spki) == len(ENTETE_P256) + 64:
        x, y = int.from_bytes(spki[-64:-32]), int.from_bytes(spki[-32:])
        if x >= P or y >= P or (y * y - (x * x * x - 3 * x + B)) % P:
            raise CleRefusee("ce point n'est pas sur la courbe")
        return "ES256", (x, y)
    corps, reste = _lire(spki, 0x30)
    if reste or not corps.startswith(OID_RSA):
        raise CleRefusee("type de clé non pris en charge")
    bits, fin = _lire(corps[len(OID_RSA) :], 0x03)
    if fin or bits[:1] != b"\0":
        raise CleRefusee("clé ou signature mal formée")
    n, e = _entiers(bits[1:])
    if n.bit_length() < 2048 or e < 3 or e % 2 == 0:
        raise CleRefusee("clé trop faible")
    return "RS256", (n, e)


def signature_valable(spki: bytes, signature: bytes, message: bytes) -> bool:
    genre, cle = lire_cle(spki)
    if genre == "ES256":
        return _ecdsa(cle, signature, message)
    n, e = cle
    taille = (n.bit_length() + 7) // 8
    fin = SHA256_DER + hashlib.sha256(message).digest()
    attendu = b"\0\1" + b"\xff" * (taille - 3 - len(fin)) + b"\0" + fin
    return len(signature) == taille and pow(int.from_bytes(signature), e, n) == int.from_bytes(attendu)


# --- What the browser sends


def _verifier_client(brut: bytes, genre: str, defi: str, origine: str) -> None:
    try:
        client = json.loads(brut)
    except ValueError as e:
        raise CleRefusee("réponse illisible") from e
    if not isinstance(client, dict) or client.get("type") != genre or client.get("origin") != origine:
        raise CleRefusee("cette réponse vient d'une autre page")
    if client.get("crossOrigin") or not hmac.compare_digest(str(client.get("challenge")).encode(), defi.encode()):
        raise CleRefusee("ce défi n'est pas le bon")


def _verifier_appareil(donnees: bytes, domaine: str) -> int:
    if len(donnees) < 37 or donnees[:32] != hashlib.sha256(domaine.encode()).digest():
        raise CleRefusee("cette clé est celle d'un autre site")
    if donnees[32] & (PRESENT | VERIFIE) != PRESENT | VERIFIE:
        raise CleRefusee("l'appareil n'a pas vérifié qui l'utilise")
    return int.from_bytes(donnees[33:37])


def verifier_creation(client: bytes, donnees: bytes, spki: bytes, defi: str, origine: str, domaine: str) -> tuple[str, int]:
    """Accept a new key. Return its identifier and its counter."""
    _verifier_client(client, "webauthn.create", defi, origine)
    compteur = _verifier_appareil(donnees, domaine)
    lire_cle(spki)
    taille = int.from_bytes(donnees[53:55])
    if not donnees[32] & AVEC_CLE or not 16 <= taille <= 1023 or len(donnees) < 55 + taille:
        raise CleRefusee("clé absente de la réponse")
    return b64(donnees[55 : 55 + taille]), compteur


def verifier_connexion(
    client: bytes, donnees: bytes, signature: bytes, spki: bytes, compteur: int, defi: str, origine: str, domaine: str
) -> int:
    """Check a sign-in and return the new counter. One that goes backwards betrays a copied key."""
    _verifier_client(client, "webauthn.get", defi, origine)
    nouveau = _verifier_appareil(donnees, domaine)
    if not signature_valable(spki, signature, donnees + hashlib.sha256(client).digest()):
        raise CleRefusee("signature fausse")
    if (nouveau or compteur) and nouveau <= compteur:
        raise CleRefusee("cette clé semble avoir été copiée")
    return nouveau
