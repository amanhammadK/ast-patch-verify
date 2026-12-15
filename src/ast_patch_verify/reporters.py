from __future__ import annotations

import json
from typing import Any

from ast_patch_verify.models import RULES, Severity, VerificationReport

_SARIF_SCHEMA = "https://raw.githubusercontent.com/oasis-tcs/sarif-spec/main/sarif-2.1/schema/sarif-schema-2.1.0.json"


def _sarif_level(severity: Severity) -> str:
    return {
        Severity.ERROR: "error",
        Severity.WARNING: "warning",
        Severity.INFO: "note",
    }[severity]


def _escape_md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def format_markdown(report: VerificationReport) -> str:
    """Render a concise Markdown summary and findings table."""
    ordered = report.sorted_findings()
    lines: list[str] = [
        "## AST Patch Verification Report",
        "",
        f"- **Range:** `{report.base_label}` -> `{report.head_label}`",
        f"- **Files checked:** {report.files_checked}",
        (
            f"- **Findings:** {len(ordered)} "
            f"({report.error_count} error(s), {report.warning_count} warning(s), "
            f"{report.info_count} info)"
        ),
        "",
    ]

    if not ordered:
        lines.append("No API breaks or AST regressions detected.")
        return "\n".join(lines) + "\n"

    lines.extend(
        [
            "| Severity | Rule | Location | Symbol | Message |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for finding in ordered:
        loc = f"`{finding.path}:{finding.line}`"
        rule = f"`{finding.rule_id}` ({finding.slug})"
        sym = f"`{_escape_md_cell(finding.symbol)}`"
        msg = _escape_md_cell(finding.message)
        lines.append(f"| {finding.severity.value} | {rule} | {loc} | {sym} | {msg} |")

    return "\n".join(lines) + "\n"


def format_json(report: VerificationReport) -> str:
    """Render the verification report as formatted JSON."""
    return json.dumps(report.to_dict(), indent=2) + "\n"


def format_sarif(report: VerificationReport, version: str = "0.1.0") -> str:
    """Render the verification report in SARIF 2.1.0 format."""
    ordered = report.sorted_findings()
    used_rule_ids = sorted({f.rule_id for f in ordered})

    driver_rules: list[dict[str, Any]] = []
    for rule_id in used_rule_ids:
        spec = RULES[rule_id]
        driver_rules.append(
            {
                "id": spec.rule_id,
                "name": spec.slug,
                "shortDescription": {"text": spec.short_description},
                "fullDescription": {"text": spec.help_text},
                "defaultConfiguration": {"level": _sarif_level(spec.default_severity)},
            }
        )

    results: list[dict[str, Any]] = []
    for finding in ordered:
        result: dict[str, Any] = {
            "ruleId": finding.rule_id,
            "level": _sarif_level(finding.severity),
            "message": {"text": finding.message},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": finding.path},
                        "region": {
                            "startLine": max(1, finding.line),
                            "startColumn": max(1, finding.column),
                        },
                    }
                }
            ],
            "properties": {
                "symbol": finding.symbol,
                "slug": finding.slug,
            },
        }
        if finding.old_detail is not None:
            result["properties"]["old_detail"] = finding.old_detail
        if finding.new_detail is not None:
            result["properties"]["new_detail"] = finding.new_detail
        results.append(result)

    sarif: dict[str, Any] = {
        "$schema": _SARIF_SCHEMA,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "ast-patch-verify",
                        "version": version,
                        "informationUri": "https://github.com/amanhammadK/ast-patch-verify",
                        "rules": driver_rules,
                    }
                },
                "results": results,
            }
        ],
    }
    return json.dumps(sarif, indent=2) + "\n"


def format_report(report: VerificationReport, fmt: str = "markdown", version: str = "0.1.0") -> str:
    """Format a VerificationReport as markdown, json, or sarif."""
    normalized = fmt.lower()
    if normalized == "markdown":
        return format_markdown(report)
    if normalized == "json":
        return format_json(report)
    if normalized == "sarif":
        return format_sarif(report, version=version)
    raise ValueError(f"Unsupported report format: {fmt!r}")
