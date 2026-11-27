from __future__ import annotations

import pytest

from harness_lint.findings import Severity
from harness_lint.layout import (
    CONSTRAINTS,
    GLOSSARY,
    OKITE,
    HarnessNotFoundError,
    check_layout,
    read_harness,
)
from harness_lint.patterns import has_bare_number

from .support import rules

CLEAN = {
    OKITE: "# 掟\n\n## 一、上限を守る\n値は仕様（L0-1）が定める。\n",
    CONSTRAINTS: "# constraints\n\n## 背景\n上限は仕様で決める。\n",
    GLOSSARY: "### 資料\n上位: なし\n定義: 所蔵するもの。\n",
}


def with_change(name: str, text: str | None) -> dict[str, str | None]:
    return {**CLEAN, name: text}


def test_clean_harness_passes():
    assert check_layout(CLEAN) == []


@pytest.mark.parametrize("name", [OKITE, CONSTRAINTS, GLOSSARY])
def test_missing_file_is_an_error(name):
    findings = check_layout(with_change(name, None))
    assert [(f.rule, f.file) for f in findings] == [("LAYOUT-FILE", name)]


@pytest.mark.parametrize(
    "line",
    [
        "貸出は5冊までとする。",
        "貸出期間は１４日間。",
        "予約は 3 件まで。",
        "通知から3日以内に受け取る。",
    ],
)
def test_number_with_unit_is_an_error(line):
    findings = check_layout(with_change(OKITE, CLEAN[OKITE] + line + "\n"))
    assert rules(findings) == {"LAYOUT-NUMBER"}
    assert findings[0].file == OKITE
    assert findings[0].line == 5


@pytest.mark.parametrize(
    "line",
    [
        "（原典: 図書館法 第17条、昭和25年法律第118号）",
        "出典: 2026年版の利用案内 3件",
        "参照: https://example.com/guide/5分でわかる",
        "ISO 704 の第3版による。",
        "値は仕様（L0-1）が定める。",
        "一、利用者の秘密を守る",
    ],
)
def test_citations_years_and_ids_are_not_flagged(line):
    assert not has_bare_number(line)
    assert check_layout(with_change(OKITE, CLEAN[OKITE] + line + "\n")) == []


def test_number_check_covers_all_three_files():
    texts = {name: text + "上限は5冊。\n" for name, text in CLEAN.items()}
    findings = check_layout(texts)
    assert {f.file for f in findings if f.rule == "LAYOUT-NUMBER"} == {OKITE, CONSTRAINTS, GLOSSARY}


def test_okite_has_a_tighter_length_limit():
    long_text = "\n".join(["規範。"] * 151) + "\n"
    assert rules(check_layout(with_change(OKITE, long_text))) == {"LAYOUT-LENGTH"}
    assert check_layout(with_change(CONSTRAINTS, long_text)) == []
    assert check_layout(with_change(OKITE, long_text), max_lines_okite=200) == []


def test_length_limit_for_other_files():
    long_text = "\n".join(["背景。"] * 501) + "\n"
    findings = check_layout(with_change(CONSTRAINTS, long_text))
    assert rules(findings) == {"LAYOUT-LENGTH"}
    assert "501行" in findings[0].message


def test_definition_in_constraints_is_a_warning():
    text = CLEAN[CONSTRAINTS] + "延滞とは、返却期限を過ぎた状態をいう。\n"
    findings = check_layout(with_change(CONSTRAINTS, text))
    assert [(f.rule, f.severity, f.line) for f in findings] == [
        ("LAYOUT-DEFINITION", Severity.WARN, 5)
    ]


def test_glossary_without_terms_is_a_warning():
    findings = check_layout(with_change(GLOSSARY, "# 用語集\n\nまだ何も無い。\n"))
    assert [(f.rule, f.severity) for f in findings] == [("GLOSSARY-FORMAT", Severity.WARN)]


def test_glossary_problems_surface_through_layout():
    text = "### 甲\n上位: 乙\n\n### 乙\n上位: 甲、丙\n"
    assert rules(check_layout(with_change(GLOSSARY, text))) == {
        "GLOSSARY-UNDEFINED",
        "GLOSSARY-CYCLE",
    }


def test_read_harness_reports_missing_directory(tmp_path):
    with pytest.raises(HarnessNotFoundError):
        read_harness(tmp_path / "無い")


def test_read_harness_returns_none_for_missing_files(tmp_path):
    (tmp_path / OKITE).write_text("# 掟\n", encoding="utf-8")
    texts = read_harness(tmp_path)
    assert texts == {OKITE: "# 掟\n", CONSTRAINTS: None, GLOSSARY: None}
