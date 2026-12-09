from __future__ import annotations

import ast
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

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
    """Locate FlashAttention calls using the imports visible in each lexical scope."""
    visitor = _ScopeVisitor()
    visitor.visit(tree)
    for scope in visitor.scopes:
        scope.invalidate_external_writes()
    member_writes: dict[tuple[str, ...], list[_MemberWrite]] = defaultdict(list)
    for scope in visitor.scopes:
        for member, write in scope.module_member_writes():
            member_writes[member].append(write)
    for scope in visitor.scopes:
        for call in scope.calls:
            binding = scope.resolve(call.func, (call.lineno, call.col_offset), member_writes)
            if binding is None:
                continue
            functions, certain = binding
            if certain and functions == {_STANDARD_FUNCTION} and _has_standard_arguments(call):
                yield "calls_flash_attention_standard", call.lineno
            elif _STANDARD_FUNCTION in functions or _SPECIALIZED_FUNCTIONS & functions:
                yield "calls_flash_attention_review", call.lineno


@dataclass(frozen=True)
class _Import:
    qualified: str
    position: tuple[int, int]
    conditional: bool


@dataclass(frozen=True)
class _MemberWrite:
    scope: _Scope
    position: tuple[int, int]
    conditional: bool


@dataclass
class _Scope:
    parent: _Scope | None = None
    class_body: bool = False
    comprehension: bool = False
    deferred: bool = False
    imports: dict[str, list[_Import]] = field(default_factory=dict)
    shadowed: set[str] = field(default_factory=set)
    conditional_writes: set[str] = field(default_factory=set)
    external_names: set[str] = field(default_factory=set)
    attribute_writes: list[tuple[ast.Attribute, _MemberWrite]] = field(default_factory=list)
    calls: list[ast.Call] = field(default_factory=list)
    wildcard: bool = False

    def binds(self, name: str) -> bool:
        return name in self.imports or name in self.shadowed or name in self.conditional_writes

    def invalidate_external_writes(self) -> None:
        # Explicit global/nonlocal writes can change the binding seen by other
        # functions. Without an execution order, suppress that alias there too.
        for name in self.external_names:
            if not self.binds(name):
                continue
            outer = self.parent
            while outer is not None:
                if outer.binds(name):
                    outer.shadowed.add(name)
                outer = outer.parent

    def module_member_writes(self) -> Iterator[tuple[tuple[str, ...], _MemberWrite]]:
        for target, write in self.attribute_writes:
            root, attributes = _attribute_chain(target)
            if not isinstance(root, ast.Name):
                continue
            name = root.id
            owner: _Scope | None = self
            while owner is not None and (name in owner.external_names or not owner.binds(name)):
                owner = owner.parent
            if owner is None:
                continue
            for binding in owner.imports.get(name, []):
                if binding.qualified in _MODULES:
                    member = (*binding.qualified.split("."), *attributes)
                    yield member, write

    def resolve(
        self,
        expression: ast.expr,
        position: tuple[int, int],
        member_writes: dict[tuple[str, ...], list[_MemberWrite]],
    ) -> tuple[set[str], bool] | None:
        root, attributes = _attribute_chain(expression)
        if not isinstance(root, ast.Name):
            return None
        name = root.id
        scope: _Scope | None = self
        deferred = False
        while scope is not None:
            if scope.wildcard or name in scope.shadowed or name in scope.external_names:
                return None
            if scope.binds(name):
                options = scope.imports.get(name, [])
                earlier = [binding for binding in options if binding.position < position]
                functions = set()
                members_certain = True
                for binding in options if deferred else earlier:
                    member = (*binding.qualified.split("."), *attributes)
                    if ".".join(member[:-1]) not in _MODULES:
                        continue
                    possible, certain = self.member_binding(
                        member, member_writes, scope, binding, position
                    )
                    if possible:
                        functions.add(member[-1])
                        members_certain &= certain
                certain = (
                    members_certain
                    and name not in scope.conditional_writes
                    and len({binding.qualified for binding in options}) == 1
                    and any(not binding.conditional for binding in earlier)
                )
                return functions, certain
            # Outer imports can execute after a function is defined and before
            # its body runs. Source order alone cannot confirm those bindings.
            deferred |= scope.deferred
            scope = scope.parent
        return None

    def member_binding(
        self,
        member: tuple[str, ...],
        writes: dict[tuple[str, ...], list[_MemberWrite]],
        binding_scope: _Scope,
        binding: _Import,
        call_position: tuple[int, int],
    ) -> tuple[bool, bool]:
        """Return whether the original member is possible and whether it is certain."""
        bound_depth = binding.qualified.count(".") + 1
        certain = True
        for length in range(2, len(member) + 1):
            # Direct imports capture a member object. Attribute reads on an
            # imported module resolve it at the call instead.
            use_scope, use_position = (
                (binding_scope, binding.position)
                if length <= bound_depth
                else (self, call_position)
            )
            for write in writes.get(member[:length], []):
                if write.scope is not use_scope:
                    certain = False
                elif write.position < use_position and not write.conditional:
                    return False, False
                elif write.position <= use_position or use_scope.deferred:
                    # A conditional write or an earlier invocation may have
                    # changed the member. Keep the call eligible for review.
                    certain = False
        return True, certain


_CONDITIONAL_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.Try,
    ast.TryStar,
    ast.Match,
    ast.IfExp,
)


class _ScopeVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.scope = _Scope()
        self.scopes = [self.scope]
        self.conditional = False
        self.assignment_end: tuple[int, int] | None = None

    def generic_visit(self, node: ast.AST) -> None:
        original = self.conditional
        self.conditional |= isinstance(node, _CONDITIONAL_NODES)
        super().generic_visit(node)
        self.conditional = original

    def _visit_scope(
        self,
        body: Iterable[ast.AST],
        *,
        parameters: ast.arguments | None = None,
        class_body: bool = False,
        comprehension: bool = False,
        deferred: bool = False,
    ) -> None:
        outer, conditional = self.scope, self.conditional
        parent = outer.parent if outer.class_body else outer
        self.scope = _Scope(
            parent,
            class_body=class_body,
            comprehension=comprehension,
            deferred=deferred or parameters is not None,
        )
        self.scopes.append(self.scope)
        self.conditional = False
        if parameters is not None:
            args = [*parameters.posonlyargs, *parameters.args, *parameters.kwonlyargs]
            args.extend(arg for arg in (parameters.vararg, parameters.kwarg) if arg is not None)
            self.scope.shadowed.update(arg.arg for arg in args)
        for node in body:
            self.visit(node)
        self.scope, self.conditional = outer, conditional

    def _shadow(self, name: str) -> None:
        names = self.scope.conditional_writes if self.conditional else self.scope.shadowed
        names.add(name)

    def visit_Import(self, node: ast.Import | ast.ImportFrom) -> None:
        for local, qualified in _import_names(node):
            if local == "*":
                self.scope.wildcard = True
            elif qualified == _PACKAGE or qualified.startswith(f"{_PACKAGE}."):
                binding = _Import(qualified, (node.lineno, node.col_offset), self.conditional)
                self.scope.imports.setdefault(local, []).append(binding)
            else:
                self._shadow(local)

    visit_ImportFrom = visit_Import

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self._shadow(node.id)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            position = self.assignment_end or (node.lineno, node.col_offset)
            self.scope.attribute_writes.append(
                (node, _MemberWrite(self.scope, position, self.conditional))
            )
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign | ast.AugAssign | ast.AnnAssign) -> None:
        if isinstance(node, ast.AnnAssign) and node.value is None:
            self.generic_visit(node.target)
            self.visit(node.annotation)
            return
        previous = self.assignment_end
        if node.end_lineno is not None and node.end_col_offset is not None:
            self.assignment_end = (node.end_lineno, node.end_col_offset)
        self.generic_visit(node)
        self.assignment_end = previous

    visit_AugAssign = visit_Assign
    visit_AnnAssign = visit_Assign

    def visit_Call(self, node: ast.Call) -> None:
        self.scope.calls.append(node)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self._shadow(node.name)
        for expression in node.decorator_list:
            self.visit(expression)
        self.visit(node.args)
        if node.returns is not None:
            self.visit(node.returns)
        self._visit_scope(node.body, parameters=node.args)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node: ast.Lambda) -> None:
        self.visit(node.args)
        self._visit_scope([node.body], parameters=node.args)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._shadow(node.name)
        for expression in (*node.decorator_list, *node.bases, *node.keywords):
            self.visit(expression)
        self._visit_scope(node.body, class_body=True)

    def visit_ListComp(
        self, node: ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp
    ) -> None:
        first, *rest = node.generators
        self.visit(first.iter)
        values = [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
        self._visit_scope(
            [first.target, *first.ifs, *rest, *values],
            comprehension=True,
            deferred=isinstance(node, ast.GeneratorExp),
        )

    visit_SetComp = visit_ListComp
    visit_DictComp = visit_ListComp
    visit_GeneratorExp = visit_ListComp

    def visit_NamedExpr(self, node: ast.NamedExpr) -> None:
        scope = self.scope
        while scope.comprehension and scope.parent is not None:
            scope = scope.parent
        if scope is not self.scope and isinstance(node.target, ast.Name):
            scope.conditional_writes.add(node.target.id)
        self.generic_visit(node)

    def visit_Global(self, node: ast.Global | ast.Nonlocal) -> None:
        self.scope.external_names.update(node.names)

    visit_Nonlocal = visit_Global

    def visit_ExceptHandler(self, node: ast.ExceptHandler | ast.MatchAs | ast.MatchStar) -> None:
        if node.name is not None:
            self._shadow(node.name)
        self.generic_visit(node)

    visit_MatchAs = visit_ExceptHandler
    visit_MatchStar = visit_ExceptHandler

    def visit_MatchMapping(self, node: ast.MatchMapping) -> None:
        if node.rest is not None:
            self._shadow(node.rest)
        self.generic_visit(node)


def _import_names(node: ast.Import | ast.ImportFrom) -> Iterator[tuple[str, str]]:
    if isinstance(node, ast.Import):
        for alias in node.names:
            root = alias.name.split(".", 1)[0]
            yield alias.asname or root, alias.name if alias.asname else root
    else:
        module = f"{'.' * node.level}{node.module or ''}"
        for alias in node.names:
            yield alias.asname or alias.name, f"{module}.{alias.name}"


def _attribute_chain(expression: ast.expr) -> tuple[ast.expr, list[str]]:
    attributes = []
    while isinstance(expression, ast.Attribute):
        attributes.append(expression.attr)
        expression = expression.value
    attributes.reverse()
    return expression, attributes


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
