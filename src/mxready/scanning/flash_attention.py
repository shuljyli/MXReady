from __future__ import annotations

import ast
from collections.abc import Iterator

_PACKAGE = "flash_attn"
_MODULES = {_PACKAGE, f"{_PACKAGE}.flash_attn_interface"}
_STANDARD_FUNCTION = "flash_attn_func"
_SPECIALIZED_FUNCTIONS = {
    "flash_attn_qkvpacked_func",
    "flash_attn_kvpacked_func",
    "flash_attn_varlen_func",
    "flash_attn_varlen_qkvpacked_func",
    "flash_attn_varlen_kvpacked_func",
    "flash_attn_with_kvcache",
}
_STANDARD_PARAMETERS = ("q", "k", "v", "dropout_p", "softmax_scale", "causal")
_DISABLED_OPTIONS = {
    "alibi_slopes": None,
    "softcap": 0,
    "deterministic": False,
    "return_attn_probs": False,
}


def flash_attention_calls(tree: ast.Module) -> Iterator[tuple[str, int]]:
    """Locate calls bound to unambiguous absolute FlashAttention imports."""
    bindings = _flash_imports(tree)
    if not bindings:
        return
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        module, _, function = _qualified_name(node.func, bindings).rpartition(".")
        if module not in _MODULES:
            continue
        if function == _STANDARD_FUNCTION and _has_standard_arguments(node):
            yield "calls_flash_attention_standard", node.lineno
        elif function == _STANDARD_FUNCTION or function in _SPECIALIZED_FUNCTIONS:
            yield "calls_flash_attention_review", node.lineno


def _flash_imports(tree: ast.Module) -> dict[str, str]:
    bindings = {
        local: qualified
        for node in tree.body
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for local, qualified in _import_names(node)
        if qualified == _PACKAGE or qualified.startswith(f"{_PACKAGE}.")
    }
    if not bindings:
        return {}

    # Any conflicting binding, including a nested parameter, makes the name
    # ambiguous for this lightweight analysis. Leave it to manual review.
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for local, qualified in _import_names(node):
                if local == "*":
                    return {}
                if local in bindings and bindings[local] != qualified:
                    bindings.pop(local)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bindings.pop(node.id, None)
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del)):
            receiver = node.value
            while isinstance(receiver, ast.Attribute):
                receiver = receiver.value
            if isinstance(receiver, ast.Name):
                bindings.pop(receiver.id, None)
        elif isinstance(node, ast.arg):
            bindings.pop(node.arg, None)
        elif isinstance(
            node,
            (
                ast.FunctionDef,
                ast.AsyncFunctionDef,
                ast.ClassDef,
                ast.ExceptHandler,
                ast.MatchAs,
                ast.MatchStar,
            ),
        ):
            if node.name is not None:
                bindings.pop(node.name, None)
        elif isinstance(node, ast.MatchMapping) and node.rest is not None:
            bindings.pop(node.rest, None)
    return bindings


def _import_names(node: ast.Import | ast.ImportFrom) -> Iterator[tuple[str, str]]:
    if isinstance(node, ast.Import):
        for alias in node.names:
            root = alias.name.split(".", 1)[0]
            yield alias.asname or root, alias.name if alias.asname else root
    else:
        module = f"{'.' * node.level}{node.module or ''}"
        for alias in node.names:
            yield alias.asname or alias.name, f"{module}.{alias.name}"


def _qualified_name(expression: ast.expr, bindings: dict[str, str]) -> str:
    attributes = []
    while isinstance(expression, ast.Attribute):
        attributes.append(expression.attr)
        expression = expression.value
    if isinstance(expression, ast.Name) and expression.id in bindings:
        return ".".join([bindings[expression.id], *reversed(attributes)])
    return ""


def _has_standard_arguments(call: ast.Call) -> bool:
    if len(call.args) > len(_STANDARD_PARAMETERS) or any(
        isinstance(arg, ast.Starred) for arg in call.args
    ):
        return False
    parameters = set(_STANDARD_PARAMETERS[: len(call.args)])
    for keyword in call.keywords:
        name = keyword.arg
        if name is None or name in parameters:
            return False
        if name not in _STANDARD_PARAMETERS and not _is_disabled_option(name, keyword.value):
            return False
        parameters.add(name)
    return {"q", "k", "v"} <= parameters


def _is_disabled_option(name: str, value: ast.expr) -> bool:
    if name in _DISABLED_OPTIONS and isinstance(value, ast.Constant):
        return value.value == _DISABLED_OPTIONS[name]
    return (
        name == "window_size"
        and isinstance(value, ast.Tuple)
        and len(value.elts) == 2
        and all(
            isinstance(item, ast.UnaryOp)
            and isinstance(item.op, ast.USub)
            and isinstance(item.operand, ast.Constant)
            and item.operand.value == 1
            for item in value.elts
        )
    )
