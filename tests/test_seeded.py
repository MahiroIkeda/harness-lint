"""違反を1つずつ仕込み、狙った規則だけが検出することを確かめる。

合格するサンプルに変異を1つ加え、`harness-lint check` の結果を見る。
検査器が「違反を見逃さない」ことと「関係のない規則が巻き込まれない」ことの両方を確かめる。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from harness_lint.cli import main

Mutation = Callable[[Path], None]


def append(relative: str, text: str) -> Mutation:
    def apply(root: Path) -> None:
        path = root / relative
        path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")

    return apply


def substitute(relative: str, old: str, new: str) -> Mutation:
    def apply(root: Path) -> None:
        path = root / relative
        text = path.read_text(encoding="utf-8")
        assert old in text, f"{relative} に置換対象が無い: {old}"
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    return apply


def edit_edges(change: Callable[[dict], None]) -> Mutation:
    def apply(root: Path) -> None:
        path = root / "spec" / "edges.yaml"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")

    return apply


def _add_overdue_constraint(data: dict) -> None:
    data["nodes"]["L0-3"] = {"layer": 0, "kind": "invariant", "file": "L0_不変条件.md"}
    data["edges"].append(
        {"id": "E8", "type": "CONSTRAINT", "from": "L0-3", "to": "貸出", "effect": "deny"}
    )


def _drop_first_claim(data: dict) -> None:
    data["coverage"]["claims"].pop(0)


def _reverse_first_refines(data: dict) -> None:
    edge = data["edges"][0]
    edge["from"], edge["to"] = edge["to"], edge["from"]


def _dangle_first_edge(data: dict) -> None:
    data["edges"][0]["to"] = "L0-99"


# (テストID, 仕込む違反, 変異, 検出するはずの検査, 検出するはずの規則)
SEEDS: list[tuple[str, str, Mutation, str, set[str]]] = [
    (
        "number-in-okite",
        "掟に値を直接書く",
        append("harness/掟.md", "\n## 五、上限\n\n同時に借りられるのは5冊までとする。\n"),
        "lint",
        {"LAYOUT-NUMBER"},
    ),
    (
        "number-in-glossary",
        "用語集に値を直接書く",
        substitute("harness/glossary.md", "値は仕様が定める。", "限度は5冊。"),
        "lint",
        {"LAYOUT-NUMBER"},
    ),
    (
        "undefined-parent",
        "未定義の語を上位に置く",
        substitute(
            "harness/glossary.md",
            "上位: 資料の状態\n関係型: 資料の状態=is-a",
            "上位: 所在\n関係型: 所在=is-a",
        ),
        "lint",
        {"GLOSSARY-UNDEFINED"},
    ),
    (
        "definition-cycle",
        "用語の定義を循環させる",
        substitute("harness/glossary.md", "### 資料\n上位: なし", "### 資料\n上位: 貸出"),
        "lint",
        {"GLOSSARY-CYCLE"},
    ),
    (
        "okite-too-long",
        "掟を長くしすぎる",
        append("harness/掟.md", "\n".join(["- 補足。"] * 150) + "\n"),
        "lint",
        {"LAYOUT-LENGTH"},
    ),
    (
        "missing-file",
        "必須ファイルを消す",
        lambda root: (root / "harness" / "constraints.md").unlink(),
        "lint",
        {"LAYOUT-FILE"},
    ),
    (
        "unknown-relation-type",
        "4種に無い関係型を使う",
        substitute("harness/glossary.md", "貸出=is-a", "貸出=kind-of"),
        "graph",
        {"RELATION-TYPE"},
    ),
    (
        "relation-to-non-parent",
        "上位に無い親へ関係型を付ける",
        substitute(
            "harness/glossary.md",
            "関係型: 貸出=制約、利用者=has-a",
            "関係型: 貸出=制約、利用者=has-a、予約=制約",
        ),
        "graph",
        {"RELATION-PARENT"},
    ),
    (
        "dangling-xref",
        "存在しない条項を参照する",
        substitute("harness/xref.yaml", "to: L1-1", "to: L1-99"),
        "xref",
        {"XREF-DANGLING"},
    ),
    (
        "reversed-xref",
        "仕様からハーネスへ逆向きに参照する",
        substitute("harness/xref.yaml", "from: 掟.md#三", "from: L1_機能規定.md#貸出"),
        "xref",
        {"XREF-DIRECTION"},
    ),
    (
        "xref-not-an-id",
        "条項IDの形でないものを参照する",
        substitute("harness/xref.yaml", "to: L2-1", "to: 例外規定の第一"),
        "xref",
        {"XREF-PATTERN"},
    ),
    (
        "dangling-edge",
        "存在しない条項へ辺を張る",
        edit_edges(_dangle_first_edge),
        "layers",
        {"R1-DANGLING"},
    ),
    (
        "unscoped-exception",
        "例外が触れていない制約を足す",
        edit_edges(_add_overdue_constraint),
        "layers",
        {"R2-CONFLICT"},
    ),
    (
        "uncovered-cell",
        "到達できるセルの定義を消す",
        edit_edges(_drop_first_claim),
        "layers",
        {"R3-UNCOVERED"},
    ),
    (
        "reversed-refines",
        "詳細化の向きを逆にする",
        edit_edges(_reverse_first_refines),
        "layers",
        {"R4-LAYER"},
    ),
]


def run_check(root: Path, capsys: pytest.CaptureFixture[str], *extra: str) -> tuple[int, dict]:
    code = main(["check", str(root), "--format", "json", *extra])
    return code, json.loads(capsys.readouterr().out)


def test_unmodified_example_passes(library, capsys):
    code, report = run_check(library, capsys)
    assert code == 0
    assert report["ok"] is True
    assert report["summary"] == {"ERROR": 0, "GAP": 0, "WARN": 0}
    assert [c["status"] for c in report["checks"]] == ["PASS"] * 4


@pytest.mark.parametrize(
    ("mutate", "checker", "expected"),
    [pytest.param(m, c, e, id=seed_id) for seed_id, _what, m, c, e in SEEDS],
)
def test_seeded_violation_is_caught_by_the_intended_rule(
    library, capsys, mutate, checker, expected
):
    mutate(library)
    code, report = run_check(library, capsys)

    assert code == 1
    by_name = {c["name"]: c for c in report["checks"]}
    assert {f["rule"] for f in by_name[checker]["findings"]} == expected
    assert by_name[checker]["status"] == "FAIL"
    # 仕込んだ違反と関係のない検査は、巻き込まれずに合格のままである
    others = {name: c["status"] for name, c in by_name.items() if name != checker}
    assert set(others.values()) == {"PASS"}, others


def test_gap_can_be_tolerated_with_fail_on_error(library, capsys):
    edit_edges(_drop_first_claim)(library)
    code, report = run_check(library, capsys, "--fail-on", "error")
    assert code == 0
    assert report["summary"]["GAP"] == 1


def _subjects(report: dict, rule: str) -> list[list[str]]:
    return [f["subjects"] for c in report["checks"] for f in c["findings"] if f["rule"] == rule]


@pytest.mark.parametrize(
    ("seed_id", "rule", "expected"),
    [
        ("number-in-okite", "LAYOUT-NUMBER", []),
        ("undefined-parent", "GLOSSARY-UNDEFINED", ["在架", "所在"]),
        ("dangling-xref", "XREF-DANGLING", ["L1-99"]),
        ("unscoped-exception", "R2-CONFLICT", ["取置き貸出", "L2-1", "L0-3"]),
        ("uncovered-cell", "R3-UNCOVERED", ["在架", "貸出"]),
    ],
)
def test_finding_names_the_terms_and_clauses_it_is_about(library, capsys, seed_id, rule, expected):
    # 指摘には、関わる用語・条項の名前が付く。特定できない違反（値の直書きなど）では空になる
    mutate = next(m for sid, _what, m, _c, _e in SEEDS if sid == seed_id)
    mutate(library)
    _, report = run_check(library, capsys)
    assert _subjects(report, rule) == [expected]
