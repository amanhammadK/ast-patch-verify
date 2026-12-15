"""AST-level Python patch verifier."""

from __future__ import annotations

__version__ = "0.1.0"

from ast_patch_verify.analyzer import (
    compare_snapshots,
    verify_directories,
    verify_files,
    verify_source,
)
from ast_patch_verify.extractor import extract_snapshot
from ast_patch_verify.git_diff import GitError, verify_git_diff
from ast_patch_verify.models import (
    RULES,
    Finding,
    ModuleSnapshot,
    ParamKind,
    RuleSpec,
    Severity,
    VerificationReport,
)
from ast_patch_verify.reporters import format_json, format_markdown, format_report, format_sarif

__all__ = [
    "RULES",
    "Finding",
    "GitError",
    "ModuleSnapshot",
    "ParamKind",
    "RuleSpec",
    "Severity",
    "VerificationReport",
    "__version__",
    "compare_snapshots",
    "extract_snapshot",
    "format_json",
    "format_markdown",
    "format_report",
    "format_sarif",
    "verify_directories",
    "verify_files",
    "verify_git_diff",
    "verify_source",
]
