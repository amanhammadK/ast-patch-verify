from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from ast_patch_verify.analyzer import compare_snapshots, matches_globs
from ast_patch_verify.extractor import extract_snapshot
from ast_patch_verify.models import VerificationReport


class GitError(RuntimeError):
    """Raised when a git subprocess invocation fails."""


@dataclass(frozen=True)
class ChangedFile:
    """A changed Python file discovered via `git diff --name-status`."""

    status: str  # A, M, D, R
    old_path: str | None
    new_path: str | None

    @property
    def display_path(self) -> str:
        return self.new_path or self.old_path or "<unknown>"


def _run_git(args: list[str], repo_dir: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError as exc:
        raise GitError("git executable was not found on PATH.") from exc

    if proc.returncode != 0:
        err = proc.stderr.strip() or proc.stdout.strip() or f"exit code {proc.returncode}"
        raise GitError(f"git {' '.join(args)} failed: {err}")
    return proc.stdout


def _git_show_file(repo_dir: Path, ref: str, rel_path: str) -> str:
    """Read a file blob from a git ref (or ':path' for staged index)."""
    spec = f":{rel_path}" if ref == ":index" else f"{ref}:{rel_path}"
    return _run_git(["show", spec], repo_dir)


def _parse_name_status(output: str) -> list[ChangedFile]:
    changed: list[ChangedFile] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split("\t")
        code = parts[0]
        kind = code[0]
        if kind in ("R", "C") and len(parts) >= 3:
            old_p, new_p = parts[1], parts[2]
            if old_p.endswith(".py") or new_p.endswith(".py"):
                changed.append(ChangedFile(status="R", old_path=old_p, new_path=new_p))
        elif kind == "A" and len(parts) >= 2:
            if parts[1].endswith(".py"):
                changed.append(ChangedFile(status="A", old_path=None, new_path=parts[1]))
        elif kind == "D" and len(parts) >= 2:
            if parts[1].endswith(".py"):
                changed.append(ChangedFile(status="D", old_path=parts[1], new_path=None))
        elif kind in ("M", "T") and len(parts) >= 2 and parts[1].endswith(".py"):
            changed.append(ChangedFile(status="M", old_path=parts[1], new_path=parts[1]))
    return changed


def verify_git_diff(
    repo_path: str | Path = ".",
    *,
    base_ref: str = "HEAD~1",
    head_ref: str | None = "HEAD",
    staged: bool = False,
    include_private: bool = False,
    ignore_rules: set[str] | None = None,
    include_globs: list[str] | None = None,
    exclude_globs: list[str] | None = None,
) -> VerificationReport:
    """Compare Python files changed between git revisions, staged index, or working tree."""
    repo_dir = Path(repo_path).resolve()
    top_level = Path(_run_git(["rev-parse", "--show-toplevel"], repo_dir).strip())

    if staged:
        diff_args = ["diff", "--cached", "--name-status", "-M", base_ref]
        head_label = "STAGED"
    elif head_ref is None:
        diff_args = ["diff", "--name-status", "-M", base_ref]
        head_label = "WORKTREE"
    else:
        diff_args = ["diff", "--name-status", "-M", base_ref, head_ref]
        head_label = head_ref

    raw_diff = _run_git(diff_args, top_level)
    changed_files = _parse_name_status(raw_diff)

    report = VerificationReport(
        base_label=base_ref,
        head_label=head_label,
    )

    for item in changed_files:
        target_path = item.display_path
        if not matches_globs(target_path, include_globs, exclude_globs):
            continue

        old_src = ""
        if item.old_path is not None and item.old_path.endswith(".py"):
            old_src = _git_show_file(top_level, base_ref, item.old_path)

        new_src = ""
        if item.new_path is not None and item.new_path.endswith(".py"):
            if staged:
                new_src = _git_show_file(top_level, ":index", item.new_path)
            elif head_ref is None:
                fs_path = top_level / item.new_path
                new_src = fs_path.read_text(encoding="utf-8") if fs_path.exists() else ""
            else:
                new_src = _git_show_file(top_level, head_ref, item.new_path)

        report.files_checked += 1
        old_snap = extract_snapshot(old_src, path=item.old_path or target_path)
        new_snap = extract_snapshot(new_src, path=target_path)
        report.findings.extend(
            compare_snapshots(
                old_snap,
                new_snap,
                include_private=include_private,
                ignore_rules=ignore_rules,
            )
        )

    return report
