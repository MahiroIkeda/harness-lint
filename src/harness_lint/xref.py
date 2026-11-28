"""xref.yaml（ハーネス → 仕様の参照表）の検査。

ハーネスに数値を書かない代わりに、「この掟の値は仕様のこの条項が定める」という
参照を xref.yaml に1件ずつ登録する。ここでは、その参照が実在の条項を指していること、
向きがハーネス → 仕様の一方向であることを確かめる。

xref.yaml は次の平坦な形だけを読む（行番号を指摘に残すため、YAML ライブラリは使わない）::

    entries:
    - from: 掟.md#貸出の上限
      to: L0-1
      note: 上限の冊数
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from harness_lint.findings import Finding, Severity
from harness_lint.layout import HARNESS_FILES

XREF_FILE = "xref.yaml"
DEFAULT_ID_PATTERN = r"L[0-2]-\d+"
SPEC_FILES = (
    "README_構成.md",
    "L0_用語集.md",
    "L0_不変条件.md",
    "L1_機能規定.md",
    "L2_例外規定.md",
    "edges.yaml",
)

_FROM = re.compile(r"^-\s+from[:：]\s*(.+)$")
_FIELD = re.compile(r"^(to|note)[:：]\s*(.+)$")
_HAS_ENTRY = re.compile(r"^\s*-\s*from[:：]", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class XrefEntry:
    """参照1件。source は「ファイル名#アンカー」、target は仕様の条項ID。"""

    source: str
    target: str | None
    note: str | None
    line: int

    @property
    def source_file(self) -> str:
        return self.source.split("#", 1)[0]

    @property
    def anchor(self) -> str:
        _, _, anchor = self.source.partition("#")
        return anchor


def parse_xref(text: str) -> list[XrefEntry]:
    """「- from:」で始まり「to:」「note:」が続く列挙を読む。"""
    raw: list[dict[str, str | int | None]] = []
    for number, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if match := _FROM.match(stripped):
            raw.append({"from": match.group(1).strip(), "to": None, "note": None, "line": number})
            continue
        if (match := _FIELD.match(stripped)) and raw:
            raw[-1][match.group(1)] = match.group(2).strip()
    return [
        XrefEntry(
            source=str(item["from"]),
            target=None if item["to"] is None else str(item["to"]),
            note=None if item["note"] is None else str(item["note"]),
            line=int(item["line"] or 0),
        )
        for item in raw
    ]


def is_ready(spec_dir: Path, xref_path: Path) -> bool:
    """参照の検査を始められる状態か（仕様があり、参照が1件以上登録されている）。"""
    if not spec_dir.is_dir() or not xref_path.is_file():
        return False
    return bool(_HAS_ENTRY.search(xref_path.read_text(encoding="utf-8", errors="replace")))


def missing_spec_files(spec_dir: Path) -> list[Path]:
    """仕様を構成するファイルのうち、存在しないもの。

    ハーネス側のファイルの有無はレイアウト検査（LAYOUT-FILE）が見るので、ここでは見ない。
    """
    return [path for name in SPEC_FILES if not (path := spec_dir / name).is_file()]


def collect_spec_ids(spec_dir: Path, id_pattern: re.Pattern[str]) -> set[str]:
    """仕様のファイル群に現れる条項IDをすべて集める。"""
    ids: set[str] = set()
    for path in sorted(spec_dir.glob("*")):
        if path.is_file() and path.suffix in {".md", ".yaml", ".yml"}:
            ids.update(id_pattern.findall(path.read_text(encoding="utf-8", errors="replace")))
    return ids


def check_xref(
    entries: list[XrefEntry],
    spec_ids: set[str],
    id_pattern: re.Pattern[str],
    file: str = XREF_FILE,
) -> list[Finding]:
    """参照表を検査する。spec_ids は collect_spec_ids の戻り値。"""
    findings: list[Finding] = []
    if not entries:
        return [Finding("XREF-EMPTY", Severity.ERROR, "参照が1件も登録されていない", file)]
    if not spec_ids:
        findings.append(
            Finding(
                "XREF-NO-IDS",
                Severity.WARN,
                f"仕様から条項ID（{id_pattern.pattern}）が1件も見つからない。"
                "--id-pattern が実際のIDの形と合っているか確認する",
                file,
            )
        )
    for entry in entries:
        if entry.source_file not in HARNESS_FILES:
            findings.append(
                Finding(
                    "XREF-DIRECTION",
                    Severity.ERROR,
                    f"from『{entry.source}』がハーネスのファイルではない。"
                    "参照はハーネス → 仕様の向きだけを書く",
                    file,
                    entry.line,
                )
            )
        if not entry.target:
            findings.append(
                Finding(
                    "XREF-NO-TARGET",
                    Severity.ERROR,
                    f"from『{entry.source}』に to が無い",
                    file,
                    entry.line,
                )
            )
        elif not id_pattern.fullmatch(entry.target):
            findings.append(
                Finding(
                    "XREF-PATTERN",
                    Severity.ERROR,
                    f"to『{entry.target}』が条項IDの形（{id_pattern.pattern}）に合わない",
                    file,
                    entry.line,
                    (entry.target,),
                )
            )
        elif spec_ids and entry.target not in spec_ids:
            findings.append(
                Finding(
                    "XREF-DANGLING",
                    Severity.ERROR,
                    f"to『{entry.target}』が仕様に見つからない（存在しない条項への参照）",
                    file,
                    entry.line,
                    (entry.target,),
                )
            )
    return findings


def render_mermaid(entries: list[XrefEntry]) -> str:
    """参照図を Mermaid で書き出す（ハーネスのファイル --> 仕様の条項）。"""
    files = sorted({e.source_file for e in entries})
    targets = sorted({e.target for e in entries if e.target})
    file_ids = {name: f"H{i}" for i, name in enumerate(files)}
    target_ids = {name: f"S{i}" for i, name in enumerate(targets)}
    lines = ["graph LR", "  %% 自動生成: harness-lint xref（ハーネス --> 仕様の条項）"]
    lines += [f'  {file_ids[name]}["{name}"]' for name in files]
    lines += [f'  {target_ids[name]}(["{name}"])' for name in targets]
    for entry in entries:
        if not entry.target:
            continue
        label = f"|{entry.anchor}|" if entry.anchor else ""
        lines.append(f"  {file_ids[entry.source_file]} -->{label} {target_ids[entry.target]}")
    return "\n".join(lines) + "\n"
