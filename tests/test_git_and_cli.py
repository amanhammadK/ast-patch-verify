from __future__ import annotations

import json
import subprocess
from pathlib import Path

from ast_patch_verify import format_json, format_markdown, format_sarif, verify_git_diff
from ast_patch_verify.cli import main


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.name", "Test Author")
    _git(repo, "config", "user.email", "test@example.com")
    return repo


def test_git_diff_revisions_and_staged_and_worktree(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    pkg = repo / "app"
    pkg.mkdir()
    mod = pkg / "calc.py"
    mod.write_text(
        "def add(a: int | float, b: int = 0) -> int:\n    return int(a + b)\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial")

    # Commit 2: breaking parameter type narrowing + removed default
    mod.write_text(
        "def add(a: int, b: int) -> int:\n    return a + b\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "break add signature")

    rev_report = verify_git_diff(repo, base_ref="HEAD~1", head_ref="HEAD")
    assert rev_report.files_checked == 1
    assert {f.rule_id for f in rev_report.findings} == {"APV007", "APV030"}

    # Working tree change: add bare except
    mod.write_text(
        "def add(a: int, b: int) -> int:\n"
        "    try:\n"
        "        return a + b\n"
        "    except:\n"
        "        return 0\n",
        encoding="utf-8",
    )
    wt_report = verify_git_diff(repo, base_ref="HEAD", head_ref=None)
    assert [f.rule_id for f in wt_report.findings] == ["APV040"]

    # Staged change
    _git(repo, "add", "app/calc.py")
    staged_report = verify_git_diff(repo, base_ref="HEAD", head_ref=None, staged=True)
    assert [f.rule_id for f in staged_report.findings] == ["APV040"]


def test_cli_diff_exit_codes_and_formats(tmp_path: Path, capsys) -> None:
    old_file = tmp_path / "old.py"
    new_file = tmp_path / "new.py"
    old_file.write_text(
        "class Api:\n    @property\n    def token(self) -> str:\n        return 'a'\n",
        encoding="utf-8",
    )
    new_file.write_text(
        "class Api:\n    def token(self) -> str:\n        return 'a'\n",
        encoding="utf-8",
    )

    # Error found -> exit code 1
    rc = main(["diff", str(old_file), str(new_file), "--format", "json"])
    assert rc == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["errors"] == 1
    assert payload["findings"][0]["rule_id"] == "APV010"

    # --fail-on none -> exit code 0
    rc_ok = main(["diff", str(old_file), str(new_file), "--fail-on", "none", "--format", "sarif"])
    assert rc_ok == 0
    sarif = json.loads(capsys.readouterr().out)
    assert sarif["version"] == "2.1.0"
    assert sarif["runs"][0]["tool"]["driver"]["name"] == "ast-patch-verify"
    assert sarif["runs"][0]["results"][0]["ruleId"] == "APV010"
    assert sarif["runs"][0]["results"][0]["level"] == "error"

    # Markdown output to file
    out_md = tmp_path / "report.md"
    rc_md = main(["diff", str(old_file), str(new_file), "--fail-on", "none", "-o", str(out_md)])
    assert rc_md == 0
    md_text = out_md.read_text(encoding="utf-8")
    assert "## AST Patch Verification Report" in md_text
    assert "`APV010`" in md_text


def test_cli_directory_diff_with_globs(tmp_path: Path, capsys) -> None:
    d_old = tmp_path / "v1"
    d_new = tmp_path / "v2"
    (d_old / "pkg").mkdir(parents=True)
    (d_new / "pkg").mkdir(parents=True)
    (d_old / "tests").mkdir(parents=True)
    (d_new / "tests").mkdir(parents=True)

    (d_old / "pkg" / "core.py").write_text("def run(x: int) -> None:\n    pass\n", encoding="utf-8")
    (d_new / "pkg" / "core.py").write_text(
        "def run(x: int, y: int) -> None:\n    pass\n", encoding="utf-8"
    )
    (d_old / "tests" / "test_x.py").write_text("def helper():\n    pass\n", encoding="utf-8")
    (d_new / "tests" / "test_x.py").write_text("", encoding="utf-8")

    rc = main(["diff", str(d_old), str(d_new), "--exclude", "tests/*", "--format", "json"])
    assert rc == 1
    data = json.loads(capsys.readouterr().out)
    assert data["files_checked"] == 1
    assert [f["path"] for f in data["findings"]] == ["pkg/core.py"]


def test_cli_rules_and_error_exit_codes(tmp_path: Path, capsys) -> None:
    rc_rules = main(["rules", "--format", "json"])
    assert rc_rules == 0
    rules_data = json.loads(capsys.readouterr().out)
    assert any(r["rule_id"] == "APV001" for r in rules_data)

    rc_missing = main(["diff", str(tmp_path / "nope1.py"), str(tmp_path / "nope2.py")])
    assert rc_missing == 2
    assert "does not exist" in capsys.readouterr().err

    # Also test git failure on non-repo directory
    non_repo = tmp_path / "not_a_repo"
    non_repo.mkdir()
    rc_git = main(["git", "--repo", str(non_repo)])
    assert rc_git == 2
    assert "error:" in capsys.readouterr().err


def test_report_formatters_empty_report() -> None:
    from ast_patch_verify import VerificationReport

    empty = VerificationReport(files_checked=2, base_label="main", head_label="HEAD")
    md = format_markdown(empty)
    assert "No API breaks or AST regressions detected." in md

    js = json.loads(format_json(empty))
    assert js["summary"]["total"] == 0

    sf = json.loads(format_sarif(empty))
    assert sf["runs"][0]["results"] == []
