"""ハーネス3ファイルのレイアウト規約の検査。

ハーネスは役割ごとに3ファイルに分ける:

* 掟.md         … 規範（〜せよ／〜してはならない）だけ
* constraints.md … 掟の背景・理由・境界事例の判定記録
* glossary.md    … 用語の定義

どこに何を書くかを固定しておくと、同じ内容が複数箇所に散らばって食い違うことを防げる。
"""

from __future__ import annotations

from pathlib import Path

from harness_lint.findings import Finding, Severity
from harness_lint.glossary import check_glossary, parse_glossary
from harness_lint.patterns import has_bare_number, looks_like_definition

OKITE = "掟.md"
CONSTRAINTS = "constraints.md"
GLOSSARY = "glossary.md"
HARNESS_FILES = (OKITE, CONSTRAINTS, GLOSSARY)

DEFAULT_MAX_LINES = 500
DEFAULT_MAX_LINES_OKITE = 150


class HarnessNotFoundError(Exception):
    """ハーネスのディレクトリ自体が無い。規約違反ではなく実行環境の問題として扱う。"""


def read_harness(harness_dir: Path) -> dict[str, str | None]:
    """3ファイルを読む。無いファイルは None。"""
    if not harness_dir.is_dir():
        raise HarnessNotFoundError(f"ハーネスのディレクトリがありません: {harness_dir}")
    texts: dict[str, str | None] = {}
    for name in HARNESS_FILES:
        path = harness_dir / name
        texts[name] = path.read_text(encoding="utf-8") if path.is_file() else None
    return texts


def check_layout(
    texts: dict[str, str | None],
    *,
    max_lines: int = DEFAULT_MAX_LINES,
    max_lines_okite: int = DEFAULT_MAX_LINES_OKITE,
) -> list[Finding]:
    """レイアウト規約に照らして3ファイルを検査する。texts は read_harness の戻り値。"""
    findings: list[Finding] = []

    for name in HARNESS_FILES:
        if texts.get(name) is None:
            findings.append(
                Finding("LAYOUT-FILE", Severity.ERROR, "必須ファイルがありません", name)
            )

    for name in HARNESS_FILES:
        text = texts.get(name)
        if text is None:
            continue
        lines = text.splitlines()
        for number, line in enumerate(lines, 1):
            if has_bare_number(line):
                findings.append(
                    Finding(
                        "LAYOUT-NUMBER",
                        Severity.ERROR,
                        "数値＋単位が書かれている。値は仕様だけが定義し、"
                        f"ハーネスからは条項IDで参照する: {line.strip()[:60]}",
                        name,
                        number,
                    )
                )
        limit = max_lines_okite if name == OKITE else max_lines
        if len(lines) > limit:
            findings.append(
                Finding(
                    "LAYOUT-LENGTH",
                    Severity.ERROR,
                    f"{len(lines)}行あり、上限の{limit}行を超えている。分割するか削る",
                    name,
                )
            )

    glossary_text = texts.get(GLOSSARY)
    if glossary_text is not None:
        glossary = parse_glossary(glossary_text)
        if not glossary.terms:
            findings.append(
                Finding(
                    "GLOSSARY-FORMAT",
                    Severity.WARN,
                    "「### 用語名」形式の定義が1つも見つからない",
                    GLOSSARY,
                )
            )
        findings += check_glossary(glossary, GLOSSARY)

    constraints_text = texts.get(CONSTRAINTS)
    if constraints_text is not None:
        for number, line in enumerate(constraints_text.splitlines(), 1):
            if looks_like_definition(line):
                findings.append(
                    Finding(
                        "LAYOUT-DEFINITION",
                        Severity.WARN,
                        f"用語の定義らしい文がある。定義は glossary.md に書く: {line.strip()[:60]}",
                        CONSTRAINTS,
                        number,
                    )
                )
    return findings
