from __future__ import annotations

import ast
from dataclasses import dataclass

# Subtyping edges (child -> direct supertypes) for Python's standard type hierarchy.
_SUBTYPE_PARENTS: dict[str, frozenset[str]] = {
    "bool": frozenset({"int"}),
    "int": frozenset({"float", "SupportsInt", "SupportsFloat", "Real", "Number"}),
    "float": frozenset({"complex", "SupportsFloat", "Real", "Number"}),
    "complex": frozenset({"Number"}),
    "list": frozenset({"MutableSequence"}),
    "MutableSequence": frozenset({"Sequence"}),
    "tuple": frozenset({"Sequence"}),
    "str": frozenset({"Sequence"}),
    "bytes": frozenset({"Sequence", "Buffer"}),
    "bytearray": frozenset({"MutableSequence", "Buffer"}),
    "memoryview": frozenset({"Sequence", "Buffer"}),
    "range": frozenset({"Sequence"}),
    "Sequence": frozenset({"Collection", "Reversible"}),
    "dict": frozenset({"MutableMapping"}),
    "OrderedDict": frozenset({"dict", "MutableMapping"}),
    "defaultdict": frozenset({"dict", "MutableMapping"}),
    "Counter": frozenset({"dict", "MutableMapping"}),
    "MutableMapping": frozenset({"Mapping"}),
    "Mapping": frozenset({"Collection"}),
    "set": frozenset({"MutableSet"}),
    "MutableSet": frozenset({"AbstractSet"}),
    "frozenset": frozenset({"AbstractSet"}),
    "AbstractSet": frozenset({"Collection"}),
    "Collection": frozenset({"Iterable", "Sized", "Container"}),
    "Iterator": frozenset({"Iterable"}),
    "Generator": frozenset({"Iterator"}),
    "deque": frozenset({"MutableSequence"}),
    "Path": frozenset({"PurePath", "PathLike"}),
    "PosixPath": frozenset({"Path"}),
    "WindowsPath": frozenset({"Path"}),
}

# Canonicalize typing aliases and qualified stdlib names.
_NAME_ALIASES: dict[str, str] = {
    "List": "list",
    "Dict": "dict",
    "Set": "set",
    "FrozenSet": "frozenset",
    "Tuple": "tuple",
    "Type": "type",
    "AbstractSet": "AbstractSet",
    "SetABC": "AbstractSet",
    "ByteString": "Sequence",
    "NoneType": "None",
    "NoReturn": "Never",
}

_STRIP_MODULE_PREFIXES = (
    "typing.",
    "typing_extensions.",
    "collections.abc.",
    "collections.",
    "builtins.",
    "numbers.",
    "os.",
    "pathlib.",
)

# Container types that are covariant in their type arguments.
_COVARIANT_CONTAINERS = frozenset(
    {
        "Sequence",
        "Iterable",
        "Iterator",
        "Collection",
        "AbstractSet",
        "frozenset",
        "tuple",
        "type",
    }
)


@dataclass(frozen=True)
class TypeExpr:
    """Base class for normalized AST type expressions."""


@dataclass(frozen=True)
class AnyType(TypeExpr):
    name: str = "Any"


@dataclass(frozen=True)
class NeverType(TypeExpr):
    pass


@dataclass(frozen=True)
class NoneType(TypeExpr):
    pass


@dataclass(frozen=True)
class NamedType(TypeExpr):
    name: str


@dataclass(frozen=True)
class GenericType(TypeExpr):
    base: str
    args: tuple[TypeExpr, ...]


@dataclass(frozen=True)
class UnionType(TypeExpr):
    members: frozenset[TypeExpr]


@dataclass(frozen=True)
class LiteralType(TypeExpr):
    values: frozenset[tuple[str, object]]


@dataclass(frozen=True)
class CallableType(TypeExpr):
    params: tuple[TypeExpr, ...] | None  # None represents Callable[..., R]
    ret: TypeExpr


@dataclass(frozen=True)
class UnknownType(TypeExpr):
    raw: str


def _canonical_name(raw: str) -> str:
    cleaned = raw.strip()
    for prefix in _STRIP_MODULE_PREFIXES:
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :]
            break
    if cleaned == "Set" and raw.strip().startswith(("collections.abc.", "typing.")):
        return "AbstractSet"
    return _NAME_ALIASES.get(cleaned, cleaned)


def _flatten_union(items: list[TypeExpr]) -> TypeExpr:
    members: set[TypeExpr] = set()
    for item in items:
        if isinstance(item, AnyType) and item.name == "Any":
            return AnyType("Any")
        if isinstance(item, NeverType):
            continue
        if isinstance(item, UnionType):
            members.update(item.members)
        else:
            members.add(item)
    if not members:
        return NeverType()
    if len(members) == 1:
        return next(iter(members))
    return UnionType(frozenset(members))


def _dotted_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _dotted_name(node.value)
        if parent is not None:
            return f"{parent}.{node.attr}"
    return None


def _literal_token(node: ast.AST) -> tuple[str, object] | None:
    if isinstance(node, ast.Constant):
        return (type(node.value).__name__, node.value)
    if (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, ast.USub)
        and isinstance(node.operand, ast.Constant)
        and isinstance(node.operand.value, (int, float))
    ):
        val = -node.operand.value
        return (type(val).__name__, val)
    dotted = _dotted_name(node)
    if dotted is not None:
        return ("enum", dotted)
    return None


def parse_type_node(node: ast.AST) -> TypeExpr:
    """Convert an AST annotation node into a normalized TypeExpr."""
    if isinstance(node, ast.Constant):
        if node.value is None:
            return NoneType()
        if isinstance(node.value, str):
            try:
                parsed = ast.parse(node.value, mode="eval").body
            except SyntaxError:
                return UnknownType(node.value)
            return parse_type_node(parsed)
        return UnknownType(ast.unparse(node))

    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left = parse_type_node(node.left)
        right = parse_type_node(node.right)
        return _flatten_union([left, right])

    if isinstance(node, (ast.Name, ast.Attribute)):
        raw = _dotted_name(node)
        if raw is None:
            return UnknownType(ast.unparse(node))
        name = _canonical_name(raw)
        if name in ("Any", "object"):
            return AnyType(name)
        if name == "Never":
            return NeverType()
        if name == "None":
            return NoneType()
        return NamedType(name)

    if isinstance(node, ast.Subscript):
        base_raw = _dotted_name(node.value)
        if base_raw is None:
            return UnknownType(ast.unparse(node))
        base = _canonical_name(base_raw)

        slice_node = node.slice
        raw_args = list(slice_node.elts) if isinstance(slice_node, ast.Tuple) else [slice_node]

        if base == "Optional":
            if len(raw_args) == 1:
                return _flatten_union([parse_type_node(raw_args[0]), NoneType()])
            return UnknownType(ast.unparse(node))

        if base == "Union":
            return _flatten_union([parse_type_node(arg) for arg in raw_args])

        if base == "Annotated" and raw_args:
            return parse_type_node(raw_args[0])

        if base == "Literal":
            values: set[tuple[str, object]] = set()
            for arg in raw_args:
                tok = _literal_token(arg)
                if tok is None:
                    return UnknownType(ast.unparse(node))
                values.add(tok)
            return LiteralType(frozenset(values))

        if base == "Callable" and len(raw_args) == 2:
            param_node, ret_node = raw_args
            ret_type = parse_type_node(ret_node)
            if isinstance(param_node, ast.Constant) and param_node.value is Ellipsis:
                return CallableType(params=None, ret=ret_type)
            if isinstance(param_node, ast.List):
                params = tuple(parse_type_node(elt) for elt in param_node.elts)
                return CallableType(params=params, ret=ret_type)
            return UnknownType(ast.unparse(node))

        parsed_args = tuple(parse_type_node(arg) for arg in raw_args)
        # Normalize homogeneous tuple[T, ...] as GenericType("tuple", (T, UnknownType("...")))
        return GenericType(base=base, args=parsed_args)

    return UnknownType(ast.unparse(node))


def parse_type_str(raw: str | None) -> TypeExpr | None:
    """Parse a raw type annotation string into a normalized TypeExpr."""
    if raw is None or not raw.strip():
        return None
    try:
        expr = ast.parse(raw, mode="eval").body
    except SyntaxError:
        return UnknownType(raw.strip())
    return parse_type_node(expr)


def _all_ancestors(name: str) -> set[str]:
    visited: set[str] = {name}
    stack = [name]
    while stack:
        current = stack.pop()
        for parent in _SUBTYPE_PARENTS.get(current, ()):
            if parent not in visited:
                visited.add(parent)
                stack.append(parent)
    return visited


def _is_named_subtype(sub: str, sup: str) -> bool:
    if sub == sup:
        return True
    return sup in _all_ancestors(sub)


def is_subtype(sub: TypeExpr, sup: TypeExpr) -> bool:
    """Return True when `sub` is statically known to be a subtype of `sup`."""
    if sub == sup:
        return True
    if isinstance(sup, AnyType):
        return True
    if isinstance(sub, NeverType):
        return True
    if isinstance(sub, AnyType):
        # object is top, Any is compatible with object, not vice versa for strict narrowing checks
        return sub.name == "Any" and sup == AnyType("object")

    if isinstance(sub, UnionType):
        return all(is_subtype(member, sup) for member in sub.members)
    if isinstance(sup, UnionType):
        return any(is_subtype(sub, member) for member in sup.members)

    if isinstance(sub, LiteralType):
        if isinstance(sup, LiteralType):
            return sub.values.issubset(sup.values)
        if isinstance(sup, NamedType):
            for kind, _ in sub.values:
                if kind == "NoneType":
                    return False
                if kind == "enum" or not _is_named_subtype(kind, sup.name):
                    return False
            return True
        if isinstance(sup, NoneType):
            return all(kind == "NoneType" for kind, _ in sub.values)
        return False

    if isinstance(sub, NamedType) and isinstance(sup, NamedType):
        return _is_named_subtype(sub.name, sup.name)

    if isinstance(sub, GenericType) and isinstance(sup, NamedType):
        return _is_named_subtype(sub.base, sup.name)

    if isinstance(sub, NamedType) and isinstance(sup, GenericType):
        # Bare `list` is compatible with `Sequence[Any]`
        return _is_named_subtype(sub.name, sup.base) and all(
            isinstance(a, AnyType) for a in sup.args
        )

    if isinstance(sub, GenericType) and isinstance(sup, GenericType):
        if not _is_named_subtype(sub.base, sup.base):
            return False

        # Mapping[K, V] <: Iterable[K] / Collection[K]
        if (
            sub.base in ("dict", "Mapping", "MutableMapping", "OrderedDict", "defaultdict")
            and sup.base in ("Iterable", "Collection", "Container")
            and len(sub.args) == 2
            and len(sup.args) == 1
        ):
            return is_subtype(sub.args[0], sup.args[0])

        # Homogeneous tuple[T, ...] vs Sequence[U] / Iterable[U]
        if (
            sub.base == "tuple"
            and len(sub.args) == 2
            and sub.args[1] == UnknownType("...")
            and sup.base in ("Sequence", "Iterable", "Collection")
            and len(sup.args) == 1
        ):
            return is_subtype(sub.args[0], sup.args[0])

        # Fixed tuple[T1, T2] vs Sequence[U] / Iterable[U]
        if (
            sub.base == "tuple"
            and sup.base in ("Sequence", "Iterable", "Collection")
            and len(sup.args) == 1
            and not (len(sub.args) == 2 and sub.args[1] == UnknownType("..."))
        ):
            return all(is_subtype(arg, sup.args[0]) for arg in sub.args)

        if len(sub.args) != len(sup.args):
            return False

        if sup.base in _COVARIANT_CONTAINERS:
            return all(is_subtype(a, b) for a, b in zip(sub.args, sup.args, strict=True))

        if sup.base == "Mapping" and len(sub.args) == 2:
            # Mapping[K, V] is invariant in K (or exact), covariant in V
            return sub.args[0] == sup.args[0] and is_subtype(sub.args[1], sup.args[1])

        # Mutable containers (list, dict, set): invariant in type params, except Any
        return all(
            a == b or (isinstance(b, AnyType) and b.name == "Any")
            for a, b in zip(sub.args, sup.args, strict=True)
        )

    if isinstance(sub, CallableType) and isinstance(sup, CallableType):
        if not is_subtype(sub.ret, sup.ret):
            return False
        if sup.params is None:
            return True
        if sub.params is None:
            return False
        if len(sub.params) != len(sup.params):
            return False
        # Function parameters are contravariant
        return all(
            is_subtype(p_sup, p_sub) for p_sub, p_sup in zip(sub.params, sup.params, strict=True)
        )

    return False


def _is_known_builtin_or_typing(expr: TypeExpr) -> bool:
    """Return True if we have enough static structure to judge incompatibility."""
    if isinstance(expr, (AnyType, NeverType, NoneType, UnionType, LiteralType, CallableType)):
        return True
    if isinstance(expr, NamedType):
        return expr.name in _SUBTYPE_PARENTS or expr.name in {
            "str",
            "int",
            "float",
            "bool",
            "bytes",
            "bytearray",
            "complex",
            "list",
            "dict",
            "set",
            "frozenset",
            "tuple",
            "Sequence",
            "MutableSequence",
            "Mapping",
            "MutableMapping",
            "Iterable",
            "Iterator",
            "Collection",
            "AbstractSet",
            "MutableSet",
            "Sized",
            "Container",
            "Path",
            "PurePath",
        }
    if isinstance(expr, GenericType):
        return _is_known_builtin_or_typing(NamedType(expr.base))
    return False


def check_param_type_change(old_raw: str | None, new_raw: str | None) -> str | None:
    """Return a diagnostic explanation if a parameter type was narrowed or made incompatible.

    Returns None if the change is safe (unchanged, widened, or newly annotating an untyped param).
    """
    if old_raw is None or new_raw is None:
        return None
    old_t = parse_type_str(old_raw)
    new_t = parse_type_str(new_raw)
    if old_t is None or new_t is None or old_t == new_t:
        return None
    if isinstance(old_t, UnknownType) or isinstance(new_t, UnknownType):
        return None

    # Safe if old_t <: new_t (parameter accepted type was widened or equivalent)
    if is_subtype(old_t, new_t):
        return None

    # Strictly narrowed: new_t <: old_t
    if is_subtype(new_t, old_t):
        return f"narrowed from `{old_raw}` to `{new_raw}`"

    # Both types are known standard types and neither is a subtype of the other -> incompatible
    if _is_known_builtin_or_typing(old_t) and _is_known_builtin_or_typing(new_t):
        return f"changed incompatibly from `{old_raw}` to `{new_raw}`"

    return None


def check_return_type_change(old_raw: str | None, new_raw: str | None) -> str | None:
    """Return a diagnostic explanation if a return type was widened or made incompatible.

    Returns None if the change is safe (unchanged, narrowed, or newly adding a return hint).
    """
    if old_raw is None or new_raw is None:
        return None
    old_t = parse_type_str(old_raw)
    new_t = parse_type_str(new_raw)
    if old_t is None or new_t is None or old_t == new_t:
        return None
    if isinstance(old_t, UnknownType) or isinstance(new_t, UnknownType):
        return None

    # Safe if new_t <: old_t (return type narrowed or equivalent)
    if is_subtype(new_t, old_t):
        return None

    # Widened: old_t <: new_t (for example, str -> str | None, list[int] -> Sequence[int])
    if is_subtype(old_t, new_t):
        return f"widened from `{old_raw}` to `{new_raw}`"

    if _is_known_builtin_or_typing(old_t) and _is_known_builtin_or_typing(new_t):
        return f"changed incompatibly from `{old_raw}` to `{new_raw}`"

    return None
