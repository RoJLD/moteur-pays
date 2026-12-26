"""The small language that rules are written in: arithmetic, comparisons, conditions, and a few named functions.

A formula is read, never executed as Python: anything outside the list below is refused when the file is loaded.
"""

import ast
import operator
from collections.abc import Callable
from dataclasses import dataclass
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

OPERATIONS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
}


def _au_pas(x: float, pas: float, sens: str) -> float:
    pas_exact = Decimal(repr(pas))
    # 12 significant figures first: 0.1 * 3 must count as 0.3, not as a hair above it.
    return float((Decimal(f"{x:.12g}") / pas_exact).to_integral_value(sens) * pas_exact)


def arrondi(x: float, pas: float = 1) -> float:
    """To the nearest multiple of `pas`, halves going up, as tax law does."""
    return _au_pas(x, pas, ROUND_HALF_UP)


def tronque(x: float, pas: float = 1) -> float:
    """To the multiple of `pas` just below."""
    return _au_pas(x, pas, ROUND_FLOOR)


def puissance(x: float, exposant: float) -> float:
    """For the few scales written with an exponent. Kept small and positive, so that a formula cannot run away."""
    if x < 0 or not 0 <= exposant <= 10:
        raise ValueError(f"puissance({x}, {exposant}): needs a positive number and an exponent from 0 to 10")
    return x**exposant


FONCTIONS: dict[str, Callable] = {
    "min": min,
    "max": max,
    "abs": abs,
    "arrondi": arrondi,
    "tronque": tronque,
    "puissance": puissance,
}
# Their first argument is a name, not a value: a scale, or something each member of the group has.
SPECIALES = {"bareme": 2, "somme": 1, "compte": 1, "nombre": 0}


@dataclass(frozen=True)
class Formule:
    texte: str
    arbre: ast.expr

    @property
    def noms(self) -> set[str]:
        """Every name read directly, those given to `bareme`, `somme` and `compte` left out."""
        return {n.id for n in self._lus() if isinstance(n, ast.Name)}

    @property
    def appels(self) -> set[tuple[str, str]]:
        """(function, name) for each special call that takes a name."""
        return {
            (n.func.id, n.args[0].id)
            for n in ast.walk(self.arbre)
            if isinstance(n, ast.Call) and n.func.id in SPECIALES and n.args
        }

    @property
    def groupes(self) -> set[tuple[str, str]]:
        """(entity, name) for each value read on the group one belongs to, written `foyer.revenu`."""
        return {(n.value.id, n.attr) for n in ast.walk(self.arbre) if isinstance(n, ast.Attribute)}

    def _lus(self):
        ecartes = set()
        for n in ast.walk(self.arbre):
            if isinstance(n, ast.Call):
                ecartes.add(id(n.func))
                if n.func.id in SPECIALES and n.args:
                    ecartes.add(id(n.args[0]))
            elif isinstance(n, ast.Attribute):
                ecartes.add(id(n.value))
        return (n for n in ast.walk(self.arbre) if id(n) not in ecartes)

    def calculer(self, lire: Callable[[str], float], lire_groupe: Callable[[str, str], float], speciale: Callable[..., float]):
        def v(n: ast.expr):
            match n:
                case ast.Constant():
                    return n.value
                case ast.Name():
                    return lire(n.id)
                case ast.Attribute():
                    return lire_groupe(n.value.id, n.attr)
                case ast.BinOp():
                    return OPERATIONS[type(n.op)](v(n.left), v(n.right))
                case ast.UnaryOp():
                    return -v(n.operand) if isinstance(n.op, ast.USub) else not v(n.operand)
                case ast.BoolOp():
                    return (all if isinstance(n.op, ast.And) else any)(v(x) for x in n.values)
                case ast.IfExp():
                    return v(n.body) if v(n.test) else v(n.orelse)
                case ast.Compare():
                    valeurs = [v(x) for x in (n.left, *n.comparators)]
                    return all(OPERATIONS[type(o)](a, b) for o, a, b in zip(n.ops, valeurs, valeurs[1:], strict=False))
                case ast.Call():
                    if n.func.id in SPECIALES:
                        return speciale(n.func.id, *(x.id for x in n.args[:1]), *(v(x) for x in n.args[1:]))
                    return FONCTIONS[n.func.id](*(v(x) for x in n.args))
            raise AssertionError(n)

        return v(self.arbre)


def _verifier(n: ast.AST, texte: str) -> None:
    def refuser(quoi: str):
        raise ValueError(f"{quoi} not allowed in a formula: {texte}")

    match n:
        case ast.Constant():
            if type(n.value) not in (int, float, bool):
                refuser(repr(n.value))
        case ast.Name():
            pass
        case ast.Attribute():
            if not isinstance(n.value, ast.Name):
                refuser("this use of a dot")
        case ast.BinOp() | ast.UnaryOp() | ast.BoolOp() | ast.IfExp() | ast.Compare():
            permis = (*OPERATIONS, ast.USub, ast.Not, ast.And, ast.Or)
            for o in ast.iter_child_nodes(n):
                if isinstance(o, ast.operator | ast.unaryop | ast.boolop | ast.cmpop):
                    if not isinstance(o, permis):
                        refuser(type(o).__name__)
                else:
                    _verifier(o, texte)
        case ast.Call():
            if not isinstance(n.func, ast.Name) or n.func.id not in {**FONCTIONS, **SPECIALES} or n.keywords:
                refuser("this function")
            if n.func.id in SPECIALES:
                if len(n.args) != SPECIALES[n.func.id] or (n.args and not isinstance(n.args[0], ast.Name)):
                    refuser(f"this use of `{n.func.id}`")
            elif (
                not n.args
                or (n.func.id in ("arrondi", "tronque") and len(n.args) > 2)
                or (n.func.id == "puissance" and len(n.args) != 2)
            ):
                refuser(f"this use of `{n.func.id}`")
            for a in n.args:
                _verifier(a, texte)
        case _:
            refuser(type(n).__name__)


def lire_formule(texte: str) -> Formule:
    try:
        arbre = ast.parse(texte.strip(), mode="eval").body
    except SyntaxError as e:
        raise ValueError(f"formula cannot be read: {texte}") from e
    _verifier(arbre, texte)
    return Formule(texte.strip(), arbre)
