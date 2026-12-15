from __future__ import annotations

import ast
from collections.abc import Sequence

from ast_patch_verify.models import (
    BareExceptInfo,
    ClassInfo,
    DecoratorInfo,
    FuncInfo,
    ModuleSnapshot,
    ParamInfo,
    ParamKind,
)

# Stdlib decorator prefixes normalized so `abc.abstractmethod` matches `abstractmethod`.
_STDLIB_DECORATOR_MAP: dict[str, str] = {
    "abc.abstractmethod": "abstractmethod",
    "dataclasses.dataclass": "dataclass",
    "functools.lru_cache": "lru_cache",
    "functools.cache": "cache",
    "functools.cached_property": "cached_property",
    "functools.singledispatch": "singledispatch",
    "functools.singledispatchmethod": "singledispatchmethod",
    "contextlib.contextmanager": "contextmanager",
    "contextlib.asynccontextmanager": "asynccontextmanager",
    "typing.final": "final",
    "typing_extensions.final": "final",
    "typing.override": "override",
    "typing_extensions.override": "override",
    "typing.overload": "overload",
    "typing_extensions.overload": "overload",
    "builtins.property": "property",
    "builtins.staticmethod": "staticmethod",
    "builtins.classmethod": "classmethod",
}

_MUTABLE_CONSTRUCTORS: frozenset[str] = frozenset(
    {
        "list",
        "dict",
        "set",
        "bytearray",
        "deque",
        "collections.deque",
        "defaultdict",
        "collections.defaultdict",
        "Counter",
        "collections.Counter",
        "OrderedDict",
        "collections.OrderedDict",
        "ChainMap",
        "collections.ChainMap",
    }
)


def _dotted_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _dotted_name(node.value)
        if parent is not None:
            return f"{parent}.{node.attr}"
    return None


def _extract_decorator(node: ast.expr) -> DecoratorInfo:
    raw_source = ast.unparse(node)
    target = node.func if isinstance(node, ast.Call) else node
    raw_name = _dotted_name(target) or ast.unparse(target)
    canonical = _STDLIB_DECORATOR_MAP.get(raw_name, raw_name)
    return DecoratorInfo(
        canonical_name=canonical,
        raw_name=raw_name,
        raw_source=raw_source,
        line=getattr(node, "lineno", 1),
    )


def _classify_mutable_default(node: ast.expr | None) -> tuple[bool, str | None]:
    """Return (is_mutable, description) for a default argument AST node."""
    if node is None:
        return False, None
    if isinstance(node, ast.List):
        return True, "list literal"
    if isinstance(node, ast.Dict):
        return True, "dict literal"
    if isinstance(node, ast.Set):
        return True, "set literal"
    if isinstance(node, ast.ListComp):
        return True, "list comprehension"
    if isinstance(node, ast.DictComp):
        return True, "dict comprehension"
    if isinstance(node, ast.SetComp):
        return True, "set comprehension"
    if isinstance(node, ast.Call):
        callee = _dotted_name(node.func)
        if callee in _MUTABLE_CONSTRUCTORS:
            return True, f"`{callee}()` call"
    return False, None


def _extract_params(args: ast.arguments) -> tuple[ParamInfo, ...]:
    params: list[ParamInfo] = []

    positional = list(args.posonlyargs) + list(args.args)
    num_pos = len(positional)
    num_pos_defaults = len(args.defaults)
    pos_default_offset = num_pos - num_pos_defaults

    for idx, arg in enumerate(positional):
        kind = (
            ParamKind.POSITIONAL_ONLY
            if idx < len(args.posonlyargs)
            else ParamKind.POSITIONAL_OR_KEYWORD
        )
        default_node: ast.expr | None = None
        if idx >= pos_default_offset:
            default_node = args.defaults[idx - pos_default_offset]

        is_mut, mut_kind = _classify_mutable_default(default_node)
        params.append(
            ParamInfo(
                name=arg.arg,
                kind=kind,
                position=idx,
                has_default=default_node is not None,
                default_repr=ast.unparse(default_node) if default_node is not None else None,
                is_mutable_default=is_mut,
                mutable_default_kind=mut_kind,
                annotation_raw=ast.unparse(arg.annotation) if arg.annotation is not None else None,
                line=getattr(arg, "lineno", 1),
                column=getattr(arg, "col_offset", 0) + 1,
            )
        )

    if args.vararg is not None:
        va = args.vararg
        params.append(
            ParamInfo(
                name=va.arg,
                kind=ParamKind.VAR_POSITIONAL,
                position=len(params),
                has_default=False,
                annotation_raw=ast.unparse(va.annotation) if va.annotation is not None else None,
                line=getattr(va, "lineno", 1),
                column=getattr(va, "col_offset", 0) + 1,
            )
        )

    for kw_arg, kw_default in zip(args.kwonlyargs, args.kw_defaults, strict=True):
        is_mut, mut_kind = _classify_mutable_default(kw_default)
        params.append(
            ParamInfo(
                name=kw_arg.arg,
                kind=ParamKind.KEYWORD_ONLY,
                position=len(params),
                has_default=kw_default is not None,
                default_repr=ast.unparse(kw_default) if kw_default is not None else None,
                is_mutable_default=is_mut,
                mutable_default_kind=mut_kind,
                annotation_raw=(
                    ast.unparse(kw_arg.annotation) if kw_arg.annotation is not None else None
                ),
                line=getattr(kw_arg, "lineno", 1),
                column=getattr(kw_arg, "col_offset", 0) + 1,
            )
        )

    if args.kwarg is not None:
        ka = args.kwarg
        params.append(
            ParamInfo(
                name=ka.arg,
                kind=ParamKind.VAR_KEYWORD,
                position=len(params),
                has_default=False,
                annotation_raw=ast.unparse(ka.annotation) if ka.annotation is not None else None,
                line=getattr(ka, "lineno", 1),
                column=getattr(ka, "col_offset", 0) + 1,
            )
        )

    return tuple(params)


def _body_fingerprint(body: Sequence[ast.stmt]) -> tuple[str, ...]:
    """Build a compact structural AST fingerprint for rename similarity scoring."""
    tokens: list[str] = []
    # Skip leading docstring expression if present
    stmts = list(body)
    if (
        stmts
        and isinstance(stmts[0], ast.Expr)
        and isinstance(stmts[0].value, ast.Constant)
        and isinstance(stmts[0].value.value, str)
    ):
        stmts = stmts[1:]

    for stmt in stmts:
        for node in ast.walk(stmt):
            if isinstance(node, (ast.Load, ast.Store, ast.Del, ast.arguments, ast.arg)):
                continue
            tokens.append(type(node).__name__)
    return tuple(sorted(tokens))


def _extract_function(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    qualname: str,
    is_method: bool,
) -> FuncInfo:
    decorators = tuple(_extract_decorator(d) for d in node.decorator_list)
    params = _extract_params(node.args)
    ret_raw = ast.unparse(node.returns) if node.returns is not None else None
    return FuncInfo(
        name=node.name,
        qualname=qualname,
        is_async=isinstance(node, ast.AsyncFunctionDef),
        is_method=is_method,
        params=params,
        return_annotation_raw=ret_raw,
        decorators=decorators,
        line=node.lineno,
        column=node.col_offset + 1,
        body_fingerprint=_body_fingerprint(node.body),
    )


def _extract_class(node: ast.ClassDef, prefix: str = "") -> ClassInfo:
    qualname = f"{prefix}.{node.name}" if prefix else node.name
    bases = tuple(ast.unparse(b) for b in node.bases)
    decorators = tuple(_extract_decorator(d) for d in node.decorator_list)
    methods: dict[str, FuncInfo] = {}
    nested_classes: dict[str, ClassInfo] = {}

    for stmt in node.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # Skip typing @overload stubs when a real implementation exists later,
            # or keep if it's the only definition.
            fn = _extract_function(stmt, qualname=f"{qualname}.{stmt.name}", is_method=True)
            if "overload" in fn.decorator_names() and stmt.name in methods:
                continue
            methods[stmt.name] = fn
        elif isinstance(stmt, ast.ClassDef):
            nested_classes[stmt.name] = _extract_class(stmt, prefix=qualname)

    return ClassInfo(
        name=node.name,
        qualname=qualname,
        bases=bases,
        decorators=decorators,
        methods=methods,
        nested_classes=nested_classes,
        line=node.lineno,
        column=node.col_offset + 1,
    )


def _extract_exports(tree: ast.Module) -> frozenset[str] | None:
    """Extract statically declared __all__ names if present at module level."""
    names: list[str] | None = None
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    val = stmt.value
                    if isinstance(val, (ast.List, ast.Tuple, ast.Set)):
                        extracted = [
                            elt.value
                            for elt in val.elts
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
                        ]
                        if len(extracted) == len(val.elts):
                            names = extracted
        elif isinstance(stmt, ast.AnnAssign):
            if (
                isinstance(stmt.target, ast.Name)
                and stmt.target.id == "__all__"
                and isinstance(stmt.value, (ast.List, ast.Tuple, ast.Set))
            ):
                extracted = [
                    elt.value
                    for elt in stmt.value.elts
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
                ]
                if len(extracted) == len(stmt.value.elts):
                    names = extracted
        elif (
            isinstance(stmt, ast.AugAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.target.id == "__all__"
            and isinstance(stmt.op, ast.Add)
            and names is not None
            and isinstance(stmt.value, (ast.List, ast.Tuple))
        ):
            extracted = [
                elt.value
                for elt in stmt.value.elts
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
            ]
            if len(extracted) == len(stmt.value.elts):
                names.extend(extracted)
    return frozenset(names) if names is not None else None


class _BareExceptCollector(ast.NodeVisitor):
    """Collect all bare `except:` clauses annotated with their enclosing scope."""

    def __init__(self) -> None:
        self._scope_stack: list[str] = []
        self.findings: list[BareExceptInfo] = []

    @property
    def current_scope(self) -> str:
        return ".".join(self._scope_stack) if self._scope_stack else "<module>"

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._scope_stack.append(node.name)
        self.generic_visit(node)
        self._scope_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._scope_stack.append(node.name)
        self.generic_visit(node)
        self._scope_stack.pop()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._scope_stack.append(node.name)
        self.generic_visit(node)
        self._scope_stack.pop()

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if node.type is None:
            self.findings.append(
                BareExceptInfo(
                    scope=self.current_scope,
                    line=node.lineno,
                    column=node.col_offset + 1,
                )
            )
        self.generic_visit(node)


def extract_snapshot(source: str, path: str = "<string>") -> ModuleSnapshot:
    """Parse Python source code into a ModuleSnapshot without executing code."""
    snapshot = ModuleSnapshot(path=path)
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as exc:
        snapshot.syntax_error = f"{exc.msg} (line {exc.lineno})" if exc.lineno else str(exc.msg)
        snapshot.syntax_error_line = exc.lineno or 1
        return snapshot

    snapshot.exports = _extract_exports(tree)

    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn = _extract_function(stmt, qualname=stmt.name, is_method=False)
            if "overload" in fn.decorator_names() and stmt.name in snapshot.functions:
                continue
            snapshot.functions[stmt.name] = fn
        elif isinstance(stmt, ast.ClassDef):
            snapshot.classes[stmt.name] = _extract_class(stmt)

    collector = _BareExceptCollector()
    collector.visit(tree)
    snapshot.bare_excepts = collector.findings
    return snapshot
