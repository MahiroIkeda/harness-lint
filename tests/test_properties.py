"""性質ベースのテスト。

ほかのテストは、決まった入力に対して決まった結果になることを確かめている。ここでは、
入力をランダムにたくさん作り、どの入力でも成り立つはずの性質を確かめる。

* 用語の循環の検出が、小さなグラフでの総当たりと一致する
* 教訓の取り出しの順番が、ファイルの中の行の順に左右されず、必ず1つに決まる
* 違反の回数が、「現れた回数」という定義どおりに数えられる
* 同じ入力を2回検査すると、同じ結果になる
"""

from __future__ import annotations

from itertools import pairwise

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from harness_lint import recurrence
from harness_lint.glossary import (
    check_glossary,
    check_relations,
    find_cycle,
    parse_glossary,
    render_mermaid,
)
from harness_lint.recall import Query, build_graph, rank
from harness_lint.wisdom import Lesson, parse_lessons

TERMS = ["甲", "乙", "丙", "丁", "戊", "己"]
RULES = ["GLOSSARY-UNDEFINED", "GLOSSARY-CYCLE", "R1-DANGLING"]

terms = st.sampled_from(TERMS)
# 用語 → 上位語。上位語には、定義されていない語（キーに無い語）が混ざることもある
term_graphs = st.dictionaries(terms, st.lists(terms, max_size=3, unique=True), max_size=len(TERMS))


# ---- 用語の循環


def has_cycle_by_brute_force(edges: dict[str, list[str]]) -> bool:
    """循環があるかを、到達できる組をすべて求める素朴な方法で判定する。

    find_cycle とは別の作りにして、答え合わせに使う。
    """
    nodes = list(edges)
    reach = {(a, b) for a in nodes for b in edges[a] if b in edges}
    for middle in nodes:
        for a in nodes:
            for b in nodes:
                if (a, middle) in reach and (middle, b) in reach:
                    reach.add((a, b))
    return any((node, node) in reach for node in nodes)


@given(term_graphs)
@example({"甲": ["甲"]})
@example({"甲": ["乙"], "乙": ["丙"], "丙": ["甲"]})
@example({"甲": ["乙"], "乙": ["未定義"]})
def test_cycle_detection_agrees_with_brute_force(edges):
    assert (find_cycle(edges) is not None) == has_cycle_by_brute_force(edges)


@given(term_graphs)
def test_a_reported_cycle_is_a_real_path_back_to_its_start(edges):
    cycle = find_cycle(edges)
    if cycle is None:
        return
    assert len(cycle) >= 2 and cycle[0] == cycle[-1]
    assert all(later in edges[earlier] for earlier, later in pairwise(cycle))


@given(term_graphs, st.randoms(use_true_random=False))
def test_whether_a_cycle_exists_does_not_depend_on_the_order_of_terms(edges, random):
    names = list(edges)
    random.shuffle(names)
    reordered = {name: edges[name] for name in names}
    assert (find_cycle(reordered) is None) == (find_cycle(edges) is None)


# ---- 教訓の取り出し


@st.composite
def lesson_lists(draw) -> list[Lesson]:
    tags = draw(
        st.lists(
            st.tuples(
                st.sets(st.sampled_from(RULES), min_size=1),
                st.sets(terms, max_size=3),
            ),
            max_size=8,
        )
    )
    return [
        Lesson(
            f"W-{number:04d}", tuple(sorted(rules)), tuple(sorted(subjects)), (), f"教訓{number}"
        )
        for number, (rules, subjects) in enumerate(tags, 1)
    ]


queries = st.builds(
    Query,
    st.frozensets(st.sampled_from(RULES), max_size=2),
    st.frozensets(terms, max_size=2),
)
distance_limits = st.integers(min_value=0, max_value=4)


def shortest_distances(edges: dict[str, list[str]]) -> dict[tuple[str, str], int]:
    """用語どうしの最短の距離を、すべての組について素朴に求める。

    recall.distances とは別の作りにして、答え合わせに使う。グラフに無い語は含まない。
    """
    names = sorted(set(edges) | {parent for parents in edges.values() for parent in parents})
    far = len(names) + 1
    distance = {(a, b): 0 if a == b else far for a in names for b in names}
    for term, parents in edges.items():
        for parent in parents:
            if term != parent:
                distance[term, parent] = distance[parent, term] = 1
    for middle in names:
        for a in names:
            for b in names:
                distance[a, b] = min(distance[a, b], distance[a, middle] + distance[middle, b])
    return distance


def ids(candidates) -> list[str]:
    return [candidate.lesson.id for candidate in candidates]


@given(lesson_lists(), queries, term_graphs, distance_limits, st.randoms(use_true_random=False))
def test_ranking_does_not_depend_on_the_order_of_the_lessons(lessons, query, edges, limit, random):
    graph = build_graph(edges)
    expected = ids(rank(lessons, query, graph, limit))
    shuffled = list(lessons)
    random.shuffle(shuffled)
    assert ids(rank(shuffled, query, graph, limit)) == expected


@given(lesson_lists(), queries, term_graphs, distance_limits)
def test_ranking_is_ordered_by_tier_then_distance_without_duplicates(lessons, query, edges, limit):
    ranked = rank(lessons, query, build_graph(edges), limit)
    keys = [(c.tier, c.distance) for c in ranked]
    assert keys == sorted(keys)
    assert len(set(ids(ranked))) == len(ranked)
    assert set(ids(ranked)) <= {lesson.id for lesson in lessons}


@given(lesson_lists(), queries, term_graphs, distance_limits)
def test_each_lesson_is_ranked_for_the_reason_its_tier_states(lessons, query, edges, limit):
    """階層の定義どおりに分けられ、関係の無い教訓だけが外れる。距離は総当たりの結果と照らす。"""
    distance = shortest_distances(edges)
    ranked = {c.lesson.id: c for c in rank(lessons, query, build_graph(edges), limit)}
    for lesson in lessons:
        same_rule = bool(query.rules & set(lesson.rules))
        same_subject = bool(query.subjects & lesson.subjects)
        nearest = min(
            (
                # 同じ語どうしは、グラフに載っていなくても距離0
                0 if q == tag else distance.get((q, tag), limit + 1)
                for q in query.subjects
                for tag in lesson.subjects
            ),
            default=limit + 1,
        )
        near = nearest <= limit
        if lesson.id not in ranked:
            assert not same_rule and not same_subject and not near
            continue
        candidate = ranked[lesson.id]
        expected_tier = (
            0 if same_rule and same_subject else 1 if same_rule else 2 if same_subject else 3
        )
        assert candidate.tier == expected_tier
        assert candidate.distance == (nearest if near else limit + 1)


@given(lesson_lists(), queries, term_graphs, distance_limits)
def test_looking_further_never_drops_a_lesson(lessons, query, edges, limit):
    graph = build_graph(edges)
    assert set(ids(rank(lessons, query, graph, limit))) <= set(
        ids(rank(lessons, query, graph, limit + 1))
    )


# ---- 違反の回数

KEYS = [
    recurrence.Key("LAYOUT-NUMBER"),
    recurrence.Key("GLOSSARY-UNDEFINED", recurrence.TERM, "甲"),
    recurrence.Key("GLOSSARY-UNDEFINED", recurrence.TERM, "乙"),
    recurrence.Key("XREF-DANGLING", recurrence.CLAUSE, "L0-1"),
]
# 検査のたびに「いま出ている違反」の集まりが1つ決まる。その列
histories = st.lists(st.sets(st.sampled_from(KEYS)), max_size=12)


@given(histories)
def test_a_violation_is_counted_once_each_time_it_appears(history):
    state: recurrence.State = {}
    for active in history:
        state = recurrence.advance(state, active)

    for key in KEYS:
        # 定義: 前の検査で無かった違反が現れた回数
        appearances = sum(
            1
            for index, active in enumerate(history)
            if key in active and (index == 0 or key not in history[index - 1])
        )
        if appearances == 0:
            assert key not in state
        else:
            assert state[key].count == appearances
            assert state[key].open == (key in history[-1])


@given(histories)
def test_the_record_survives_being_written_and_read_back(history):
    state: recurrence.State = {}
    for active in history:
        state = recurrence.advance(state, active)
    assert recurrence.from_json(recurrence.to_json(state)) == state


# ---- 教訓の読み書き

# 教訓の文章。制御文字や行の区切りにあたる文字も含める（書き出すときに1行に収まる）。
# 対にならないサロゲートだけは、UTF-8 のファイルに書けないので除く
lesson_texts = st.text(alphabet=st.characters(exclude_categories=["Cs"]), min_size=1, max_size=40)


@given(st.lists(st.tuples(st.sets(st.sampled_from(RULES), min_size=1), lesson_texts), max_size=5))
def test_lessons_survive_being_written_and_read_back(items):
    lessons = [
        Lesson(f"W-{number:04d}", tuple(sorted(rules)), (), (), text)
        for number, (rules, text) in enumerate(items, 1)
    ]
    written = "".join(lesson.to_json() + "\n" for lesson in lessons)
    read, findings = parse_lessons(written)
    assert findings == []
    assert read == lessons


@pytest.mark.parametrize("separator", ["\u0085", "\u2028", "\u2029"], ids=["NEL", "LS", "PS"])
def test_a_line_separator_inside_a_lesson_does_not_split_it(separator):
    lesson = Lesson("W-0001", ("R1-DANGLING",), (), (), f"前半{separator}後半")
    read, findings = parse_lessons(lesson.to_json() + "\n")
    assert findings == []
    assert read == [lesson]


def test_lessons_separated_by_crlf_are_read_line_by_line():
    first = Lesson("W-0001", ("R1-DANGLING",), (), (), "一つめ")
    second = Lesson("W-0002", ("R1-DANGLING",), (), (), "二つめ")
    read, findings = parse_lessons(first.to_json() + "\r\n" + second.to_json() + "\r\n")
    assert findings == []
    assert read == [first, second]
    assert [lesson.line for lesson in read] == [1, 2]


# ---- 同じ入力には同じ結果


@st.composite
def glossary_texts(draw) -> str:
    """用語集の本文。用語ごとに、上位と関係型をランダムに付ける。"""
    blocks = []
    for name in draw(st.lists(terms, max_size=len(TERMS), unique=True)):
        parents = draw(st.lists(terms, max_size=2, unique=True))
        lines = [f"### {name}", "上位: " + ("、".join(parents) if parents else "なし")]
        typed = draw(st.lists(st.sampled_from(["is-a", "has-a", "制約", "種類"]), max_size=2))
        if parents and typed:
            lines.append(
                "関係型: " + "、".join(f"{p}={k}" for p, k in zip(parents, typed, strict=False))
            )
        lines.append("定義: （省略）")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


@given(glossary_texts())
def test_checking_the_same_glossary_twice_gives_the_same_result(text):
    def run() -> tuple[object, ...]:
        glossary = parse_glossary(text)
        return (
            check_glossary(glossary),
            check_relations(glossary),
            render_mermaid(glossary),
        )

    assert run() == run()


@given(glossary_texts())
def test_the_checker_and_the_brute_force_agree_on_parsed_glossaries(text):
    glossary = parse_glossary(text)
    reported = any(f.rule == "GLOSSARY-CYCLE" for f in check_glossary(glossary))
    assert reported == has_cycle_by_brute_force(glossary.edges)
