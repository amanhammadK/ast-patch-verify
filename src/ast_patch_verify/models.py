from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    """Severity level for a verification finding."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"

    @property
    def rank(self) -> int:
        return {
            Severity.INFO: 1,
            Severity.WARNING: 2,
            Severity.ERROR: 3,
        }[self]


class ParamKind(str, Enum):
    """Parameter binding category matching Python's inspect.Parameter."""

    POSITIONAL_ONLY = "positional-only"
    POSITIONAL_OR_KEYWORD = "positional-or-keyword"
    VAR_POSITIONAL = "var-positional"
    KEYWORD_ONLY = "keyword-only"
    VAR_KEYWORD = "var-keyword"


@dataclass(frozen=True)
class RuleSpec:
    """Metadata describing a static verification rule."""

    rule_id: str
    slug: str
    default_severity: Severity
    short_description: str
    help_text: str


RULES: dict[str, RuleSpec] = {
    "APV001": RuleSpec(
        rule_id="APV001",
        slug="symbol-removed",
        default_severity=Severity.ERROR,
        short_description="Public symbol removed",
        help_text="A public module-level function, class, or class method was removed.",
    ),
    "APV002": RuleSpec(
        rule_id="APV002",
        slug="symbol-renamed",
        default_severity=Severity.ERROR,
        short_description="Public symbol renamed",
        help_text=(
            "A public symbol appears to have been renamed without preserving the original name."
        ),
    ),
    "APV003": RuleSpec(
        rule_id="APV003",
        slug="param-removed",
        default_severity=Severity.ERROR,
        short_description="Parameter removed from signature",
        help_text="An existing parameter (*args, **kwargs, or named parameter) was removed.",
    ),
    "APV004": RuleSpec(
        rule_id="APV004",
        slug="param-reordered",
        default_severity=Severity.ERROR,
        short_description="Positional parameters reordered or shifted",
        help_text=(
            "Positional parameters changed order or shifted index, breaking positional callers."
        ),
    ),
    "APV005": RuleSpec(
        rule_id="APV005",
        slug="param-kind-changed",
        default_severity=Severity.ERROR,
        short_description="Parameter kind narrowed",
        help_text=(
            "A parameter changed kind in a backward-incompatible way "
            "(for example, positional-or-keyword to keyword-only or positional-only)."
        ),
    ),
    "APV006": RuleSpec(
        rule_id="APV006",
        slug="param-added-required",
        default_severity=Severity.ERROR,
        short_description="Required parameter added without default",
        help_text="A new parameter without a default value was added to an existing signature.",
    ),
    "APV007": RuleSpec(
        rule_id="APV007",
        slug="param-default-removed",
        default_severity=Severity.ERROR,
        short_description="Parameter default value removed",
        help_text="An optional parameter became required because its default value was removed.",
    ),
    "APV008": RuleSpec(
        rule_id="APV008",
        slug="async-changed",
        default_severity=Severity.ERROR,
        short_description="Function sync/async contract changed",
        help_text="A function or method switched between synchronous def and async def.",
    ),
    "APV010": RuleSpec(
        rule_id="APV010",
        slug="decorator-dropped",
        default_severity=Severity.ERROR,
        short_description="Semantic builtin decorator dropped",
        help_text=(
            "A semantic decorator (@property, @staticmethod, @classmethod, @abstractmethod, "
            "@dataclass, @contextmanager, etc.) was removed."
        ),
    ),
    "APV011": RuleSpec(
        rule_id="APV011",
        slug="custom-decorator-dropped",
        default_severity=Severity.WARNING,
        short_description="Custom decorator dropped",
        help_text="A custom decorator was removed from a public function, method, or class.",
    ),
    "APV020": RuleSpec(
        rule_id="APV020",
        slug="mutable-default",
        default_severity=Severity.WARNING,
        short_description="Mutable default argument introduced",
        help_text=(
            "A mutable default value ([], {}, set(), list(), dict(), etc.) was introduced "
            "in a parameter signature."
        ),
    ),
    "APV030": RuleSpec(
        rule_id="APV030",
        slug="param-type-narrowed",
        default_severity=Severity.ERROR,
        short_description="Parameter type annotation narrowed or incompatible",
        help_text=(
            "A parameter type annotation became strictly narrower or incompatible with the "
            "previous accepted input type."
        ),
    ),
    "APV031": RuleSpec(
        rule_id="APV031",
        slug="return-type-widened",
        default_severity=Severity.ERROR,
        short_description="Return type annotation widened or incompatible",
        help_text=(
            "A return type annotation became wider or incompatible with the previous return type."
        ),
    ),
    "APV040": RuleSpec(
        rule_id="APV040",
        slug="bare-except-added",
        default_severity=Severity.WARNING,
        short_description="Bare except clause added",
        help_text=(
            "A bare 'except:' handler was newly introduced, catching SystemExit and "
            "KeyboardInterrupt."
        ),
    ),
    "APV099": RuleSpec(
        rule_id="APV099",
        slug="syntax-error",
        default_severity=Severity.ERROR,
        short_description="Python syntax error during AST parsing",
        help_text="A file could not be parsed as valid Python source.",
    ),
}


@dataclass(frozen=True)
class SourceLocation:
    """Line and column coordinates within a source file."""

    path: str
    line: int
    column: int = 1


@dataclass(frozen=True)
class DecoratorInfo:
    """Normalized representation of a decorator attached to a symbol."""

    canonical_name: str
    raw_name: str
    raw_source: str
    line: int


@dataclass(frozen=True)
class ParamInfo:
    """Extracted metadata for a single function or method parameter."""

    name: str
    kind: ParamKind
    position: int
    has_default: bool
    default_repr: str | None = None
    is_mutable_default: bool = False
    mutable_default_kind: str | None = None
    annotation_raw: str | None = None
    line: int = 1
    column: int = 1


@dataclass(frozen=True)
class FuncInfo:
    """Extracted metadata for a function or method."""

    name: str
    qualname: str
    is_async: bool
    is_method: bool
    params: tuple[ParamInfo, ...]
    return_annotation_raw: str | None
    decorators: tuple[DecoratorInfo, ...]
    line: int
    column: int
    body_fingerprint: tuple[str, ...] = ()

    def decorator_names(self) -> set[str]:
        return {d.canonical_name for d in self.decorators}


@dataclass(frozen=True)
class ClassInfo:
    """Extracted metadata for a class definition."""

    name: str
    qualname: str
    bases: tuple[str, ...]
    decorators: tuple[DecoratorInfo, ...]
    methods: dict[str, FuncInfo]
    nested_classes: dict[str, ClassInfo]
    line: int
    column: int

    def decorator_names(self) -> set[str]:
        return {d.canonical_name for d in self.decorators}


@dataclass(frozen=True)
class BareExceptInfo:
    """A bare except: clause located inside a qualified scope."""

    scope: str
    line: int
    column: int


@dataclass
class ModuleSnapshot:
    """AST-derived public and structural summary of a Python module."""

    path: str
    functions: dict[str, FuncInfo] = field(default_factory=dict)
    classes: dict[str, ClassInfo] = field(default_factory=dict)
    exports: frozenset[str] | None = None
    bare_excepts: list[BareExceptInfo] = field(default_factory=list)
    syntax_error: str | None = None
    syntax_error_line: int | None = None


@dataclass(frozen=True)
class Finding:
    """A single regression or API compatibility issue detected between revisions."""

    rule_id: str
    slug: str
    severity: Severity
    path: str
    symbol: str
    message: str
    line: int = 1
    column: int = 1
    old_detail: str | None = None
    new_detail: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "rule_id": self.rule_id,
            "slug": self.slug,
            "severity": self.severity.value,
            "path": self.path,
            "symbol": self.symbol,
            "line": self.line,
            "column": self.column,
            "message": self.message,
        }
        if self.old_detail is not None:
            payload["old_detail"] = self.old_detail
        if self.new_detail is not None:
            payload["new_detail"] = self.new_detail
        return payload


@dataclass
class VerificationReport:
    """Aggregated verification result across one or more compared Python modules."""

    findings: list[Finding] = field(default_factory=list)
    files_checked: int = 0
    base_label: str = "before"
    head_label: str = "after"

    @property
    def error_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.WARNING)

    @property
    def info_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == Severity.INFO)

    def has_failure(self, fail_on: str) -> bool:
        if fail_on == "none":
            return False
        threshold = Severity(fail_on).rank
        return any(f.severity.rank >= threshold for f in self.findings)

    def sorted_findings(self) -> list[Finding]:
        return sorted(
            self.findings,
            key=lambda f: (-f.severity.rank, f.path, f.line, f.column, f.rule_id, f.symbol),
        )

    def to_dict(self) -> dict[str, Any]:
        ordered = self.sorted_findings()
        return {
            "base": self.base_label,
            "head": self.head_label,
            "files_checked": self.files_checked,
            "summary": {
                "total": len(ordered),
                "errors": self.error_count,
                "warnings": self.warning_count,
                "info": self.info_count,
            },
            "findings": [f.to_dict() for f in ordered],
        }
