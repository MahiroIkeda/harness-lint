from __future__ import annotations

import pytest

from harness_lint.findings import Severity
from harness_lint.glossary import (
    check_glossary,
    check_relations,
    find_cycle,
    parse_glossary,
    render_mermaid,
)

from .support import rules

SAMPLE = """\
# 用語集

### 資料
上位: なし
定義: 図書館が所蔵するもの。

### 雑誌
上位：資料
関係型：資料=is-a
定義: 資料のうち定期的に刊行されるもの。

### 貸出
上位: 資料、 利用者
関係型: 資料=has-a, 利用者=has-a

### 利用者
上位: -
"""


def test_parse_reads_terms_parents_and_relations():
    glossary = parse_glossary(SAMPLE)
    assert [t.name for t in glossary.terms] == ["資料", "雑誌", "貸出", "利用者"]
    assert glossary.edges == {
        "資料": [],
        "雑誌": ["資料"],
        "貸出": ["資料", "利用者"],
        "利用者": [],
    }
    assert glossary.terms[1].relations == {"資料": "is-a"}
    assert glossary.terms[2].relations == {"資料": "has-a", "利用者": "has-a"}
    assert glossary.roots == ["資料", "利用者"]
    assert glossary.edge_count == 3
    assert glossary.relation_counts == {"is-a": 1, "has-a": 2, "制約": 0, "refine": 0}
    assert parse_glossary("### 語\n上位: なし\n").relation_counts == {}


def test_parse_records_heading_line_numbers():
    glossary = parse_glossary(SAMPLE)
    assert [t.line for t in glossary.terms] == [3, 7, 12, 16]


@pytest.mark.parametrize("marker", ["なし", "None", "-", "ルート"])
def test_root_markers_mean_no_parent(marker):
    glossary = parse_glossary(f"### 語\n上位: {marker}\n")
    assert glossary.terms[0].parents == []


def test_lines_before_first_heading_are_ignored():
    assert parse_glossary("上位: 何か\n関係型: 何か=is-a\n").terms == []


@pytest.mark.parametrize(
    ("edges", "expected"),
    [
        ({"a": [], "b": ["a"], "c": ["a", "b"]}, None),
        ({"a": ["a"]}, ["a", "a"]),
        ({"a": ["b"], "b": ["a"]}, ["a", "b", "a"]),
        ({"a": ["b"], "b": ["c"], "c": ["a"]}, ["a", "b", "c", "a"]),
        ({"root": [], "x": ["root", "y"], "y": ["z"], "z": ["y"]}, ["y", "z", "y"]),
        ({"a": ["未定義"]}, None),
    ],
)
def test_find_cycle(edges, expected):
    assert find_cycle(edges) == expected


def test_find_cycle_handles_long_chains_without_recursion_error():
    size = 20_000
    edges = {f"t{i}": [f"t{i + 1}"] for i in range(size)}
    edges[f"t{size}"] = []
    assert find_cycle(edges) is None
    edges[f"t{size}"] = ["t0"]
    cycle = find_cycle(edges)
    assert cycle is not None and cycle[0] == cycle[-1] and len(cycle) == size + 2


def test_diamond_is_not_a_cycle():
    edges = {"top": [], "left": ["top"], "right": ["top"], "bottom": ["left", "right"]}
    assert find_cycle(edges) is None


def test_undefined_parent_is_reported_with_line():
    findings = check_glossary(parse_glossary("### 雑誌\n上位: 資料\n"))
    assert rules(findings) == {"GLOSSARY-UNDEFINED"}
    assert findings[0].severity is Severity.ERROR
    assert findings[0].line == 1
    assert "資料" in findings[0].message


def test_cycle_is_reported_with_path():
    text = "### 甲\n上位: 乙\n\n### 乙\n上位: 丙\n\n### 丙\n上位: 甲\n"
    findings = check_glossary(parse_glossary(text))
    assert rules(findings) == {"GLOSSARY-CYCLE"}
    assert "甲 → 乙 → 丙 → 甲" in findings[0].message


def test_clean_glossary_has_no_findings():
    glossary = parse_glossary(SAMPLE)
    assert check_glossary(glossary) == []
    assert check_relations(glossary) == []


def test_relation_must_refer_to_a_declared_parent():
    text = "### 資料\n上位: なし\n\n### 雑誌\n上位: 資料\n関係型: 資料=is-a、新聞=is-a\n"
    findings = check_relations(parse_glossary(text))
    assert rules(findings) == {"RELATION-PARENT"}


@pytest.mark.parametrize("line", ["関係型: 資料=part-of", "関係型: 資料"])
def test_relation_type_must_be_one_of_four(line):
    text = f"### 資料\n上位: なし\n\n### 雑誌\n上位: 資料\n{line}\n"
    findings = check_relations(parse_glossary(text))
    assert rules(findings) == {"RELATION-TYPE"}


def test_missing_relation_is_only_a_warning_once_typing_has_started():
    untyped = "### 資料\n上位: なし\n\n### 雑誌\n上位: 資料\n"
    assert check_relations(parse_glossary(untyped)) == []

    partly = untyped + "\n### 新聞\n上位: 資料\n関係型: 資料=is-a\n"
    findings = check_relations(parse_glossary(partly))
    assert rules(findings) == {"RELATION-MISSING"}
    assert findings[0].severity is Severity.WARN
    assert "雑誌" in findings[0].message


def test_mermaid_draws_child_to_parent_with_relation_labels():
    diagram = render_mermaid(parse_glossary(SAMPLE))
    lines = diagram.splitlines()
    assert lines[0] == "graph BT"
    assert '  T1["雑誌"]' in lines
    assert "  T1 -->|is-a| T0" in lines
    assert "  T2 -->|has-a| T3" in lines
    assert lines[-1] == "  %% ルート（上位なし）: 資料、利用者"


def test_mermaid_skips_edges_to_undefined_terms():
    diagram = render_mermaid(parse_glossary("### 雑誌\n上位: 資料\n"))
    assert not any(line.startswith("  T0 -->") for line in diagram.splitlines())
