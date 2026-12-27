"""Plane geometry for land: areas, overlaps, borders. Coordinates are metres on a map, in any projected system.

A shape is a tuple of rings, and a point is inside when it is inside an odd number of them, so holes need nothing special.
"""

from collections.abc import Iterable, Sequence
from itertools import pairwise
from math import dist, hypot

Point = tuple[float, float]
Segment = tuple[Point, Point]
Forme = tuple[tuple[Point, ...], ...]

JEU = 0.01  # metres: two borders closer than this are one


def lire_forme(anneaux: Iterable[Iterable[Sequence[float]]], ou: str) -> Forme:
    forme = tuple(tuple((float(x), float(y)) for x, y in anneau) for anneau in anneaux)
    forme = tuple(a[:-1] if len(a) > 1 and a[0] == a[-1] else a for a in forme)
    if not forme or any(len(set(a)) < 3 for a in forme):
        raise ValueError(f"{ou}: a contour needs at least three points")
    for anneau in forme:
        cotes = list(_cotes_anneau(anneau))
        for i, s in enumerate(cotes):
            voisins = {i, (i + 1) % len(cotes), i - 1 if i else len(cotes) - 1}
            if any(_croisement(s, t) for j, t in enumerate(cotes) if j not in voisins):
                raise ValueError(f"{ou}: the contour crosses itself")
    if aire(forme) <= 0:
        raise ValueError(f"{ou}: the contour encloses nothing")
    return forme


def _cotes_anneau(anneau: tuple[Point, ...]) -> Iterable[Segment]:
    return pairwise((*anneau, anneau[0]))


def cotes(forme: Forme) -> list[Segment]:
    return [s for anneau in forme for s in _cotes_anneau(anneau)]


def _croisement(s: Segment, t: Segment) -> Point | None:
    """The point where two segments cross or touch; None when they are parallel."""
    (ax, ay), (bx, by) = s
    (cx, cy), (dx, dy) = t
    ux, uy, vx, vy = bx - ax, by - ay, dx - cx, dy - cy
    det = ux * vy - uy * vx
    if abs(det) < 1e-12:
        return None
    p = ((cx - ax) * vy - (cy - ay) * vx) / det
    q = ((cx - ax) * uy - (cy - ay) * ux) / det
    return (ax + p * ux, ay + p * uy) if -1e-9 <= p <= 1 + 1e-9 and -1e-9 <= q <= 1 + 1e-9 else None


def _coupe(forme: Forme, x: float) -> list[tuple[float, float]]:
    """The stretches of the vertical line at `x` that are inside. `x` is never a vertex."""
    ys = sorted(ay + (x - ax) * (by - ay) / (bx - ax) for (ax, ay), (bx, by) in cotes(forme) if (ax < x) != (bx < x))
    return list(zip(ys[::2], ys[1::2], strict=True))


def aire_commune(a: Forme, b: Forme) -> float:
    """The area that two shapes share. Exact: between two vertices or crossings, the shared width changes in a straight line."""
    if separees(a, b):
        return 0.0
    ca, cb = cotes(a), cotes(b)
    xs = {p[0] for s in (*ca, *cb) for p in s}
    toutes = [*ca, *cb]
    xs |= {p[0] for i, s in enumerate(toutes) for t in toutes[i + 1 :] if (p := _croisement(s, t))}
    total = 0.0
    for gauche, droite in pairwise(sorted(xs)):
        if droite - gauche < 1e-9:
            continue
        milieu = (gauche + droite) / 2
        coupe_b = _coupe(b, milieu)
        largeur = sum(max(0.0, min(h, k) - max(l, m)) for l, h in _coupe(a, milieu) for m, k in coupe_b)
        total += largeur * (droite - gauche)
    return total


def aire(forme: Forme) -> float:
    return aire_commune(forme, forme)


def _boite(forme: Forme) -> tuple[float, float, float, float]:
    xs, ys = zip(*(p for anneau in forme for p in anneau), strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def separees(a: Forme, b: Forme) -> bool:
    """True when the boxes around two shapes do not meet: a cheap way to skip most pairs."""
    (g, i, d, s), (g2, i2, d2, s2) = _boite(a), _boite(b)
    return d < g2 or d2 < g or s < i2 or s2 < i


def contient(forme: Forme, point: Point) -> bool:
    x, y = point
    dedans = False
    for (ax, ay), (bx, by) in cotes(forme):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            dedans = not dedans
    return dedans


def _distance_point(p: Point, s: Segment) -> float:
    (ax, ay), (bx, by) = s
    ux, uy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((p[0] - ax) * ux + (p[1] - ay) * uy) / (ux * ux + uy * uy)))
    return dist(p, (ax + t * ux, ay + t * uy))


def distance(a: Iterable[Segment], b: Iterable[Segment]) -> float | None:
    """The shortest distance between two sets of lines; None when one is empty."""
    b = list(b)
    mesures = [
        0.0 if _croisement(s, t) else min(*(_distance_point(p, t) for p in s), *(_distance_point(p, s) for p in t))
        for s in a
        for t in b
    ]
    return min(mesures, default=None)


def bords(terrain: Sequence[Forme], voisins: Sequence[Forme]) -> tuple[list[Segment], list[Segment]]:
    """The outer border of adjoining plots: what touches a neighbouring plot, and what touches none.

    Lines between two plots of the same land are left out. Each side is cut wherever another plot starts or ends.
    """
    mitoyens, libres = [], []
    points = [p for f in (*terrain, *voisins) for anneau in f for p in anneau]
    for forme in terrain:
        for a, b in cotes(forme):
            longueur = dist(a, b)
            ux, uy = (b[0] - a[0]) / longueur, (b[1] - a[1]) / longueur
            coupes = {0.0, longueur}
            for p in points:
                t = (p[0] - a[0]) * ux + (p[1] - a[1]) * uy
                if JEU < t < longueur - JEU and hypot(p[0] - a[0] - t * ux, p[1] - a[1] - t * uy) < JEU:
                    coupes.add(t)
            for debut, fin in pairwise(sorted(coupes)):
                m = (debut + fin) / 2
                x, y = a[0] + m * ux, a[1] + m * uy
                # Just beyond the line, on each side of it.
                autour = [(x - s * 2 * JEU * uy, y + s * 2 * JEU * ux) for s in (1, -1)]
                dehors = [p for p in autour if not any(contient(f, p) for f in terrain)]
                if not dehors:
                    continue
                segment = ((a[0] + debut * ux, a[1] + debut * uy), (a[0] + fin * ux, a[1] + fin * uy))
                (mitoyens if any(contient(f, p) for f in voisins for p in dehors) else libres).append(segment)
    return mitoyens, libres
