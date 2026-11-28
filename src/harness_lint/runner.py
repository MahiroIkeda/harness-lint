"""検査器をプロジェクトのディレクトリに対して実行し、結果をまとめる。

検査器（layout / glossary / xref / layers）は文字列やデータを受け取る純粋な関数で、
ファイルの場所は知らない。ここでファイルを読み、指摘のファイル名を表示用のパスに直す。
"""

from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path

from harness_lint import glossary as glossary_mod
from harness_lint import layers as layers_mod
from harness_lint import layout as layout_mod
from harness_lint import recall as recall_mod
from harness_lint import recurrence as recurrence_mod
from harness_lint import wisdom as wisdom_mod
from harness_lint import xref as xref_mod
from harness_lint.findings import Finding, Severity, fails, unique
from harness_lint.rules import CHECK_RULES


class Status(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    SKIP = "SKIP"


@dataclass(frozen=True, slots=True)
class Project:
    """検査対象の場所。既定では root/harness と root/spec。"""

    harness_dir: Path
    spec_dir: Path

    @classmethod
    def at(
        cls, root: Path, harness_dir: Path | None = None, spec_dir: Path | None = None
    ) -> Project:
        return cls(harness_dir or root / "harness", spec_dir or root / "spec")

    @property
    def glossary_path(self) -> Path:
        return self.harness_dir / layout_mod.GLOSSARY

    @property
    def xref_path(self) -> Path:
        return self.harness_dir / xref_mod.XREF_FILE

    @property
    def edges_path(self) -> Path:
        return self.spec_dir / layers_mod.EDGES_FILE

    @property
    def wisdom_path(self) -> Path:
        return self.harness_dir / wisdom_mod.WISDOM_FILE


@dataclass(slots=True)
class CheckResult:
    name: str
    status: Status
    findings: list[Finding] = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "status": self.status.value,
            "note": self.note,
            "findings": [f.to_dict() for f in self.findings],
        }


def _display(path: Path) -> str:
    """表示用のパス。カレントディレクトリからの相対にできればそうする。"""
    try:
        return Path(os.path.relpath(path)).as_posix()
    except ValueError:  # Windows でドライブが違う場合
        return path.as_posix()


def _locate(findings: list[Finding], base: Path) -> list[Finding]:
    return [f if f.file is None else replace(f, file=_display(base / f.file)) for f in findings]


def _result(name: str, findings: list[Finding], threshold: Severity, note: str = "") -> CheckResult:
    status = Status.FAIL if fails(findings, threshold) else Status.PASS
    return CheckResult(name, status, findings, note)


def run_lint(
    project: Project,
    threshold: Severity,
    *,
    max_lines: int = layout_mod.DEFAULT_MAX_LINES,
    max_lines_okite: int = layout_mod.DEFAULT_MAX_LINES_OKITE,
) -> CheckResult:
    texts = layout_mod.read_harness(project.harness_dir)
    findings = layout_mod.check_layout(texts, max_lines=max_lines, max_lines_okite=max_lines_okite)
    return _result("lint", _locate(findings, project.harness_dir), threshold)


def load_glossary(project: Project) -> glossary_mod.Glossary | None:
    path = project.glossary_path
    if not path.is_file():
        return None
    return glossary_mod.parse_glossary(path.read_text(encoding="utf-8"))


def run_graph(
    project: Project, threshold: Severity, *, include_resolution: bool = True
) -> CheckResult:
    """関係型を検査する。include_resolution が真なら、上位語の解決と循環も合わせて見る。"""
    glossary = load_glossary(project)
    if glossary is None:
        finding = Finding(
            "LAYOUT-FILE", Severity.ERROR, "必須ファイルがありません", layout_mod.GLOSSARY
        )
        return _result("graph", _locate([finding], project.harness_dir), threshold)
    findings: list[Finding] = []
    if not glossary.terms:
        findings.append(
            Finding(
                "GRAPH-EMPTY",
                Severity.ERROR,
                "「### 用語名」形式の定義が無く、グラフを作れない",
                layout_mod.GLOSSARY,
            )
        )
    if include_resolution:
        findings += glossary_mod.check_glossary(glossary, layout_mod.GLOSSARY)
    findings += glossary_mod.check_relations(glossary, layout_mod.GLOSSARY)
    note = f"用語 {len(glossary.terms)}語 / 参照 {glossary.edge_count}辺"
    note += f" / ルート {len(glossary.roots)}語"
    if typed := glossary.relation_counts:
        note += "（" + "・".join(f"{kind} {count}" for kind, count in typed.items()) + "）"
    return _result("graph", _locate(findings, project.harness_dir), threshold, note)


def run_xref(project: Project, threshold: Severity, id_pattern: str) -> CheckResult:
    missing = xref_mod.missing_spec_files(project.spec_dir)
    if missing:
        findings = [
            Finding("XREF-ENV", Severity.ERROR, "仕様を構成するファイルがありません", _display(p))
            for p in missing
        ]
        return _result("xref", findings, threshold)
    if not project.xref_path.is_file():
        finding = Finding("XREF-ENV", Severity.ERROR, "xref.yaml がありません", xref_mod.XREF_FILE)
        return _result("xref", _locate([finding], project.harness_dir), threshold)
    compiled = re.compile(id_pattern)
    entries = xref_mod.parse_xref(project.xref_path.read_text(encoding="utf-8"))
    spec_ids = xref_mod.collect_spec_ids(project.spec_dir, compiled)
    findings = xref_mod.check_xref(entries, spec_ids, compiled)
    targets = {e.target for e in entries if e.target}
    note = f"参照 {len(entries)}件 / 参照先の条項 {len(targets)}種"
    return _result("xref", _locate(findings, project.harness_dir), threshold, note)


def run_layers(
    project: Project, threshold: Severity, *, edges_path: Path | None = None
) -> CheckResult:
    path = edges_path or project.edges_path
    findings = layers_mod.check_layers(layers_mod.load_spec(path), path.name)
    return _result("layers", _locate(findings, path.parent), threshold)


def run_all(project: Project, threshold: Severity, id_pattern: str) -> list[CheckResult]:
    """4つの検査をまとめて実行する。前提が揃っていない検査は SKIP にする。"""
    results = [
        run_lint(project, threshold),
        # 上位語の解決と循環は lint が報告するので、ここでは重ねて報告しない
        run_graph(project, threshold, include_resolution=False),
    ]
    if xref_mod.is_ready(project.spec_dir, project.xref_path):
        results.append(run_xref(project, threshold, id_pattern))
    else:
        results.append(
            CheckResult("xref", Status.SKIP, note="仕様のディレクトリか xref.yaml の参照が未整備")
        )
    if project.edges_path.is_file():
        results.append(run_layers(project, threshold))
    else:
        results.append(CheckResult("layers", Status.SKIP, note="edges.yaml が無い"))
    for result in results:
        result.findings = unique(result.findings)
    return results


def load_vocabulary(project: Project, id_pattern: str) -> wisdom_mod.Vocabulary:
    """教訓のタグに使える名前を集める。用語は用語集から、条項は仕様の本文と edges.yaml から。"""
    glossary = load_glossary(project)
    clauses: set[str] = set()
    if project.spec_dir.is_dir():
        clauses |= xref_mod.collect_spec_ids(project.spec_dir, re.compile(id_pattern))
    if project.edges_path.is_file():
        nodes = layers_mod.load_spec(project.edges_path).get("nodes") or {}
        clauses |= {str(name) for name in nodes}
    return wisdom_mod.Vocabulary(
        rules=CHECK_RULES,
        terms=frozenset(glossary.names) if glossary is not None else frozenset(),
        clauses=frozenset(clauses),
    )


def load_lessons(project: Project) -> tuple[list[wisdom_mod.Lesson], list[Finding]]:
    """保存済みの教訓を読む。ファイルが無ければ0件。"""
    path = project.wisdom_path
    if not path.is_file():
        return [], []
    return wisdom_mod.parse_lessons(path.read_text(encoding="utf-8"))


def append_lesson(project: Project, lesson: wisdom_mod.Lesson) -> None:
    """教訓を1件、ファイルの末尾に足す。"""
    path = project.wisdom_path
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(lesson.to_json() + "\n")


def run_wisdom(project: Project, threshold: Severity, id_pattern: str) -> CheckResult:
    """保存済みの教訓をすべて検査する。"""
    lessons, findings = load_lessons(project)
    findings += wisdom_mod.check_lessons(lessons, load_vocabulary(project, id_pattern))
    findings.sort(key=lambda f: f.line or 0)
    note = f"教訓 {len(lessons)}件"
    return _result("wisdom", _locate(findings, project.harness_dir), threshold, note)


def load_graph(project: Project) -> recall_mod.Graph:
    """用語集と edges.yaml から、用語・条項のつながりのグラフを作る。無いものは使わない。"""
    glossary = load_glossary(project)
    spec_links: list[tuple[str, str]] = []
    if project.edges_path.is_file():
        spec_links = layers_mod.links(layers_mod.load_spec(project.edges_path))
    return recall_mod.build_graph(glossary.edges if glossary is not None else {}, spec_links)


def state_path(root: Path) -> Path:
    return root / recurrence_mod.STATE_DIR / recurrence_mod.STATE_FILE


def load_state(root: Path) -> recurrence_mod.State:
    """違反の回数の記録を読む。まだ無ければ空。"""
    path = state_path(root)
    if not path.is_file():
        return {}
    return recurrence_mod.from_json(path.read_text(encoding="utf-8"))


def save_state(root: Path, state: recurrence_mod.State) -> None:
    """違反の回数の記録を書く。

    記録は手元だけのものなので、置き場所のディレクトリごとバージョン管理の対象から外す。
    書きかけのファイルを読まれないよう、別名で書いてから置き換える。
    """
    path = state_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    ignore = path.parent / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")
    partial = path.with_suffix(".tmp")
    partial.write_text(recurrence_mod.to_json(state), encoding="utf-8", newline="\n")
    partial.replace(path)


def blocking_findings(results: list[CheckResult], threshold: Severity) -> list[Finding]:
    """threshold 以上の重さの指摘（検査を不合格にしている指摘）。"""
    return [f for r in results for f in r.findings if f.severity.rank >= threshold.rank]


def summarize(results: list[CheckResult]) -> dict[str, int]:
    counts = Counter(f.severity for r in results for f in r.findings)
    return {severity.value: counts.get(severity, 0) for severity in Severity}


def any_failed(results: list[CheckResult]) -> bool:
    return any(r.status is Status.FAIL for r in results)
