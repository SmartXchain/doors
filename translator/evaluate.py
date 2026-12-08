"""Run a translated rule against test values, safely.

The code is parsed with ast and walked node by node; only constants,
comparisons, boolean logic, arithmetic and the vocabulary's inputs are
understood. Nothing is ever passed to eval or exec.
"""
from __future__ import annotations

import ast
import operator
import typing
from typing import Literal

from pydantic import BaseModel

from translator.vocabulary import _MODELS, BARE_NAMES, FUNCTIONS


class InputSpec(BaseModel):
    key: str
    kind: Literal["number", "text", "bool"]


class TestResult(BaseModel):
    __test__ = False  # not a test case (keeps test collectors from picking it up)
    outcome: Literal["pass", "fail", "error"]
    detail: str


class _Error(Exception):
    pass


_COMPARE = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
            ast.Gt: operator.gt, ast.GtE: operator.ge,
            ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b}
_ARITH = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _parse_rule(code: str) -> dict[str, ast.AST] | None:
    try:
        call = ast.parse(code, mode="eval").body
    except SyntaxError:
        return None
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "rule"):
        return None
    kwargs = {k.arg: k.value for k in call.keywords if k.arg}
    return kwargs if "fail_if" in kwargs else None


def is_runnable(code: str) -> bool:
    return _parse_rule(code) is not None


def _dotted(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else None
    return None


def _field_kind(dotted: str) -> str:
    if dotted in BARE_NAMES:
        return "bool"
    prefix, _, field = dotted.partition(".")
    model = _MODELS.get(prefix)
    if model is None or field not in model.model_fields:
        return "text"
    annotation = model.model_fields[field].annotation
    args = typing.get_args(annotation) or (annotation,)
    return "number" if any(a in (float, int) for a in args) else "text"


def _input_of(node: ast.AST) -> InputSpec | None:
    if isinstance(node, ast.Subscript) and _dotted(node.value):
        return InputSpec(key=ast.unparse(node), kind="number")
    if isinstance(node, ast.Call) and _dotted(node.func) in FUNCTIONS:
        return InputSpec(key=ast.unparse(node), kind="number")
    if isinstance(node, (ast.Name, ast.Attribute)) and _dotted(node):
        return InputSpec(key=ast.unparse(node), kind=_field_kind(_dotted(node)))
    return None


def _collect(node: ast.AST, out: list[InputSpec]) -> None:
    spec = _input_of(node)
    if spec is not None:
        if all(s.key != spec.key for s in out):
            out.append(spec)
        return
    for child in ast.iter_child_nodes(node):
        _collect(child, out)


def inputs_for(code: str) -> list[InputSpec]:
    kwargs = _parse_rule(code)
    if kwargs is None:
        return []
    out: list[InputSpec] = []
    for name in ("fail_if", "unless"):
        if name in kwargs:
            _collect(kwargs[name], out)
    return out


def _convert(spec: InputSpec, raw: object) -> object:
    if spec.kind == "bool":
        return raw is True or str(raw).strip().lower() in ("on", "true", "1", "yes")
    text = "" if raw is None else str(raw).strip()
    if not text:
        raise _Error(f"Enter a value for {spec.key}")
    if spec.kind == "number":
        try:
            return float(text)
        except ValueError:
            raise _Error(f"{spec.key} must be a number (got {text!r})") from None
    return text


def _eval(node: ast.AST, values: dict[str, object]) -> object:
    spec = _input_of(node)
    if spec is not None:
        return values[spec.key]
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_eval(e, values) for e in node.elts]
    if isinstance(node, ast.BoolOp):
        results = [bool(_eval(v, values)) for v in node.values]
        return all(results) if isinstance(node.op, ast.And) else any(results)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.Not, ast.USub)):
        v = _eval(node.operand, values)
        if isinstance(node.op, ast.Not):
            return not v
        if not isinstance(v, (int, float)):
            raise _Error("cannot negate text")
        return -v
    if isinstance(node, ast.BinOp) and type(node.op) in _ARITH:
        a, b = _eval(node.left, values), _eval(node.right, values)
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (a, b)):
            raise _Error("arithmetic needs numbers")
        try:
            return _ARITH[type(node.op)](a, b)
        except ZeroDivisionError:
            raise _Error("division by zero") from None
    if isinstance(node, ast.Compare) and all(type(op) in _COMPARE for op in node.ops):
        left = _eval(node.left, values)
        for op, comp in zip(node.ops, node.comparators):
            right = _eval(comp, values)
            numeric = [isinstance(x, (int, float)) and not isinstance(x, bool) for x in (left, right)]
            if not isinstance(op, (ast.In, ast.NotIn)) and numeric[0] != numeric[1]:
                raise _Error("cannot compare text with a number")
            if not _COMPARE[type(op)](left, right):
                return False
            left = right
        return True
    raise _Error(f"{type(node).__name__} is not allowed in a test")


def evaluate(code: str, values: dict[str, object]) -> TestResult:
    kwargs = _parse_rule(code)
    if kwargs is None:
        return TestResult(outcome="error", detail="This code is not a runnable rule(...)")
    try:
        converted = {s.key: _convert(s, values.get(s.key)) for s in inputs_for(code)}
        fail_if = bool(_eval(kwargs["fail_if"], converted))
        unless = bool(_eval(kwargs["unless"], converted)) if "unless" in kwargs else False
    except _Error as exc:
        return TestResult(outcome="error", detail=str(exc))
    except TypeError as exc:
        return TestResult(outcome="error", detail=f"these values cannot be compared this way ({exc})")
    condition = ast.unparse(kwargs["fail_if"])
    if fail_if and not unless:
        return TestResult(outcome="fail", detail=f"fail_if is true: {condition}")
    if fail_if and unless:
        return TestResult(outcome="pass", detail=f"fail_if is true ({condition}) but unless is true: "
                                                 f"{ast.unparse(kwargs['unless'])}")
    return TestResult(outcome="pass", detail=f"fail_if is false: {condition}")
