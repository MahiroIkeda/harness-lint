"""glossary.md の読み取りと、用語の依存関係の検査。

書式（1語ぶん）::

    ### 用語名
    上位: 親A、親B            ← ルート語は「上位: なし」
    関係型: 親A=is-a、親B=制約  ← 任意。型は RELATION_TYPES の4種
    定義: ...
    出典: ...

「上位」をたどった先が必ずルートで止まること（循環しないこと）を確かめる。
循環があると、用語の定義が互いを前提にした堂々巡りになる。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from harness_lint.findings import Finding, Severity

RELATION_TYPES = ("is-a", "has-a", "制約", "refine")
ROOT_MARKERS = frozenset({"なし", "None", "-", "ルート"})

_HEADING = re.compile(r"^###\s+(.+?)\s*$")
_PARENTS = re.compile(r"^上位[:：]\s*(.+?)\s*$")
_RELATIONS = re.compile(r"^関係型[:：]\s*(.+?)\s*$")
_SEPARATOR = re.compile(r"[、,]")


@dataclass(slots=True)
class Term:
    """用語1語。relations は「親 → 関係型」。型の書き忘れは空文字で持つ。"""

    name: str
    line: int
    parents: list[str] = field(default_factory=list)
    relations: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class Glossary:
    terms: list[Term]

    @property
    def names(self) -> set[str]:
        return {t.name for t in self.terms}

    @property
    def edges(self) -> dict[str, list[str]]:
        """用語 → 上位語のリスト（下位から上位への有向グラフ）。"""
        return {t.name: list(t.parents) for t in self.terms}

    @property
    def roots(self) -> list[str]:
        return [t.name for t in self.terms if not t.parents]

    @property
    def edge_count(self) -> int:
        return sum(len(t.parents) for t in self.terms)

    @property
    def relation_counts(self) -> dict[str, int]:
        """関係型ごとの辺の数。型が1つも付いていなければ空。"""
        counts = dict.fromkeys(RELATION_TYPES, 0)
        for term in self.terms:
            for kind in term.relations.values():
                if kind in counts:
                    counts[kind] += 1
        return counts if any(counts.values()) else {}


def _split(value: str) -> list[str]:
    return [item.strip() for item in _SEPARATOR.split(value) if item.strip()]


def parse_glossary(text: str) -> Glossary:
    """glossary.md の本文から用語と依存関係を取り出す。"""
    terms: list[Term] = []
    current: Term | None = None
    for number, line in enumerate(text.splitlines(), 1):
        if match := _HEADING.match(line):
            current = Term(name=match.group(1).strip(), line=number)
            terms.append(current)
            continue
        if current is None:
            continue
        if match := _PARENTS.match(line):
            value = match.group(1).strip()
            current.parents = [] if value in ROOT_MARKERS else _split(value)
            continue
        if match := _RELATIONS.match(line):
            for item in _split(match.group(1)):
                parent, sep, kind = item.partition("=")
                current.relations[parent.strip()] = kind.strip() if sep else ""
    return Glossary(terms)


def find_cycle(edges: dict[str, list[str]]) -> list[str] | None:
    """有向グラフの循環を1つ見つけ、経路（始点が末尾にもう一度現れる形）で返す。

    深さ優先探索で、探索中の頂点に戻る辺を見つけたら循環とする。
    用語が長く連なっても再帰の上限に当たらないよう、スタックを自前で持つ。
    辺の先が edges に無い頂点（未定義の語）は無視する。未定義は別の規則で報告する。
    """
    unvisited, in_progress, done = 0, 1, 2
    state = dict.fromkeys(edges, unvisited)

    for start in edges:
        if state[start] != unvisited:
            continue
        path = [start]
        pending = [iter(edges[start])]
        state[start] = in_progress
        while pending:
            for nxt in pending[-1]:
                if nxt not in state:
                    continue
                if state[nxt] == in_progress:
                    return [*path[path.index(nxt) :], nxt]
                if state[nxt] == unvisited:
                    state[nxt] = in_progress
                    path.append(nxt)
                    pending.append(iter(edges[nxt]))
                    break
            else:
                state[path.pop()] = done
                pending.pop()
    return None


def check_glossary(glossary: Glossary, file: str = "glossary.md") -> list[Finding]:
    """上位語の参照が解決できること、定義が循環しないことを確かめる。"""
    findings: list[Finding] = []
    known = glossary.names
    for term in glossary.terms:
        for parent in term.parents:
            if parent not in known:
                findings.append(
                    Finding(
                        "GLOSSARY-UNDEFINED",
                        Severity.ERROR,
                        f"「{term.name}」の上位『{parent}』が用語集に定義されていない",
                        file,
                        term.line,
                        (term.name, parent),
                    )
                )
    if cycle := find_cycle(glossary.edges):
        first = next(t for t in glossary.terms if t.name == cycle[0])
        findings.append(
            Finding(
                "GLOSSARY-CYCLE",
                Severity.ERROR,
                "定義が循環している: " + " → ".join(cycle),
                file,
                first.line,
                tuple(dict.fromkeys(cycle)),
            )
        )
    return findings


def check_relations(glossary: Glossary, file: str = "glossary.md") -> list[Finding]:
    """関係型の行を検査する。書くなら上位語と1対1で、型は4種のいずれか。"""
    findings: list[Finding] = []
    any_typed = any(t.relations for t in glossary.terms)
    for term in glossary.terms:
        for parent, kind in term.relations.items():
            if parent not in term.parents:
                findings.append(
                    Finding(
                        "RELATION-PARENT",
                        Severity.ERROR,
                        f"「{term.name}」の関係型が、上位に無い親『{parent}』を参照している",
                        file,
                        term.line,
                        (term.name, parent),
                    )
                )
            if kind not in RELATION_TYPES:
                shown = kind or "（型なし）"
                findings.append(
                    Finding(
                        "RELATION-TYPE",
                        Severity.ERROR,
                        f"「{term.name}」の関係型『{parent}={shown}』は "
                        f"{' / '.join(RELATION_TYPES)} のいずれでもない",
                        file,
                        term.line,
                        (term.name, parent),
                    )
                )
        if any_typed:
            untyped = [p for p in term.parents if p not in term.relations]
            if untyped:
                findings.append(
                    Finding(
                        "RELATION-MISSING",
                        Severity.WARN,
                        f"「{term.name}」の上位に関係型が付いていない: {'、'.join(untyped)}",
                        file,
                        term.line,
                        (term.name, *untyped),
                    )
                )
    return findings


def render_mermaid(glossary: Glossary) -> str:
    """用語の依存グラフを Mermaid で書き出す（下位 --> 上位、ラベルは関係型）。"""
    ids = {t.name: f"T{i}" for i, t in enumerate(glossary.terms)}
    lines = ["graph BT", "  %% 自動生成: harness-lint graph（下位 --> 上位。ラベル=関係型）"]
    lines += [f'  {ids[t.name]}["{t.name}"]' for t in glossary.terms]
    for term in glossary.terms:
        for parent in term.parents:
            if parent not in ids:
                continue
            kind = term.relations.get(parent, "")
            arrow = f"-->|{kind}|" if kind in RELATION_TYPES else "-->"
            lines.append(f"  {ids[term.name]} {arrow} {ids[parent]}")
    if glossary.roots:
        lines.append("  %% ルート（上位なし）: " + "、".join(glossary.roots))
    return "\n".join(lines) + "\n"
