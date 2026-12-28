"""Ed25519 signatures (RFC 8032) with the standard library alone, so that an institution can prove a message is its own.

Checked against the vectors of the RFC, but not hardened: how long signing takes may tell something about the key to whoever can
measure it closely. Before real use, put a reviewed library behind the same three functions.
"""

import hashlib
import os
import secrets
from pathlib import Path

P = 2**255 - 19
L = 2**252 + 27742317777372353535851937790883648493
D = -121665 * pow(121666, -1, P) % P
RACINE_DE_MOINS_UN = pow(2, (P - 1) // 4, P)
TAILLE_CLE, TAILLE_SIGNATURE = 32, 64

# A point is (X, Y, Z, T), with x = X/Z, y = Y/Z and xy = T/Z.
Point = tuple[int, int, int, int]
NEUTRE: Point = (0, 1, 1, 0)


def _somme(a: Point, b: Point) -> Point:
    e, f = (a[1] - a[0]) * (b[1] - b[0]) % P, (a[1] + a[0]) * (b[1] + b[0]) % P
    c, d = 2 * a[3] * b[3] * D % P, 2 * a[2] * b[2] % P
    g, h, i, j = f - e, d - c, d + c, f + e
    return g * h % P, i * j % P, h * i % P, g * j % P


def _fois(k: int, point: Point) -> Point:
    r = NEUTRE
    while k:
        if k & 1:
            r = _somme(r, point)
        point, k = _somme(point, point), k >> 1
    return r


def _x(y: int, signe: int) -> int | None:
    if y >= P:
        return None
    carre = (y * y - 1) * pow(D * y * y + 1, -1, P) % P
    x = pow(carre, (P + 3) // 8, P)
    if (x * x - carre) % P:
        x = x * RACINE_DE_MOINS_UN % P
    if (x * x - carre) % P or (x == 0 and signe):
        return None
    return P - x if x & 1 != signe else x


_BY = 4 * pow(5, -1, P) % P
_BX = _x(_BY, 0)
BASE: Point = (_BX, _BY, 1, _BX * _BY % P)


def _ecrire(point: Point) -> bytes:
    inverse = pow(point[2], -1, P)
    x, y = point[0] * inverse % P, point[1] * inverse % P
    return (y | (x & 1) << 255).to_bytes(32, "little")


def _lire(octets: bytes) -> Point | None:
    n = int.from_bytes(octets, "little")
    y = n & (1 << 255) - 1
    x = _x(y, n >> 255)
    return None if x is None else (x, y, 1, x * y % P)


def _egaux(a: Point, b: Point) -> bool:
    return (a[0] * b[2] - b[0] * a[2]) % P == 0 and (a[1] * b[2] - b[1] * a[2]) % P == 0


def _nombre(*morceaux: bytes) -> int:
    return int.from_bytes(hashlib.sha512(b"".join(morceaux)).digest(), "little") % L


def _secret(cle: bytes) -> tuple[int, bytes]:
    if len(cle) != TAILLE_CLE:
        raise ValueError("a private key is 32 bytes long")
    h = hashlib.sha512(cle).digest()
    return int.from_bytes(h[:32], "little") & (1 << 254) - 8 | 1 << 254, h[32:]


def publique(cle: bytes) -> bytes:
    return _ecrire(_fois(_secret(cle)[0], BASE))


def signer(cle: bytes, message: bytes) -> bytes:
    a, prefixe = _secret(cle)
    r = _nombre(prefixe, message)
    point = _ecrire(_fois(r, BASE))
    return point + ((r + _nombre(point, _ecrire(_fois(a, BASE)), message) * a) % L).to_bytes(32, "little")


def valable(cle_publique: bytes, message: bytes, signature: bytes) -> bool:
    if len(cle_publique) != TAILLE_CLE or len(signature) != TAILLE_SIGNATURE:
        return False
    a, r, s = _lire(cle_publique), _lire(signature[:32]), int.from_bytes(signature[32:], "little")
    # A key of small order would make one signature hold for many messages.
    if a is None or r is None or s >= L or _egaux(_fois(8, a), NEUTRE):
        return False
    return _egaux(_fois(s, BASE), _somme(r, _fois(_nombre(signature[:32], cle_publique, message), a)))


def nouvelle_cle() -> bytes:
    return secrets.token_bytes(TAILLE_CLE)


def ecrire_cle(chemin: Path, cle: bytes) -> None:
    """In a file only its owner can read. An existing key is never overwritten: losing it means asking the others for help."""
    with os.fdopen(os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(cle)
