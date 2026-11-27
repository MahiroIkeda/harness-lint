"""検査結果の出力形式。

* text   … 人が読む形式
* json   … 他のプログラムやログに渡す形式
* github … GitHub Actions のワークフローコマンド（プルリクエストの該当行に注釈が付く）
"""

from __future__ import annotations

import json

from harness_lint import __version__
from harness_lint.findings import Finding, Severity
from harness_lint.runner import CheckResult, any_failed, summarize

FORMATS = ("text", "json", "github")

_GITHUB_LEVEL = {Severity.ERROR: "error", Severity.GAP: "warning", Severity.WARN: "notice"}


def _summary_line(results: list[CheckResult]) -> str:
    counts = summarize(results)
    return "結果: " + " / ".join(f"{name} {count}件" for name, count in counts.items())


def format_text(results: list[CheckResult]) -> str:
    lines: list[str] = []
    for result in results:
        head = f"[{result.status.value}] {result.name}"
        lines.append(f"{head}  {result.note}" if result.note else head)
        for finding in result.findings:
            where = f"{finding.location}  " if finding.location else ""
            lines.append(f"  {where}{finding.severity.value}  {finding.rule}  {finding.message}")
    lines.append(_summary_line(results))
    return "\n".join(lines)


def format_json(results: list[CheckResult]) -> str:
    payload = {
        "version": __version__,
        "ok": not any_failed(results),
        "summary": summarize(results),
        "checks": [r.to_dict() for r in results],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _escape_data(value: str) -> str:
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_property(value: str) -> str:
    return _escape_data(value).replace(":", "%3A").replace(",", "%2C")


def _github_command(finding: Finding) -> str:
    properties = [f"title={_escape_property(finding.rule)}"]
    if finding.file:
        properties.insert(0, f"file={_escape_property(finding.file)}")
        if finding.line:
            properties.insert(1, f"line={finding.line}")
    level = _GITHUB_LEVEL[finding.severity]
    return f"::{level} {','.join(properties)}::{_escape_data(finding.message)}"


def format_github(results: list[CheckResult]) -> str:
    lines = [_github_command(f) for r in results for f in r.findings]
    lines.append(_summary_line(results))
    return "\n".join(lines)


def render(results: list[CheckResult], fmt: str) -> str:
    if fmt == "json":
        return format_json(results)
    if fmt == "github":
        return format_github(results)
    return format_text(results)
