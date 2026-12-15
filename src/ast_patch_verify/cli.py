from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from ast_patch_verify import __version__
from ast_patch_verify.analyzer import verify_directories, verify_files
from ast_patch_verify.git_diff import GitError, verify_git_diff
from ast_patch_verify.models import RULES, VerificationReport
from ast_patch_verify.reporters import format_report


def _parse_ignore(values: list[str] | None) -> set[str]:
    if not values:
        return set()
    ignored: set[str] = set()
    for item in values:
        for part in item.split(","):
            cleaned = part.strip()
            if cleaned:
                ignored.add(cleaned)
    return ignored


def _add_common_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-f",
        "--format",
        choices=("markdown", "json", "sarif"),
        default="markdown",
        help="Output report format (default: markdown).",
    )
    parser.add_argument(
        "--fail-on",
        choices=("error", "warning", "info", "none"),
        default="error",
        help="Exit with code 1 if any finding reaches this severity (default: error).",
    )
    parser.add_argument(
        "--include-private",
        action="store_true",
        help="Also verify private symbols whose names start with an underscore.",
    )
    parser.add_argument(
        "--ignore",
        action="append",
        metavar="RULE",
        help="Rule ID or slug to ignore (repeatable or comma-separated).",
    )
    parser.add_argument(
        "--include",
        action="append",
        metavar="GLOB",
        help="Only check files matching this POSIX glob pattern (repeatable).",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        metavar="GLOB",
        help="Skip files matching this POSIX glob pattern (repeatable).",
    )
    parser.add_argument(
        "-o",
        "--output",
        metavar="PATH",
        help="Write the formatted report to a file instead of stdout.",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ast-patch-verify",
        description=(
            "AST-level Python patch verifier that detects unintended API breaks, "
            "signature drift, dropped decorators, mutable defaults, narrowed types, "
            "and newly added bare except clauses."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # diff subcommand
    diff_parser = subparsers.add_parser(
        "diff",
        help="Compare two Python files or two directories at the AST level.",
    )
    diff_parser.add_argument("old_path", help="Base Python file or directory.")
    diff_parser.add_argument("new_path", help="Updated Python file or directory.")
    _add_common_flags(diff_parser)

    # git subcommand
    git_parser = subparsers.add_parser(
        "git",
        help="Compare Python modules changed across git revisions, staged index, or working tree.",
    )
    git_parser.add_argument(
        "base_ref",
        nargs="?",
        default=None,
        help="Base git revision (default: HEAD~1, or HEAD when using --staged/--worktree).",
    )
    git_parser.add_argument(
        "head_ref",
        nargs="?",
        default=None,
        help="Target git revision (default: HEAD unless --staged or --worktree is set).",
    )
    git_parser.add_argument(
        "--repo",
        default=".",
        help="Path to the git repository (default: current working directory).",
    )
    mode_group = git_parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--staged",
        action="store_true",
        help="Compare base_ref (default: HEAD) against the staged git index.",
    )
    mode_group.add_argument(
        "--worktree",
        action="store_true",
        help="Compare base_ref (default: HEAD) against the current working tree.",
    )
    _add_common_flags(git_parser)

    # rules subcommand
    rules_parser = subparsers.add_parser(
        "rules",
        help="List all built-in AST verification rules.",
    )
    rules_parser.add_argument(
        "-f",
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output format for rule catalog (default: markdown).",
    )

    return parser


def _emit_output(text: str, output_path: str | None) -> None:
    if output_path:
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def _handle_rules(fmt: str) -> int:
    ordered = sorted(RULES.values(), key=lambda r: r.rule_id)
    if fmt == "json":
        payload = [
            {
                "rule_id": r.rule_id,
                "slug": r.slug,
                "severity": r.default_severity.value,
                "short_description": r.short_description,
                "help_text": r.help_text,
            }
            for r in ordered
        ]
        sys.stdout.write(json.dumps(payload, indent=2) + "\n")
        return 0

    lines = [
        "| Rule ID | Slug | Default Severity | Description |",
        "| --- | --- | --- | --- |",
    ]
    for r in ordered:
        lines.append(
            f"| `{r.rule_id}` | `{r.slug}` | {r.default_severity.value} | {r.short_description} |"
        )
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


def _handle_diff(args: argparse.Namespace) -> VerificationReport:
    old_p = Path(args.old_path)
    new_p = Path(args.new_path)

    if not old_p.exists():
        raise FileNotFoundError(f"Base path does not exist: {old_p}")
    if not new_p.exists():
        raise FileNotFoundError(f"Head path does not exist: {new_p}")
    if old_p.is_dir() != new_p.is_dir():
        raise ValueError("Both paths must be files or both paths must be directories.")

    ignore = _parse_ignore(args.ignore)
    if old_p.is_dir():
        return verify_directories(
            old_p,
            new_p,
            include_private=args.include_private,
            ignore_rules=ignore,
            include_globs=args.include,
            exclude_globs=args.exclude,
        )
    return verify_files(
        old_p,
        new_p,
        include_private=args.include_private,
        ignore_rules=ignore,
    )


def _handle_git(args: argparse.Namespace) -> VerificationReport:
    if args.staged or args.worktree:
        base_ref = args.base_ref or "HEAD"
        head_ref = None
    else:
        base_ref = args.base_ref or "HEAD~1"
        head_ref = args.head_ref or "HEAD"

    return verify_git_diff(
        args.repo,
        base_ref=base_ref,
        head_ref=head_ref,
        staged=args.staged,
        include_private=args.include_private,
        ignore_rules=_parse_ignore(args.ignore),
        include_globs=args.include,
        exclude_globs=args.exclude,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "rules":
        return _handle_rules(args.format)

    try:
        if args.command == "diff":
            report = _handle_diff(args)
        elif args.command == "git":
            report = _handle_git(args)
        else:
            parser.error(f"Unknown command: {args.command}")
            return 2
    except (FileNotFoundError, ValueError, GitError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 2

    rendered = format_report(report, fmt=args.format, version=__version__)
    _emit_output(rendered, args.output)
    return 1 if report.has_failure(args.fail_on) else 0


if __name__ == "__main__":
    raise SystemExit(main())
