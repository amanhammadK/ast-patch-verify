from __future__ import annotations

from collections import Counter, defaultdict
from fnmatch import fnmatch
from pathlib import Path

from ast_patch_verify.extractor import extract_snapshot
from ast_patch_verify.models import (
    RULES,
    ClassInfo,
    DecoratorInfo,
    Finding,
    FuncInfo,
    ModuleSnapshot,
    ParamInfo,
    ParamKind,
    VerificationReport,
)
from ast_patch_verify.typesys import check_param_type_change, check_return_type_change

_SEMANTIC_DECORATORS: frozenset[str] = frozenset(
    {
        "property",
        "staticmethod",
        "classmethod",
        "abstractmethod",
        "dataclass",
        "contextmanager",
        "asynccontextmanager",
        "cached_property",
        "final",
        "singledispatch",
        "singledispatchmethod",
    }
)

_POSITIONAL_KINDS: frozenset[ParamKind] = frozenset(
    {ParamKind.POSITIONAL_ONLY, ParamKind.POSITIONAL_OR_KEYWORD}
)

_NAMED_KINDS: frozenset[ParamKind] = frozenset(
    {ParamKind.POSITIONAL_ONLY, ParamKind.POSITIONAL_OR_KEYWORD, ParamKind.KEYWORD_ONLY}
)


def _is_semantic_decorator(name: str) -> bool:
    if name in _SEMANTIC_DECORATORS:
        return True
    return name.endswith((".setter", ".deleter", ".getter"))


def _is_public_module_symbol(
    name: str,
    exports: frozenset[str] | None,
    include_private: bool,
) -> bool:
    if include_private:
        return True
    if exports is not None:
        return name in exports
    return not name.startswith("_")


def _is_public_method(name: str, include_private: bool) -> bool:
    if include_private:
        return True
    if name.startswith("__") and name.endswith("__") and len(name) > 4:
        return True
    return not name.startswith("_")


def _make_finding(
    rule_id: str,
    path: str,
    symbol: str,
    message: str,
    *,
    line: int = 1,
    column: int = 1,
    old_detail: str | None = None,
    new_detail: str | None = None,
) -> Finding:
    spec = RULES[rule_id]
    return Finding(
        rule_id=spec.rule_id,
        slug=spec.slug,
        severity=spec.default_severity,
        path=path,
        symbol=symbol,
        message=message,
        line=line,
        column=column,
        old_detail=old_detail,
        new_detail=new_detail,
    )


def _has_receiver(fn: FuncInfo) -> bool:
    return fn.is_method and "staticmethod" not in fn.decorator_names()


def _caller_visible_params(fn: FuncInfo) -> list[ParamInfo]:
    params = list(fn.params)
    if _has_receiver(fn) and params and params[0].kind in _POSITIONAL_KINDS:
        return params[1:]
    return params


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    union = a | b
    if not union:
        return 0.0
    return len(a & b) / len(union)


def _multiset_dice(a: tuple[str, ...], b: tuple[str, ...]) -> float:
    if not a and not b:
        return 0.5
    if not a or not b:
        return 0.0
    ca = Counter(a)
    cb = Counter(b)
    overlap = sum((ca & cb).values())
    return (2.0 * overlap) / (len(a) + len(b))


def _func_similarity(old_fn: FuncInfo, new_fn: FuncInfo) -> float:
    old_params = _caller_visible_params(old_fn)
    new_params = _caller_visible_params(new_fn)
    old_names = {p.name for p in old_params}
    new_names = {p.name for p in new_params}

    if old_names or new_names:
        param_score = _jaccard(old_names, new_names)
    else:
        param_score = 1.0 if len(old_params) == len(new_params) else 0.0

    body_score = _multiset_dice(old_fn.body_fingerprint, new_fn.body_fingerprint)

    meta_hits = 0.0
    meta_total = 3.0
    if old_fn.is_async == new_fn.is_async:
        meta_hits += 1.0
    if old_fn.return_annotation_raw == new_fn.return_annotation_raw:
        meta_hits += 1.0
    meta_hits += _jaccard(old_fn.decorator_names(), new_fn.decorator_names())
    meta_score = meta_hits / meta_total

    # Require some structural or signature evidence rather than matching two trivial functions
    if not old_names and not new_names and len(old_fn.body_fingerprint) < 3:
        return 0.0

    return 0.45 * param_score + 0.35 * body_score + 0.20 * meta_score


def _class_similarity(old_cls: ClassInfo, new_cls: ClassInfo) -> float:
    old_methods = set(old_cls.methods.keys())
    new_methods = set(new_cls.methods.keys())
    if not old_methods and not old_cls.bases:
        return 0.0

    method_score = _jaccard(old_methods, new_methods) if (old_methods or new_methods) else 0.0
    base_score = _jaccard(set(old_cls.bases), set(new_cls.bases))
    dec_score = _jaccard(old_cls.decorator_names(), new_cls.decorator_names())
    return 0.65 * method_score + 0.20 * base_score + 0.15 * dec_score


def _match_renames(
    removed_names: list[str],
    added_names: list[str],
    scorer: dict[tuple[str, str], float],
    threshold: float = 0.65,
) -> dict[str, tuple[str, float]]:
    """Greedy maximum-weight matching for likely symbol renames."""
    candidates = [
        (score, old_name, new_name)
        for (old_name, new_name), score in scorer.items()
        if score >= threshold
    ]
    candidates.sort(key=lambda item: (-item[0], item[1], item[2]))

    matched_old: set[str] = set()
    matched_new: set[str] = set()
    matches: dict[str, tuple[str, float]] = {}

    for score, old_name, new_name in candidates:
        if old_name in matched_old or new_name in matched_new:
            continue
        matched_old.add(old_name)
        matched_new.add(new_name)
        matches[old_name] = (new_name, score)

    return matches


def _check_decorators(
    path: str,
    symbol: str,
    old_decorators: tuple[DecoratorInfo, ...],
    new_decorators: tuple[DecoratorInfo, ...],
    new_line: int,
    new_column: int,
    findings: list[Finding],
) -> None:
    new_counts = Counter(d.canonical_name for d in new_decorators)
    old_counts = Counter(d.canonical_name for d in old_decorators)
    seen_dropped: set[str] = set()

    for dec in old_decorators:
        name = dec.canonical_name
        if new_counts[name] < old_counts[name] and name not in seen_dropped:
            seen_dropped.add(name)
            if _is_semantic_decorator(name):
                findings.append(
                    _make_finding(
                        "APV010",
                        path,
                        symbol,
                        f"Dropped `@{dec.raw_source}` decorator from `{symbol}`.",
                        line=new_line,
                        column=new_column,
                        old_detail=f"@{dec.raw_source}",
                        new_detail="removed",
                    )
                )
            else:
                findings.append(
                    _make_finding(
                        "APV011",
                        path,
                        symbol,
                        f"Dropped custom decorator `@{dec.raw_source}` from `{symbol}`.",
                        line=new_line,
                        column=new_column,
                        old_detail=f"@{dec.raw_source}",
                        new_detail="removed",
                    )
                )


def _check_new_mutable_defaults(
    path: str,
    fn: FuncInfo,
    old_fn: FuncInfo | None,
    findings: list[Finding],
) -> None:
    old_params_by_name = {p.name: p for p in old_fn.params} if old_fn is not None else {}

    for param in fn.params:
        if not param.is_mutable_default:
            continue
        prev = old_params_by_name.get(param.name)
        # Flag if the function/parameter is new or did not previously have a mutable default.
        if prev is None or not prev.is_mutable_default:
            findings.append(
                _make_finding(
                    "APV020",
                    path,
                    fn.qualname,
                    (
                        f"Parameter `{param.name}` in `{fn.qualname}` introduces a mutable default "
                        f"`{param.default_repr}` ({param.mutable_default_kind})."
                    ),
                    line=param.line,
                    column=param.column,
                    old_detail=prev.default_repr if prev is not None else None,
                    new_detail=param.default_repr,
                )
            )


def _compare_functions(
    path: str,
    old_fn: FuncInfo,
    new_fn: FuncInfo,
    findings: list[Finding],
) -> None:
    symbol = old_fn.qualname

    # 1. Sync <-> Async flip
    if old_fn.is_async != new_fn.is_async:
        old_kw = "async def" if old_fn.is_async else "def"
        new_kw = "async def" if new_fn.is_async else "def"
        findings.append(
            _make_finding(
                "APV008",
                path,
                symbol,
                f"`{symbol}` changed from `{old_kw}` to `{new_kw}`.",
                line=new_fn.line,
                column=new_fn.column,
                old_detail=old_kw,
                new_detail=new_kw,
            )
        )

    # 2. Dropped decorators
    _check_decorators(
        path,
        symbol,
        old_fn.decorators,
        new_fn.decorators,
        new_fn.line,
        new_fn.column,
        findings,
    )

    # 3. Parameters comparison
    # If staticmethod status changed on a method, comparing receiver-stripped params is misleading
    # because the binding contract itself already changed; still compare caller-visible params.
    old_params = _caller_visible_params(old_fn)
    new_params = _caller_visible_params(new_fn)

    old_vararg = next((p for p in old_params if p.kind == ParamKind.VAR_POSITIONAL), None)
    new_vararg = next((p for p in new_params if p.kind == ParamKind.VAR_POSITIONAL), None)
    old_kwarg = next((p for p in old_params if p.kind == ParamKind.VAR_KEYWORD), None)
    new_kwarg = next((p for p in new_params if p.kind == ParamKind.VAR_KEYWORD), None)

    if old_vararg is not None and new_vararg is None:
        findings.append(
            _make_finding(
                "APV003",
                path,
                symbol,
                f"Removed variadic positional parameter `*{old_vararg.name}` from `{symbol}`.",
                line=new_fn.line,
                column=new_fn.column,
                old_detail=f"*{old_vararg.name}",
                new_detail="removed",
            )
        )
    elif old_vararg is not None and new_vararg is not None:
        reason = check_param_type_change(old_vararg.annotation_raw, new_vararg.annotation_raw)
        if reason is not None:
            findings.append(
                _make_finding(
                    "APV030",
                    path,
                    symbol,
                    f"Parameter `*{new_vararg.name}` in `{symbol}` type {reason}.",
                    line=new_vararg.line,
                    column=new_vararg.column,
                    old_detail=old_vararg.annotation_raw,
                    new_detail=new_vararg.annotation_raw,
                )
            )

    if old_kwarg is not None and new_kwarg is None:
        findings.append(
            _make_finding(
                "APV003",
                path,
                symbol,
                f"Removed variadic keyword parameter `**{old_kwarg.name}` from `{symbol}`.",
                line=new_fn.line,
                column=new_fn.column,
                old_detail=f"**{old_kwarg.name}",
                new_detail="removed",
            )
        )
    elif old_kwarg is not None and new_kwarg is not None:
        reason = check_param_type_change(old_kwarg.annotation_raw, new_kwarg.annotation_raw)
        if reason is not None:
            findings.append(
                _make_finding(
                    "APV030",
                    path,
                    symbol,
                    f"Parameter `**{new_kwarg.name}` in `{symbol}` type {reason}.",
                    line=new_kwarg.line,
                    column=new_kwarg.column,
                    old_detail=old_kwarg.annotation_raw,
                    new_detail=new_kwarg.annotation_raw,
                )
            )

    old_named = {p.name: p for p in old_params if p.kind in _NAMED_KINDS}
    new_named = {p.name: p for p in new_params if p.kind in _NAMED_KINDS}

    # Removed parameters
    for name in old_named:
        if name not in new_named:
            findings.append(
                _make_finding(
                    "APV003",
                    path,
                    symbol,
                    f"Removed parameter `{name}` from `{symbol}`.",
                    line=new_fn.line,
                    column=new_fn.column,
                    old_detail=name,
                    new_detail="removed",
                )
            )

    # Newly added required parameters
    for name, new_p in new_named.items():
        if name not in old_named and not new_p.has_default:
            findings.append(
                _make_finding(
                    "APV006",
                    path,
                    symbol,
                    f"Added required parameter `{name}` without a default value to `{symbol}`.",
                    line=new_p.line,
                    column=new_p.column,
                    old_detail=None,
                    new_detail=name,
                )
            )

    # Common parameters: kind narrowing, default removal, type narrowing
    for name, old_p in old_named.items():
        new_p = new_named.get(name)
        if new_p is None:
            continue

        # Default value removed
        if old_p.has_default and not new_p.has_default:
            findings.append(
                _make_finding(
                    "APV007",
                    path,
                    symbol,
                    (
                        f"Removed default value (`{old_p.default_repr}`) from parameter "
                        f"`{name}` in `{symbol}`."
                    ),
                    line=new_p.line,
                    column=new_p.column,
                    old_detail=old_p.default_repr,
                    new_detail="required",
                )
            )

        # Breaking kind transitions
        if old_p.kind != new_p.kind and _is_breaking_kind_change(old_p.kind, new_p.kind):
            findings.append(
                _make_finding(
                    "APV005",
                    path,
                    symbol,
                    (
                        f"Parameter `{name}` in `{symbol}` changed kind from "
                        f"{old_p.kind.value} to {new_p.kind.value}."
                    ),
                    line=new_p.line,
                    column=new_p.column,
                    old_detail=old_p.kind.value,
                    new_detail=new_p.kind.value,
                )
            )

        # Type annotation narrowed / incompatible
        reason = check_param_type_change(old_p.annotation_raw, new_p.annotation_raw)
        if reason is not None:
            findings.append(
                _make_finding(
                    "APV030",
                    path,
                    symbol,
                    f"Parameter `{name}` in `{symbol}` type {reason}.",
                    line=new_p.line,
                    column=new_p.column,
                    old_detail=old_p.annotation_raw,
                    new_detail=new_p.annotation_raw,
                )
            )

    # Positional parameter ordering and insertion shifts
    old_pos = [p.name for p in old_params if p.kind in _POSITIONAL_KINDS]
    new_pos = [p.name for p in new_params if p.kind in _POSITIONAL_KINDS]
    common_old_order = [name for name in old_pos if name in new_pos]
    common_new_order = [name for name in new_pos if name in old_pos]

    if common_old_order != common_new_order:
        findings.append(
            _make_finding(
                "APV004",
                path,
                symbol,
                (
                    f"Positional parameters in `{symbol}` were reordered from "
                    f"({', '.join(common_old_order)}) to ({', '.join(common_new_order)})."
                ),
                line=new_fn.line,
                column=new_fn.column,
                old_detail=", ".join(old_pos),
                new_detail=", ".join(new_pos),
            )
        )
    else:
        # Even if relative order is preserved, inserting a new positional parameter before an
        # existing positional parameter shifts positional call bindings.
        old_pos_set = set(old_pos)
        inserted_before: list[tuple[str, str]] = []
        seen_new_insert: str | None = None
        for name in new_pos:
            if name not in old_pos_set:
                if seen_new_insert is None:
                    seen_new_insert = name
            elif seen_new_insert is not None:
                inserted_before.append((seen_new_insert, name))
                break

        if inserted_before:
            ins_name, shifted_name = inserted_before[0]
            findings.append(
                _make_finding(
                    "APV004",
                    path,
                    symbol,
                    (
                        f"New positional parameter `{ins_name}` inserted before existing "
                        f"parameter `{shifted_name}` in `{symbol}`, shifting positional indices."
                    ),
                    line=new_fn.line,
                    column=new_fn.column,
                    old_detail=", ".join(old_pos),
                    new_detail=", ".join(new_pos),
                )
            )

    # 4. Return type widened or incompatible
    ret_reason = check_return_type_change(
        old_fn.return_annotation_raw, new_fn.return_annotation_raw
    )
    if ret_reason is not None:
        findings.append(
            _make_finding(
                "APV031",
                path,
                symbol,
                f"Return type of `{symbol}` {ret_reason}.",
                line=new_fn.line,
                column=new_fn.column,
                old_detail=old_fn.return_annotation_raw,
                new_detail=new_fn.return_annotation_raw,
            )
        )

    # 5. Mutable default regressions
    _check_new_mutable_defaults(path, new_fn, old_fn, findings)


def _is_breaking_kind_change(old_kind: ParamKind, new_kind: ParamKind) -> bool:
    if old_kind == ParamKind.POSITIONAL_OR_KEYWORD and new_kind in (
        ParamKind.POSITIONAL_ONLY,
        ParamKind.KEYWORD_ONLY,
    ):
        return True
    if old_kind == ParamKind.POSITIONAL_ONLY and new_kind == ParamKind.KEYWORD_ONLY:
        return True
    return old_kind == ParamKind.KEYWORD_ONLY and new_kind == ParamKind.POSITIONAL_ONLY


def _compare_classes(
    path: str,
    old_cls: ClassInfo,
    new_cls: ClassInfo,
    include_private: bool,
    findings: list[Finding],
) -> None:
    _check_decorators(
        path,
        old_cls.qualname,
        old_cls.decorators,
        new_cls.decorators,
        new_cls.line,
        new_cls.column,
        findings,
    )

    old_public_methods = {
        name: fn for name, fn in old_cls.methods.items() if _is_public_method(name, include_private)
    }
    new_public_methods = {
        name: fn for name, fn in new_cls.methods.items() if _is_public_method(name, include_private)
    }

    removed_names = [n for n in old_public_methods if n not in new_public_methods]
    added_names = [n for n in new_public_methods if n not in old_public_methods]

    renames: dict[str, tuple[str, float]] = {}
    if removed_names and added_names:
        scores = {
            (o, n): _func_similarity(old_public_methods[o], new_public_methods[n])
            for o in removed_names
            for n in added_names
        }
        renames = _match_renames(removed_names, added_names, scores)

    for name in removed_names:
        old_m = old_public_methods[name]
        if name in renames:
            new_name, score = renames[name]
            new_m = new_public_methods[new_name]
            findings.append(
                _make_finding(
                    "APV002",
                    path,
                    old_m.qualname,
                    (
                        f"Public method `{old_m.qualname}` appears renamed to "
                        f"`{new_m.qualname}` (similarity {score:.0%})."
                    ),
                    line=new_m.line,
                    column=new_m.column,
                    old_detail=old_m.qualname,
                    new_detail=new_m.qualname,
                )
            )
        else:
            findings.append(
                _make_finding(
                    "APV001",
                    path,
                    old_m.qualname,
                    f"Public method `{old_m.qualname}` was removed.",
                    line=new_cls.line,
                    column=new_cls.column,
                    old_detail=old_m.qualname,
                    new_detail="removed",
                )
            )

    # Compare matching methods
    for name, old_m in old_public_methods.items():
        new_m = new_public_methods.get(name)
        if new_m is not None:
            _compare_functions(path, old_m, new_m, findings)

    # Check mutable defaults on ALL newly added methods (including private ones)
    for name, new_m in new_cls.methods.items():
        if name not in old_cls.methods:
            _check_new_mutable_defaults(path, new_m, None, findings)
        elif name not in old_public_methods:
            # Private method modified: still check newly added mutable defaults
            _check_new_mutable_defaults(path, new_m, old_cls.methods[name], findings)

    # Compare public nested classes recursively
    old_nested = {
        n: c for n, c in old_cls.nested_classes.items() if include_private or not n.startswith("_")
    }
    new_nested = {
        n: c for n, c in new_cls.nested_classes.items() if include_private or not n.startswith("_")
    }
    for name, old_nc in old_nested.items():
        new_nc = new_nested.get(name)
        if new_nc is None:
            findings.append(
                _make_finding(
                    "APV001",
                    path,
                    old_nc.qualname,
                    f"Public nested class `{old_nc.qualname}` was removed.",
                    line=new_cls.line,
                    column=new_cls.column,
                    old_detail=old_nc.qualname,
                    new_detail="removed",
                )
            )
        else:
            _compare_classes(path, old_nc, new_nc, include_private, findings)

    for name, new_nc in new_cls.nested_classes.items():
        if name not in old_cls.nested_classes:
            _scan_new_class_mutable_defaults(path, new_nc, findings)


def _scan_new_class_mutable_defaults(
    path: str,
    cls: ClassInfo,
    findings: list[Finding],
) -> None:
    for method in cls.methods.values():
        _check_new_mutable_defaults(path, method, None, findings)
    for nested in cls.nested_classes.values():
        _scan_new_class_mutable_defaults(path, nested, findings)


def _check_bare_excepts(
    path: str,
    old_snap: ModuleSnapshot,
    new_snap: ModuleSnapshot,
    findings: list[Finding],
) -> None:
    old_counts: Counter[str] = Counter(b.scope for b in old_snap.bare_excepts)
    new_by_scope: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for b in new_snap.bare_excepts:
        new_by_scope[b.scope].append((b.line, b.column))

    for scope, locations in new_by_scope.items():
        prev_count = old_counts.get(scope, 0)
        if len(locations) > prev_count:
            # Report the excess newly added bare except clauses
            for line, col in locations[prev_count:]:
                findings.append(
                    _make_finding(
                        "APV040",
                        path,
                        scope,
                        f"Newly added bare `except:` clause in `{scope}`.",
                        line=line,
                        column=col,
                        old_detail=f"{prev_count} bare except(s)",
                        new_detail=f"{len(locations)} bare except(s)",
                    )
                )


def _filter_findings(
    findings: list[Finding],
    ignore_rules: set[str] | None,
) -> list[Finding]:
    if not ignore_rules:
        return findings
    normalized = {r.strip().lower() for r in ignore_rules if r.strip()}
    return [
        f
        for f in findings
        if f.rule_id.lower() not in normalized and f.slug.lower() not in normalized
    ]


def compare_snapshots(
    old_snap: ModuleSnapshot,
    new_snap: ModuleSnapshot,
    *,
    include_private: bool = False,
    ignore_rules: set[str] | None = None,
) -> list[Finding]:
    """Compare two AST ModuleSnapshots and return all detected findings."""
    findings: list[Finding] = []
    path = new_snap.path or old_snap.path

    if old_snap.syntax_error is not None:
        findings.append(
            _make_finding(
                "APV099",
                old_snap.path,
                "<module>",
                f"Failed to parse base revision: {old_snap.syntax_error}",
                line=old_snap.syntax_error_line or 1,
            )
        )
    if new_snap.syntax_error is not None:
        findings.append(
            _make_finding(
                "APV099",
                new_snap.path,
                "<module>",
                f"Failed to parse head revision: {new_snap.syntax_error}",
                line=new_snap.syntax_error_line or 1,
            )
        )
    if old_snap.syntax_error is not None or new_snap.syntax_error is not None:
        return _filter_findings(findings, ignore_rules)

    # 1. Module-level public functions
    old_pub_funcs = {
        name: fn
        for name, fn in old_snap.functions.items()
        if _is_public_module_symbol(name, old_snap.exports, include_private)
    }
    new_pub_funcs = {
        name: fn
        for name, fn in new_snap.functions.items()
        if _is_public_module_symbol(name, new_snap.exports, include_private)
    }

    removed_funcs = [n for n in old_pub_funcs if n not in new_pub_funcs]
    added_funcs = [n for n in new_pub_funcs if n not in old_pub_funcs]

    func_renames: dict[str, tuple[str, float]] = {}
    if removed_funcs and added_funcs:
        scores = {
            (o, n): _func_similarity(old_pub_funcs[o], new_pub_funcs[n])
            for o in removed_funcs
            for n in added_funcs
        }
        func_renames = _match_renames(removed_funcs, added_funcs, scores)

    for name in removed_funcs:
        if name in func_renames:
            new_name, score = func_renames[name]
            new_fn = new_pub_funcs[new_name]
            findings.append(
                _make_finding(
                    "APV002",
                    path,
                    name,
                    (
                        f"Public function `{name}` appears renamed to `{new_name}` "
                        f"(similarity {score:.0%})."
                    ),
                    line=new_fn.line,
                    column=new_fn.column,
                    old_detail=name,
                    new_detail=new_name,
                )
            )
        else:
            findings.append(
                _make_finding(
                    "APV001",
                    path,
                    name,
                    f"Public function `{name}` was removed.",
                    line=old_pub_funcs[name].line,
                    column=old_pub_funcs[name].column,
                    old_detail=name,
                    new_detail="removed",
                )
            )

    for name, old_fn in old_pub_funcs.items():
        new_fn = new_pub_funcs.get(name)
        if new_fn is not None:
            _compare_functions(path, old_fn, new_fn, findings)

    # Check mutable defaults on newly added or private module-level functions
    for name, new_fn in new_snap.functions.items():
        if name not in old_snap.functions:
            _check_new_mutable_defaults(path, new_fn, None, findings)
        elif name not in old_pub_funcs:
            _check_new_mutable_defaults(path, new_fn, old_snap.functions[name], findings)

    # 2. Module-level public classes
    old_pub_classes = {
        name: cls
        for name, cls in old_snap.classes.items()
        if _is_public_module_symbol(name, old_snap.exports, include_private)
    }
    new_pub_classes = {
        name: cls
        for name, cls in new_snap.classes.items()
        if _is_public_module_symbol(name, new_snap.exports, include_private)
    }

    removed_classes = [n for n in old_pub_classes if n not in new_pub_classes]
    added_classes = [n for n in new_pub_classes if n not in old_pub_classes]

    class_renames: dict[str, tuple[str, float]] = {}
    if removed_classes and added_classes:
        scores = {
            (o, n): _class_similarity(old_pub_classes[o], new_pub_classes[n])
            for o in removed_classes
            for n in added_classes
        }
        class_renames = _match_renames(removed_classes, added_classes, scores)

    for name in removed_classes:
        if name in class_renames:
            new_name, score = class_renames[name]
            new_cls = new_pub_classes[new_name]
            findings.append(
                _make_finding(
                    "APV002",
                    path,
                    name,
                    (
                        f"Public class `{name}` appears renamed to `{new_name}` "
                        f"(similarity {score:.0%})."
                    ),
                    line=new_cls.line,
                    column=new_cls.column,
                    old_detail=name,
                    new_detail=new_name,
                )
            )
        else:
            findings.append(
                _make_finding(
                    "APV001",
                    path,
                    name,
                    f"Public class `{name}` was removed.",
                    line=old_pub_classes[name].line,
                    column=old_pub_classes[name].column,
                    old_detail=name,
                    new_detail="removed",
                )
            )

    for name, old_cls in old_pub_classes.items():
        new_cls = new_pub_classes.get(name)
        if new_cls is not None:
            _compare_classes(path, old_cls, new_cls, include_private, findings)

    for name, new_cls in new_snap.classes.items():
        if name not in old_snap.classes:
            _scan_new_class_mutable_defaults(path, new_cls, findings)

    # 3. Newly added bare `except:` clauses
    _check_bare_excepts(path, old_snap, new_snap, findings)

    return _filter_findings(findings, ignore_rules)


def verify_source(
    old_source: str,
    new_source: str,
    *,
    path: str = "<module>",
    include_private: bool = False,
    ignore_rules: set[str] | None = None,
    base_label: str = "before",
    head_label: str = "after",
) -> VerificationReport:
    """Verify AST-level compatibility between two Python source strings."""
    old_snap = extract_snapshot(old_source, path=path)
    new_snap = extract_snapshot(new_source, path=path)
    findings = compare_snapshots(
        old_snap,
        new_snap,
        include_private=include_private,
        ignore_rules=ignore_rules,
    )
    return VerificationReport(
        findings=findings,
        files_checked=1,
        base_label=base_label,
        head_label=head_label,
    )


def verify_files(
    old_path: str | Path,
    new_path: str | Path,
    *,
    display_path: str | None = None,
    include_private: bool = False,
    ignore_rules: set[str] | None = None,
) -> VerificationReport:
    """Compare two Python files on disk."""
    old_p = Path(old_path)
    new_p = Path(new_path)
    old_src = old_p.read_text(encoding="utf-8") if old_p.exists() else ""
    new_src = new_p.read_text(encoding="utf-8") if new_p.exists() else ""
    label = display_path or new_p.as_posix()
    return verify_source(
        old_src,
        new_src,
        path=label,
        include_private=include_private,
        ignore_rules=ignore_rules,
        base_label=old_p.as_posix(),
        head_label=new_p.as_posix(),
    )


def matches_globs(
    rel_path: str,
    include_globs: list[str] | None = None,
    exclude_globs: list[str] | None = None,
) -> bool:
    """Check whether a POSIX relative path matches include/exclude glob filters."""
    normalized = rel_path.replace("\\", "/")
    if include_globs and not any(fnmatch(normalized, pat) for pat in include_globs):
        return False
    return not (exclude_globs and any(fnmatch(normalized, pat) for pat in exclude_globs))


def verify_directories(
    old_dir: str | Path,
    new_dir: str | Path,
    *,
    include_private: bool = False,
    ignore_rules: set[str] | None = None,
    include_globs: list[str] | None = None,
    exclude_globs: list[str] | None = None,
) -> VerificationReport:
    """Recursively compare all Python files across two directories."""
    old_root = Path(old_dir)
    new_root = Path(new_dir)

    old_files = {
        p.relative_to(old_root).as_posix(): p for p in old_root.rglob("*.py") if p.is_file()
    }
    new_files = {
        p.relative_to(new_root).as_posix(): p for p in new_root.rglob("*.py") if p.is_file()
    }

    all_rel = sorted(set(old_files) | set(new_files))
    report = VerificationReport(
        base_label=old_root.as_posix(),
        head_label=new_root.as_posix(),
    )

    for rel in all_rel:
        if not matches_globs(rel, include_globs, exclude_globs):
            continue
        old_src = old_files[rel].read_text(encoding="utf-8") if rel in old_files else ""
        new_src = new_files[rel].read_text(encoding="utf-8") if rel in new_files else ""
        if old_src == new_src:
            continue
        report.files_checked += 1
        old_snap = extract_snapshot(old_src, path=rel)
        new_snap = extract_snapshot(new_src, path=rel)
        report.findings.extend(
            compare_snapshots(
                old_snap,
                new_snap,
                include_private=include_private,
                ignore_rules=ignore_rules,
            )
        )

    return report
