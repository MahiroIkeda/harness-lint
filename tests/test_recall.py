"""違反に関係する教訓の取り出しと、並べる順番。

教訓を1件ずつ違う理由で関係づけ、狙った階層に入ること、決めた順に並ぶこと、
関係の無い教訓が混ざらないことを確かめる。
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from harness_lint.cli import main
from harness_lint.findings import Severity
from harness_lint.hook import WisdomOptions, run_hook
from harness_lint.recall import Query, build_graph, distances, rank
from harness_lint.runner import Project, load_graph
from harness_lint.wisdom import Lesson
from harness_lint.xref import DEFAULT_ID_PATTERN

UNDEFINED, CYCLE = "GLOSSARY-UNDEFINED", "GLOSSARY-CYCLE"


def lesson(number: int, rule: str, *subjects: str) -> Lesson:
    terms = tuple(s for s in subjects if not s.startswith("L"))
    clauses = tuple(s for s in subjects if s.startswith("L"))
    return Lesson(f"W-{number:04d}", (rule,), terms, clauses, f"教訓{number}")


# 違反: 「在架」の上位が未定義。サンプルの用語集では 在架 → 資料の状態 ← 貸出中 とつながっている
QUERY = Query(frozenset({UNDEFINED}), frozenset({"在架"}))
SAME_RULE_SAME_TERM = lesson(1, UNDEFINED, "在架")
SAME_RULE_NO_TERM = lesson(2, UNDEFINED)
SAME_RULE_NEAR_TERM = lesson(3, UNDEFINED, "資料の状態")
OTHER_RULE_SAME_TERM = lesson(4, CYCLE, "在架")
OTHER_RULE_ONE_STEP = lesson(5, CYCLE, "資料の状態")
OTHER_RULE_TWO_STEPS = lesson(6, CYCLE, "貸出中")
OTHER_RULE_FAR_TERM = lesson(7, CYCLE, "利用者")
OTHER_RULE_NO_TERM = lesson(8, "R1-DANGLING")
ALL = [
    SAME_RULE_SAME_TERM,
    SAME_RULE_NO_TERM,
    SAME_RULE_NEAR_TERM,
    OTHER_RULE_SAME_TERM,
    OTHER_RULE_ONE_STEP,
    OTHER_RULE_TWO_STEPS,
    OTHER_RULE_FAR_TERM,
    OTHER_RULE_NO_TERM,
]


@pytest.fixture
def graph(library):
    return load_graph(Project.at(library))


def ids(candidates) -> list[str]:
    return [c.lesson.id for c in candidates]


@pytest.mark.parametrize(
    ("target", "tier", "distance"),
    [
        pytest.param(SAME_RULE_SAME_TERM, 0, 0, id="same-rule-same-term"),
        pytest.param(SAME_RULE_NEAR_TERM, 1, 1, id="same-rule-near-term"),
        pytest.param(SAME_RULE_NO_TERM, 1, 3, id="same-rule-no-term"),
        pytest.param(OTHER_RULE_SAME_TERM, 2, 0, id="other-rule-same-term"),
        pytest.param(OTHER_RULE_ONE_STEP, 3, 1, id="other-rule-one-step-away"),
        pytest.param(OTHER_RULE_TWO_STEPS, 3, 2, id="other-rule-two-steps-away"),
    ],
)
def test_each_lesson_lands_in_the_intended_tier(graph, target, tier, distance):
    (candidate,) = rank([target], QUERY, graph)
    assert (candidate.tier, candidate.distance) == (tier, distance)


@pytest.mark.parametrize(
    "target", [OTHER_RULE_FAR_TERM, OTHER_RULE_NO_TERM], ids=["far", "no-term"]
)
def test_unrelated_lessons_are_left_out(graph, target):
    assert rank([target], QUERY, graph) == []


def test_order_is_tier_then_distance(graph):
    assert ids(rank(ALL, QUERY, graph)) == [
        "W-0001",
        "W-0003",
        "W-0002",
        "W-0004",
        "W-0005",
        "W-0006",
    ]


def test_order_does_not_depend_on_the_order_of_the_file(graph):
    expected = ids(rank(ALL, QUERY, graph))
    shuffled = list(ALL)
    for seed in range(5):
        random.Random(seed).shuffle(shuffled)
        assert ids(rank(shuffled, QUERY, graph)) == expected


def test_ties_are_broken_by_more_matching_tags_then_by_the_newer_lesson(graph):
    query = Query(frozenset({UNDEFINED, CYCLE}), frozenset({"在架", "貸出中"}))
    one_tag_old = lesson(10, UNDEFINED, "在架")
    one_tag_new = lesson(12, UNDEFINED, "在架")
    two_tags = Lesson("W-0011", (UNDEFINED,), ("在架", "貸出中"), (), "教訓11")
    assert ids(rank([one_tag_old, two_tags, one_tag_new], query, graph)) == [
        "W-0011",
        "W-0012",
        "W-0010",
    ]


def test_distance_limit_is_configurable(graph):
    assert ids(rank([OTHER_RULE_ONE_STEP, OTHER_RULE_TWO_STEPS], QUERY, graph, 1)) == ["W-0005"]
    assert rank([OTHER_RULE_ONE_STEP], QUERY, graph, 0) == []
    # 3歩までたどると、在架 → 資料の状態 → 予約済み → 取置き貸出 の先の教訓も届く
    far = lesson(9, CYCLE, "取置き貸出")
    assert rank([far], QUERY, graph, 2) == []
    assert [(c.tier, c.distance) for c in rank([far], QUERY, graph, 3)] == [(3, 3)]


def test_clauses_and_terms_are_connected_through_edges_yaml(graph):
    # edges.yaml: L0-1 は「貸出」を制約し、L2-1 は L0-1 の例外で「取置き貸出」に適用される
    reached = distances(graph, {"L0-1"}, 1)
    assert {"貸出", "取置き貸出", "L2-1"} <= set(reached)
    query = Query(frozenset({"XREF-DANGLING"}), frozenset({"L0-1"}))
    (candidate,) = rank([lesson(1, "R2-CONFLICT", "取置き貸出")], query, graph)
    assert (candidate.tier, candidate.distance, candidate.nearby_subjects) == (
        3,
        1,
        ("取置き貸出",),
    )


def test_a_rule_only_query_finds_lessons_of_that_rule_only(graph):
    query = Query(frozenset({"LAYOUT-NUMBER"}), frozenset())
    lessons = [
        lesson(1, "LAYOUT-NUMBER", "貸出の上限"),
        lesson(2, "LAYOUT-NUMBER"),
        lesson(3, CYCLE, "貸出"),
    ]
    assert ids(rank(lessons, query, graph)) == ["W-0002", "W-0001"]


def test_graph_is_undirected_and_ignores_self_links():
    graph = build_graph({"子": ["親"], "親": []}, [("親", "条項"), ("条項", "条項")])
    assert graph == {"子": {"親"}, "親": {"子", "条項"}, "条項": {"親"}}


# ---- フックでの当て込み


def hook(root: Path, wisdom: WisdomOptions | None, **kwargs) -> tuple[int, str]:
    text = json.dumps({"tool_input": {"file_path": str(root / "harness" / "glossary.md")}})
    return run_hook(
        text,
        Project.at(root),
        root,
        threshold=Severity.ERROR,
        id_pattern=DEFAULT_ID_PATTERN,
        wisdom=wisdom,
        **kwargs,
    )


def break_term(root: Path) -> None:
    path = root / "harness" / "glossary.md"
    old = "### 在架\n上位: 資料の状態\n関係型: 資料の状態=is-a"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, "### 在架\n上位: 所在\n関係型: 所在=is-a"), encoding="utf-8")


def register(root: Path, rule: str, *terms: str, text: str) -> None:
    args = ["wisdom", "add", str(root), "--rule", rule, "--text", text]
    for term in terms:
        args += ["--term", term]
    assert main(args) == 0


def test_related_lessons_are_attached_to_the_findings(library):
    register(library, UNDEFINED, "在架", text="上位に置く語は、先に用語集で定義する。")
    register(library, "R1-DANGLING", text="辺を足す前に、条項を定義する。")
    break_term(library)
    code, message = hook(library, WisdomOptions())
    assert code == 2
    findings, _, attached = message.partition("\n【関連する教訓】")
    assert findings.startswith("【ハーネス検査 FAIL】") and "GLOSSARY-UNDEFINED" in findings
    assert "W-0001 [GLOSSARY-UNDEFINED / 在架]  上位に置く語は、先に用語集で定義する。" in attached
    assert "W-0002" not in attached


def test_findings_are_reported_exactly_as_before(library):
    register(library, UNDEFINED, "在架", text="上位に置く語は、先に用語集で定義する。")
    break_term(library)
    _, with_wisdom = hook(library, WisdomOptions())
    _, without = hook(library, None)
    assert with_wisdom.startswith(without + "\n【関連する教訓】")
    # 関係する教訓が無ければ、文面は教訓の仕組みを使わないときと同じ
    (library / "harness" / "wisdom.jsonl").unlink()
    assert hook(library, WisdomOptions()) == (2, without)


def test_the_number_of_attached_lessons_is_limited(library, tmp_path):
    for number in range(1, 6):
        register(library, UNDEFINED, "在架", text=f"教訓その{number}。")
    break_term(library)
    log = tmp_path / "checks.jsonl"

    _, message = hook(library, WisdomOptions(), log_path=log)
    assert [f"W-000{n}" in message for n in range(1, 6)] == [False, False, True, True, True]
    assert "（3件）" in message

    _, message = hook(library, WisdomOptions(limit=1), log_path=log)
    assert "W-0005" in message and "W-0004" not in message

    _, message = hook(library, WisdomOptions(limit=0), log_path=log)
    assert "【関連する教訓】" not in message

    attached = [
        json.loads(line)["lessons_attached"] for line in log.read_text("utf-8").splitlines()
    ]
    assert attached == [["W-0005", "W-0004", "W-0003"], ["W-0005"], []]


# ---- 候補の出力（並べ替えの処理をつなぐための差し込み口）


def candidates(root: Path, capsys: pytest.CaptureFixture[str], *options: str) -> dict:
    assert main(["wisdom", "candidates", str(root), "--format", "json", *options]) == 0
    return json.loads(capsys.readouterr().out)


def test_candidates_are_printed_as_json_with_the_reason_for_each(library, capsys):
    register(library, UNDEFINED, "在架", text="上位に置く語は、先に用語集で定義する。")
    register(library, CYCLE, "貸出中", text="上位は一方向にたどれるようにする。")
    register(library, "R1-DANGLING", text="辺を足す前に、条項を定義する。")
    capsys.readouterr()

    report = candidates(library, capsys, "--rule", UNDEFINED, "--term", "在架")
    assert report["query"] == {"rules": [UNDEFINED], "subjects": ["在架"]}
    assert report["max_distance"] == 2
    assert report["candidates"] == [
        {
            "rank": 1,
            "tier": 0,
            "distance": 0,
            "matched_rules": [UNDEFINED],
            "matched_subjects": ["在架"],
            "nearby_subjects": [],
            "id": "W-0001",
            "rules": [UNDEFINED],
            "terms": ["在架"],
            "clauses": [],
            "text": "上位に置く語は、先に用語集で定義する。",
        },
        {
            "rank": 2,
            "tier": 3,
            "distance": 2,
            "matched_rules": [],
            "matched_subjects": [],
            "nearby_subjects": ["貸出中"],
            "id": "W-0002",
            "rules": [CYCLE],
            "terms": ["貸出中"],
            "clauses": [],
            "text": "上位は一方向にたどれるようにする。",
        },
    ]

    assert [
        c["id"] for c in candidates(library, capsys, "--term", "在架", "--limit", "1")["candidates"]
    ] == ["W-0001"]
    narrow = candidates(library, capsys, "--term", "在架", "--wisdom-distance", "1")
    assert [c["id"] for c in narrow["candidates"]] == ["W-0001"]


def test_candidates_can_be_asked_for_the_current_violations(library, capsys):
    register(library, UNDEFINED, "在架", text="上位に置く語は、先に用語集で定義する。")
    capsys.readouterr()
    assert candidates(library, capsys, "--from-check")["candidates"] == []
    break_term(library)
    report = candidates(library, capsys, "--from-check")
    assert report["query"] == {"rules": [UNDEFINED], "subjects": ["在架"]}
    assert [c["id"] for c in report["candidates"]] == ["W-0001"]


def test_candidates_text_output(library, capsys):
    register(library, UNDEFINED, "在架", text="上位は先に定義する。")
    capsys.readouterr()
    assert main(["wisdom", "candidates", str(library), "--rule", UNDEFINED]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "1. （階層1・距離3）W-0001 [GLOSSARY-UNDEFINED / 在架]  上位は先に定義する。",
        "候補 1件",
    ]
