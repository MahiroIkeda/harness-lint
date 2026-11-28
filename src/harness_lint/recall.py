"""違反に関係する教訓を取り出し、順番を決める。

違反に関わる規則と、用語・条項（問い合わせ）に対して、教訓を4つの階層に分ける:

* 階層0 … 規則が同じで、用語か条項も重なる
* 階層1 … 規則だけ同じ
* 階層2 … 用語か条項が重なる（規則は別）
* 階層3 … 規則も用語・条項も重ならないが、用語のつながりをたどると近い

「近い」は、用語集の「上位」の辺と、edges.yaml の辺を向きなしでつないだグラフでの距離で測る。

並べる順は、階層 → 距離 → 一致したタグの数（多い順）→ 教訓の連番（新しい順）。
連番は重複しないので、順番は入力の並びによらず1つに決まる。文章の意味は見ない。
意味の近さで並べ替える処理を足す場合は、ここが返す候補の一覧を入力にする。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from harness_lint.findings import Finding
from harness_lint.wisdom import Lesson, Vocabulary

DEFAULT_LIMIT = 3
DEFAULT_DISTANCE = 2

Graph = dict[str, set[str]]


@dataclass(frozen=True, slots=True)
class Query:
    """問い合わせ。いま起きている違反の規則と、それに関わる用語・条項。"""

    rules: frozenset[str]
    subjects: frozenset[str]


@dataclass(frozen=True, slots=True)
class Candidate:
    """取り出した教訓1件と、取り出した理由。

    distance は、問い合わせの用語・条項から教訓のタグまでの最短の距離。
    たどり着けない場合は、打ち切りの距離より1つ大きい値を入れる。
    """

    lesson: Lesson
    tier: int
    distance: int
    matched_rules: tuple[str, ...]
    matched_subjects: tuple[str, ...]
    nearby_subjects: tuple[str, ...]

    def to_dict(self, rank: int) -> dict[str, object]:
        return {
            "rank": rank,
            "tier": self.tier,
            "distance": self.distance,
            "matched_rules": list(self.matched_rules),
            "matched_subjects": list(self.matched_subjects),
            "nearby_subjects": list(self.nearby_subjects),
            **self.lesson.to_dict(),
        }


def query_of(findings: Iterable[Finding], vocabulary: Vocabulary) -> Query:
    """指摘の集まりから問い合わせを作る。実在しない名前は、たどる起点にしない。"""
    findings = [f for f in findings if f.rule in vocabulary.rules]
    taggable = vocabulary.terms | vocabulary.clauses
    return Query(
        rules=frozenset(f.rule for f in findings),
        subjects=frozenset(s for f in findings for s in f.subjects if s in taggable),
    )


def build_graph(
    term_parents: Mapping[str, Iterable[str]], spec_links: Iterable[tuple[str, str]] = ()
) -> Graph:
    """用語のつながりを、向きなしのグラフにする。

    term_parents は用語 → 上位語（Glossary.edges）。
    spec_links は仕様の中のつながり（layers.links）。
    用語集の用語と仕様の行為が同じ名前なら、同じ頂点になる。
    """
    graph: Graph = {}

    def connect(a: str, b: str) -> None:
        if a != b:
            graph.setdefault(a, set()).add(b)
            graph.setdefault(b, set()).add(a)

    for term, parents in term_parents.items():
        for parent in parents:
            connect(term, parent)
    for a, b in spec_links:
        connect(a, b)
    return graph


def distances(graph: Graph, sources: Iterable[str], limit: int) -> dict[str, int]:
    """sources からの最短の距離を、limit まで幅優先でたどって求める。"""
    reached = dict.fromkeys(sources, 0)
    frontier = list(reached)
    for step in range(1, limit + 1):
        following: list[str] = []
        for node in frontier:
            for neighbor in graph.get(node, ()):
                if neighbor not in reached:
                    reached[neighbor] = step
                    following.append(neighbor)
        frontier = following
    return reached


def rank(
    lessons: Iterable[Lesson], query: Query, graph: Graph, max_distance: int = DEFAULT_DISTANCE
) -> list[Candidate]:
    """問い合わせに関係する教訓を、決めた順に並べて返す。関係の無い教訓は含めない。"""
    reached = distances(graph, query.subjects, max_distance)
    unreachable = max_distance + 1
    candidates: list[Candidate] = []
    for lesson in lessons:
        matched_rules = tuple(sorted(query.rules & set(lesson.rules)))
        matched_subjects = tuple(sorted(query.subjects & lesson.subjects))
        within = {s: reached[s] for s in lesson.subjects if s in reached}
        nearest = min(within.values(), default=unreachable)
        nearby = tuple(sorted(s for s, d in within.items() if d == nearest and d > 0))
        if matched_rules and matched_subjects:
            tier = 0
        elif matched_rules:
            tier = 1
        elif matched_subjects:
            tier = 2
        elif within:
            tier = 3
        else:
            continue
        candidates.append(Candidate(lesson, tier, nearest, matched_rules, matched_subjects, nearby))
    return sorted(
        candidates,
        key=lambda c: (
            c.tier,
            c.distance,
            -(len(c.matched_rules) + len(c.matched_subjects)),
            -c.lesson.number,
            c.lesson.id,
        ),
    )


def render(candidates: Iterable[Candidate]) -> str:
    """指摘に添える文面。候補が無ければ空文字。"""
    candidates = list(candidates)
    if not candidates:
        return ""
    lines = [
        f"【関連する教訓】以前、同じような違反のあとで登録された教訓です（{len(candidates)}件）。"
    ]
    lines += [f"  {c.lesson.label}  {c.lesson.text}" for c in candidates]
    return "\n".join(lines)
