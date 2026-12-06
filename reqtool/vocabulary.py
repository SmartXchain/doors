"""Draft vocabulary: the fields a code translation may refer to.

Shared by every customer specification. It describes parts, materials,
plating and assemblies, not any one document. Review and extend it; the
drawing checker project will finalize it.
"""
from __future__ import annotations

import ast
from typing import Optional

from pydantic import BaseModel


class Part(BaseModel):
    type: str = ""
    date_code_age_years: Optional[float] = None
    applied_stress: Optional[float] = None
    rated_stress: Optional[float] = None


class Material(BaseModel):
    name: str = ""
    pct: dict[str, float] = {}


class Plating(BaseModel):
    metal: str = ""
    spec: str = ""
    supplementary_type: str = ""
    thickness_uin: Optional[float] = None


class Assembly(BaseModel):
    category: str = ""


_MODELS = {"part": Part, "material": Material, "plating": Plating, "assembly": Assembly}
BARE_NAMES = frozenset({"government_approval"})
FIELDS: frozenset[str] = frozenset(
    {f"{prefix}.{field}" for prefix, model in _MODELS.items() for field in model.model_fields}
) | BARE_NAMES
FUNCTIONS: frozenset[str] = frozenset({"table"})
ELEMENT_ALIASES: dict[str, str] = {
    "pb": "lead", "sn": "tin", "zn": "zinc", "cd": "cadmium", "ag": "silver", "au": "gold",
}

# Element names a percentage rule may name (after ELEMENT_ALIASES).
ELEMENTS: frozenset[str] = frozenset({
    "lead", "tin", "zinc", "cadmium", "silver", "gold", "copper", "nickel", "aluminum", "aluminium",
    "magnesium", "mercury", "chromium", "beryllium", "titanium", "iron", "bismuth", "antimony",
    "indium", "palladium", "platinum", "cobalt", "manganese", "molybdenum", "tungsten", "carbon",
    "silicon", "phosphorus", "sulfur", "selenium", "tellurium", "lithium", "arsenic",
})
NAMED_SETS: dict[str, frozenset[str]] = {"elements": ELEMENTS}

_ALLOWED_NODES = (
    ast.Expression, ast.Constant, ast.List, ast.Tuple, ast.Load, ast.BoolOp, ast.And, ast.Or,
    ast.UnaryOp, ast.Not, ast.USub, ast.Compare, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt,
    ast.GtE, ast.In, ast.NotIn, ast.BinOp, ast.Mult, ast.Add, ast.Sub, ast.Div, ast.Subscript,
)


def _dotted(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def check_expression(expr: str) -> list[str]:
    """Return problems with one translation expression; empty list means OK.

    The expression is parsed, never executed.
    """
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        return [f"syntax error in {expr!r}: {exc.msg}"]
    errors: list[str] = []

    def visit(node: ast.AST) -> None:
        if isinstance(node, ast.Call):
            name = _dotted(node.func)
            if name not in FUNCTIONS or node.keywords:
                errors.append(f"call to {name or '?'!s} is not allowed")
                return
            for arg in node.args:
                visit(arg)
            return
        if isinstance(node, (ast.Name, ast.Attribute)):
            name = _dotted(node)
            if name not in FIELDS:
                errors.append(f"unknown field {name or ast.unparse(node)}")
            return
        if not isinstance(node, _ALLOWED_NODES):
            errors.append(f"{type(node).__name__} is not allowed")
            return
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return errors
