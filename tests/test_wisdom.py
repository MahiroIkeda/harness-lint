"""教訓の登録と検査。

test_seeded.py と同じ流儀で、正しい教訓に変異を1つだけ加え、狙った規則だけが検出することを確かめる。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from harness_lint.cli import main

from .support import EXAMPLE, rules

# 図書館のサンプルに対して、すべての検査に合格する教訓
VALID = {
    "rule": ["LAYOUT-NUMBER"],
    "term": ["貸出の上限"],
    "clause": ["L0-1"],
    "text": "上限の値は掟に書かず、仕様の条項を参照する。",
}


def add_args(root: Path, **changes: object) -> list[str]:
    fields = {**VALID, **changes}
    args = ["wisdom", "add", str(root), "--text", str(fields["text"])]
    for option in ("rule", "term", "clause"):
        for value in fields[option]:  # type: ignore[attr-defined]
            args += [f"--{option}", value]
    return args


def stored(root: Path) -> list[dict]:
    path = root / "harness" / "wisdom.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def write_lessons(root: Path, *lines: str) -> None:
    (root / "harness" / "wisdom.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def lesson_line(**changes: object) -> str:
    lesson = {
        "id": "W-0001",
        "rules": VALID["rule"],
        "terms": VALID["term"],
        "clauses": VALID["clause"],
        "text": VALID["text"],
        **changes,
    }
    return json.dumps(lesson, ensure_ascii=False)


def check(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, dict]:
    code = main(["wisdom", "check", str(root), "--format", "json"])
    return code, json.loads(capsys.readouterr().out)["checks"][0]


def test_valid_lesson_is_stored_with_the_next_id(library, capsys):
    assert main(add_args(library)) == 0
    assert "登録: W-0001 [LAYOUT-NUMBER / 貸出の上限・L0-1]" in capsys.readouterr().out
    assert (
        main(add_args(library, term=[], clause=[], text="値を見つけたら、条項IDに置き換える。"))
        == 0
    )
    assert stored(library) == [
        {
            "id": "W-0001",
            "rules": ["LAYOUT-NUMBER"],
            "terms": ["貸出の上限"],
            "clauses": ["L0-1"],
            "text": "上限の値は掟に書かず、仕様の条項を参照する。",
        },
        {
            "id": "W-0002",
            "rules": ["LAYOUT-NUMBER"],
            "terms": [],
            "clauses": [],
            "text": "値を見つけたら、条項IDに置き換える。",
        },
    ]


def test_same_input_produces_the_same_file(library, tmp_path):
    # 教訓に日時を持たせていないので、同じ操作からは同じファイルができる
    main(add_args(library))
    first = (library / "harness" / "wisdom.jsonl").read_bytes()
    (library / "harness" / "wisdom.jsonl").unlink()
    main(add_args(library))
    assert (library / "harness" / "wisdom.jsonl").read_bytes() == first


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        pytest.param({"rule": ["LAYOUT-NUMBERS"]}, "WISDOM-TAG", id="unknown-rule"),
        pytest.param({"rule": ["WISDOM-TAG"]}, "WISDOM-TAG", id="rule-of-wisdom-itself"),
        pytest.param({"term": ["延滞"]}, "WISDOM-TAG", id="unknown-term"),
        pytest.param({"clause": ["L0-99"]}, "WISDOM-TAG", id="unknown-clause"),
        pytest.param({"rule": []}, "WISDOM-FORMAT", id="no-rule"),
        pytest.param({"text": "  "}, "WISDOM-FORMAT", id="empty-text"),
        pytest.param({"text": "あ" * 401}, "WISDOM-FORMAT", id="too-long"),
        pytest.param({"text": "上限は5冊と覚える。"}, "WISDOM-NUMBER", id="bare-number"),
    ],
)
def test_broken_lesson_is_rejected_by_the_intended_rule_and_not_stored(
    library, capsys, changes, expected
):
    assert main(add_args(library, **changes)) == 1
    out = capsys.readouterr().out
    reported = {rule for rule in ("WISDOM-FORMAT", "WISDOM-TAG", "WISDOM-NUMBER") if rule in out}
    assert reported == {expected}
    assert stored(library) == []


def test_a_clause_that_only_appears_in_edges_yaml_is_a_valid_tag(library):
    # L0-S は既定の条項IDの形（L0-1 など）には合わないが、edges.yaml の条項として実在する
    assert main(add_args(library, clause=["L0-S"])) == 0


def test_check_passes_without_a_wisdom_file(library, capsys):
    code, result = check(library, capsys)
    assert (code, result["status"], result["note"]) == (0, "PASS", "教訓 0件")


def test_check_passes_for_stored_lessons(library, capsys):
    main(add_args(library))
    capsys.readouterr()
    code, result = check(library, capsys)
    assert (code, result["status"], result["note"]) == (0, "PASS", "教訓 1件")


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        pytest.param(["{broken"], {"WISDOM-FORMAT"}, id="not-json"),
        pytest.param(['{"id": "W-0001"}'], {"WISDOM-FORMAT"}, id="missing-fields"),
        pytest.param([lesson_line(note="余分")], {"WISDOM-FORMAT"}, id="extra-field"),
        pytest.param([lesson_line(rules="LAYOUT-NUMBER")], {"WISDOM-FORMAT"}, id="tags-not-a-list"),
        pytest.param([lesson_line(id="1")], {"WISDOM-FORMAT"}, id="malformed-id"),
        pytest.param([lesson_line(), lesson_line()], {"WISDOM-FORMAT"}, id="duplicate-id"),
        pytest.param([lesson_line(terms=["延滞"])], {"WISDOM-TAG"}, id="unknown-term"),
        pytest.param([lesson_line(text="期限は14日間。")], {"WISDOM-NUMBER"}, id="bare-number"),
    ],
)
def test_check_catches_a_broken_file_by_the_intended_rule(library, capsys, lines, expected):
    write_lessons(library, *lines)
    code, result = check(library, capsys)
    assert code == 1
    assert {f["rule"] for f in result["findings"]} == expected
    assert all(f["file"].endswith("harness/wisdom.jsonl") and f["line"] for f in result["findings"])


def test_removing_a_term_from_the_glossary_leaves_a_dangling_tag(library, capsys):
    main(add_args(library))
    capsys.readouterr()
    glossary = library / "harness" / "glossary.md"
    glossary.write_text(
        glossary.read_text(encoding="utf-8").replace("### 貸出の上限", "### 貸出の限度"),
        encoding="utf-8",
    )
    code, result = check(library, capsys)
    assert code == 1
    assert [(f["rule"], f["subjects"]) for f in result["findings"]] == [
        ("WISDOM-TAG", ["貸出の上限"])
    ]


def test_add_refuses_to_append_to_a_broken_file(library, capsys):
    write_lessons(library, "{broken")
    assert main(add_args(library)) == 1
    assert "先に直してください" in capsys.readouterr().err
    assert (library / "harness" / "wisdom.jsonl").read_text(encoding="utf-8") == "{broken\n"


def test_a_broken_wisdom_file_does_not_change_the_result_of_check(library, capsys):
    # 既存の検査（lint / graph / xref / layers）は、教訓のファイルを見ない
    write_lessons(library, "{broken")
    assert main(["check", str(library), "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert [c["name"] for c in report["checks"]] == ["lint", "graph", "xref", "layers"]
    assert [c["status"] for c in report["checks"]] == ["PASS"] * 4


def test_list_filters_by_tag(library, capsys):
    main(add_args(library))
    main(
        add_args(
            library, rule=["GLOSSARY-CYCLE"], term=["貸出"], clause=[], text="上位は一方向に。"
        )
    )
    capsys.readouterr()

    assert main(["wisdom", "list", str(library), "--format", "json"]) == 0
    assert [item["id"] for item in json.loads(capsys.readouterr().out)] == ["W-0001", "W-0002"]

    main(["wisdom", "list", str(library), "--format", "json", "--term", "貸出"])
    assert [item["id"] for item in json.loads(capsys.readouterr().out)] == ["W-0002"]

    main(["wisdom", "list", str(library), "--rule", "LAYOUT-NUMBER", "--term", "貸出"])
    assert capsys.readouterr().out.strip() == "教訓 0件"


def test_checker_reports_only_wisdom_rules():
    from harness_lint.wisdom import Lesson, Vocabulary, check_lessons

    vocabulary = Vocabulary(frozenset({"R1-DANGLING"}), frozenset(), frozenset())
    lesson = Lesson("W-0001", ("R1-DANGLING",), ("未定義",), (), "辺を足す前に条項を定義する。")
    assert rules(check_lessons([lesson], vocabulary)) == {"WISDOM-TAG"}


def test_lessons_shipped_with_the_example_are_valid(capsys):
    assert main(["wisdom", "check", str(EXAMPLE), "--format", "json"]) == 0
    result = json.loads(capsys.readouterr().out)["checks"][0]
    assert result["findings"] == []
    assert result["note"] == "教訓 3件"
