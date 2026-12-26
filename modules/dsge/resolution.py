"""Solve a linear model whose agents know what comes next: A·x(t−1) + B·x(t) + C·x(t+1) + D·z(t) = 0.

The answer has the form x(t) = P·x(t−1) + k(t), where k(t) holds what is known of present and future shocks. P is found by
cyclic reduction, which doubles the horizon covered at each step. Plain lists of floats: the models here have about 25 equations.
"""

from dataclasses import dataclass

Matrice = list[list[float]]
ESSAIS = 60
PRECISION = 1e-13


class SansSolution(ValueError):
    """No path leads back to rest, or several do: the assumptions do not go together."""


def produit(a: Matrice, b: Matrice) -> Matrice:
    colonnes = range(len(b[0]))
    sortie = []
    for ligne in a:
        s = [0.0] * len(b[0])
        for x, y in zip(ligne, b, strict=True):
            if x:
                for j in colonnes:
                    s[j] += x * y[j]
        sortie.append(s)
    return sortie


def somme(a: Matrice, b: Matrice, signe: float = 1.0) -> Matrice:
    return [[x + signe * y for x, y in zip(u, v, strict=True)] for u, v in zip(a, b, strict=True)]


def resoudre(a: Matrice, b: Matrice) -> Matrice:
    """X such that a·X = b, by elimination with partial pivoting."""
    n = len(a)
    m = [[*u, *v] for u, v in zip(a, b, strict=True)]
    for i in range(n):
        p = max(range(i, n), key=lambda j: abs(m[j][i]))
        if abs(m[p][i]) < 1e-14:
            raise SansSolution("the equations do not determine every variable")
        m[i], m[p] = m[p], m[i]
        pivot = m[i][i]
        m[i] = [x / pivot for x in m[i]]
        for j in range(n):
            if j != i and (f := m[j][i]):
                m[j] = [x - f * y for x, y in zip(m[j], m[i], strict=True)]
    return [ligne[n:] for ligne in m]


def taille(a: Matrice) -> float:
    return max(sum(abs(x) for x in ligne) for ligne in a)


def rayon(a: Matrice) -> float:
    """Largest modulus of the eigenvalues, read in the growth of high powers."""
    log2, puissance = 0.0, a
    from math import log2 as lg

    for k in range(12):
        t = taille(puissance)
        if t == 0:
            return 0.0
        puissance = [[x / t for x in ligne] for ligne in puissance]
        log2 += lg(t) / 2**k
        puissance = produit(puissance, puissance)
    return 2 ** (log2 + lg(max(taille(puissance), 1e-300)) / 2**12)


@dataclass(frozen=True)
class Solution:
    p: Matrice  # how the past carries over
    m: Matrice  # B + C·P
    c: Matrice
    d: Matrice
    retour: float  # largest root of P: under 1, everything goes back to rest
    avenir: float  # largest weight of the distant future: under 1, there is one path only

    def trajectoire(self, chocs: list[list[float]], periodes: int) -> list[list[float]]:
        """`chocs`: one list per period, known from the start; the last one lasts for ever."""
        dz = lambda z: [[-sum(x * y for x, y in zip(ligne, z, strict=True))] for ligne in self.d]
        toujours = resoudre(somme(self.m, self.c), dz(chocs[-1]))
        n = max(periodes, len(chocs))
        ks, k = [], toujours
        for t in reversed(range(n)):
            if t < len(chocs) - 1:
                k = resoudre(self.m, somme(dz(chocs[t]), produit(self.c, k), -1))
            ks.append(k)
        ks.reverse()
        x, sortie = [[0.0] for _ in self.p], []
        for t in range(periodes):
            x = somme(produit(self.p, x), ks[t])
            sortie.append([v for (v,) in x])
        return sortie

    def long_terme(self, choc: list[float]) -> list[float]:
        dz = [[-sum(x * y for x, y in zip(ligne, choc, strict=True))] for ligne in self.d]
        k = resoudre(somme(self.m, self.c), dz)
        identite = [[float(i == j) for j in range(len(self.p))] for i in range(len(self.p))]
        return [v for (v,) in resoudre(somme(identite, self.p, -1), k)]


def solution(a: Matrice, b: Matrice, c: Matrice, d: Matrice) -> Solution:
    a0, a1, a2, chapeau = a, b, c, b
    for _ in range(ESSAIS):
        s0, s2 = resoudre(a1, a0), resoudre(a1, a2)
        croise = produit(a2, s0)
        chapeau = somme(chapeau, croise, -1)
        a1 = somme(somme(a1, produit(a0, s2), -1), croise, -1)
        a0 = [[-x for x in ligne] for ligne in produit(a0, s0)]
        a2 = [[-x for x in ligne] for ligne in produit(a2, s2)]
        if min(taille(a0), taille(a2)) < PRECISION:
            break
    else:
        raise SansSolution("no stable path was found")
    p = [[-x for x in ligne] for ligne in resoudre(chapeau, a)]
    m = somme(b, produit(c, p))
    retour, avenir = rayon(p), rayon(resoudre(m, c))
    if taille(somme(produit(m, p), a)) > 1e-7 or retour >= 1 or avenir >= 1:
        raise SansSolution(f"no single stable path: roots {retour:.4f} and {avenir:.4f} must both be under 1")
    return Solution(p, m, c, d, retour, avenir)
