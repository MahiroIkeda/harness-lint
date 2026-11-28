"""階層化した仕様（edges.yaml）の構造検査と、変更の波及分析。

仕様は L0（用語・不変条件・状態機械）／L1（機能規定）／L2（例外規定）に分け、
条項どうしの関係を edges.yaml に型付きの辺として書く。辺の型は4種:

* REFINES    … 詳細化。子（上の層）が親（下の層）を指す。子は親を破れない
* CONSTRAINT … 制約。条項が行為に着地し、条件付きで禁じる（effect: deny）
* EXCEPTION  … 例外。不変条件を、特定の行為に限って外す（effect: allow）
* REFERS     … 準用

検査する規則:

* R1 参照先  … 辺の from / to / applies_to が、定義済みの条項か行為を指している
* R2 衝突    … 同じ行為に「禁止」と「例外としての許可」が同時に着地し、
               例外がその禁止を overrides に挙げていない（どちらが勝つか未定義）
* R3 被覆    … 到達できる（状態×イベント）のうち、どの条項も帰結を定めていないもの
* R4 層の向き … REFINES は子 → 親の向きだけ。EXCEPTION が外せるのは不変条件だけ

R2 と R3 は仕様そのものの空白なので、重さは ERROR ではなく GAP とする。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from harness_lint.findings import Finding, Severity

EDGES_FILE = "edges.yaml"
NO_EFFECT = "default_no_effect"

Spec = dict[str, Any]


class SpecFormatError(Exception):
    """edges.yaml が読めない、または想定した形になっていない。"""


def load_spec(path: Path) -> Spec:
    """edges.yaml を読む。"""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SpecFormatError(f"{path} がありません") from exc
    except yaml.YAMLError as exc:
        raise SpecFormatError(f"{path} を YAML として読めません: {exc}") from exc
    if not isinstance(data, dict):
        raise SpecFormatError(f"{path} の最上位はマッピングである必要があります")
    return data


def _nodes(spec: Spec) -> dict[str, dict[str, Any]]:
    return spec.get("nodes") or {}


def _actions(spec: Spec) -> dict[str, dict[str, Any] | None]:
    return spec.get("actions") or {}


def _edges(spec: Spec) -> list[dict[str, Any]]:
    return spec.get("edges") or []


def ancestors(action: str, actions: dict[str, dict[str, Any] | None]) -> list[str]:
    """行為の subtype_of をたどった先祖の列（自身を含む）。循環していても止まる。"""
    chain = [action]
    seen = {action}
    current = action
    while True:
        parent = (actions.get(current) or {}).get("subtype_of")
        if not parent or parent in seen:
            return chain
        chain.append(parent)
        seen.add(parent)
        current = parent


def links(spec: Spec) -> list[tuple[str, str]]:
    """条項・行為どうしのつながりを、向きを捨てた対の列で返す。

    辺の from・to・applies_to と、行為の subtype_of を拾う。型や向きは見ない。
    「この条項の近くにある条項や行為」をたどるために使う。
    """
    pairs: list[tuple[str, str]] = []
    for edge in _edges(spec):
        ends = [edge.get(key) for key in ("from", "to", "applies_to")]
        names = [end for end in ends if isinstance(end, str) and end]
        pairs += [(a, b) for index, a in enumerate(names) for b in names[index + 1 :]]
    for name, body in _actions(spec).items():
        parent = (body or {}).get("subtype_of")
        if isinstance(parent, str) and parent:
            pairs.append((str(name), parent))
    return pairs


def check_layers(spec: Spec, file: str = EDGES_FILE) -> list[Finding]:
    """edges.yaml の内容を R1〜R4 で検査する。"""
    nodes, actions, edges = _nodes(spec), _actions(spec), _edges(spec)
    known = set(nodes) | set(actions)
    findings: list[Finding] = []

    def add(rule: str, severity: Severity, message: str, *subjects: object) -> None:
        # subjects は、指摘に関わる条項・行為・状態・イベントの名前。文字列でないものは捨てる
        names = tuple(dict.fromkeys(s for s in subjects if isinstance(s, str) and s))
        findings.append(Finding(rule, severity, message, file, None, names))

    # R1: 参照先が存在するか
    for edge in edges:
        edge_id = edge.get("id", "?")
        for key in ("from", "to"):
            if edge.get(key) not in known:
                add(
                    "R1-DANGLING",
                    Severity.ERROR,
                    f"辺 {edge_id}: {key}={edge.get(key)} が未定義",
                    edge.get("from"),
                    edge.get("to"),
                )
        applies_to = edge.get("applies_to")
        if applies_to and applies_to not in known:
            add(
                "R1-DANGLING",
                Severity.ERROR,
                f"辺 {edge_id}: applies_to={applies_to} が未定義",
                edge.get("from"),
                edge.get("to"),
                applies_to,
            )

    # R4: 型ごとの層の向き
    for edge in edges:
        edge_id, kind = edge.get("id", "?"), edge.get("type")
        src, dst = edge.get("from"), edge.get("to")
        if kind == "REFINES" and src in nodes and dst in nodes:
            src_layer, dst_layer = nodes[src].get("layer", 0), nodes[dst].get("layer", 0)
            if src_layer < dst_layer:
                add(
                    "R4-LAYER",
                    Severity.ERROR,
                    f"辺 {edge_id}: REFINES が親（{src}: L{src_layer}）から"
                    f"子（{dst}: L{dst_layer}）を指している",
                    src,
                    dst,
                )
        if kind == "EXCEPTION" and dst in nodes and nodes[dst].get("kind") != "invariant":
            add(
                "R4-LAYER",
                Severity.ERROR,
                f"辺 {edge_id}: EXCEPTION が外そうとしている {dst} は不変条件ではない",
                src,
                dst,
            )

    # R2: 例外と制約の衝突（行為ごと。上位の行為にかかる制約は下位の行為にも及ぶ）
    for action in actions:
        chain = ancestors(action, actions)
        denies = [
            e
            for e in edges
            if e.get("type") == "CONSTRAINT" and e.get("effect") == "deny" and e.get("to") in chain
        ]
        allows = [
            e
            for e in edges
            if e.get("type") == "EXCEPTION"
            and e.get("effect") == "allow"
            and e.get("applies_to") == action
        ]
        for allow in allows:
            overrides = set(allow.get("overrides") or [])
            for deny in denies:
                if deny.get("from") in overrides:
                    continue
                add(
                    "R2-CONFLICT",
                    Severity.GAP,
                    f"行為「{action}」に、許可（{allow.get('from')}、"
                    f"overrides={sorted(overrides)}）と禁止（{deny.get('from')}: "
                    f"{deny.get('condition', '')}）が同時に着地する。"
                    f"{deny.get('from')} は例外の対象に含まれておらず、どちらが勝つか未定義",
                    action,
                    allow.get("from"),
                    deny.get("from"),
                )

    # R3: 被覆（到達できるセルのうち、条項が帰結を定めていないもの）
    coverage = spec.get("coverage") or {}
    legal = {
        (state, event)
        for event, states in (coverage.get("legal") or {}).items()
        for state in states
    }
    claimed: dict[tuple[str, str], list[str]] = {
        (claim["state"], claim["event"]): claim.get("defined_by") or []
        for claim in coverage.get("claims") or []
    }
    for cell, defined_by in claimed.items():
        if cell not in legal:
            add(
                "R3-COVERAGE",
                Severity.ERROR,
                f"到達できないセル（{cell[0]} × {cell[1]}）を claims が主張している",
                *cell,
            )
        for node in defined_by:
            if node != NO_EFFECT and node not in known:
                add(
                    "R3-COVERAGE",
                    Severity.ERROR,
                    f"セル（{cell[0]} × {cell[1]}）の defined_by に未定義の {node} がある",
                    *cell,
                    node,
                )
    for state, event in sorted(legal - set(claimed)):
        add(
            "R3-UNCOVERED",
            Severity.GAP,
            f"到達できるセル（{state} × {event}）の帰結を定める条項が無い",
            state,
            event,
        )
    return findings


@dataclass(frozen=True, slots=True)
class Impact:
    """ある条項を変更したときの波及先。

    dependents は「波及先 → そこに届いた理由（辺のIDと型）」。
    cells は、定義が影響を受けうる（状態, イベント, 定義している条項）。
    """

    node: str
    dependents: dict[str, str] = field(default_factory=dict)
    cells: list[tuple[str, str, list[str]]] = field(default_factory=list)


def impact(spec: Spec, node: str) -> Impact:
    """node を変更したときに影響を受ける条項・行為・被覆セルを、推移的に列挙する。

    辺を逆向きにたどる幅優先探索。編集の前に実行し、波及先を見てから手を入れる使い方を想定する。
    """
    nodes, actions, edges = _nodes(spec), _actions(spec), _edges(spec)
    if node not in set(nodes) | set(actions):
        raise KeyError(node)

    def direct(target: str) -> list[tuple[str, str]]:
        reached: list[tuple[str, str]] = []
        for edge in edges:
            edge_id, kind = edge.get("id", "?"), edge.get("type")
            # 子 → 親の辺: 親が変われば、指している子に波及する
            if edge.get("to") == target and kind in ("REFINES", "REFERS", "EXCEPTION"):
                reached.append((edge["from"], f"{edge_id}: {kind} → {target}"))
                if kind == "EXCEPTION" and edge.get("applies_to"):
                    reached.append((edge["applies_to"], f"{edge_id}: EXCEPTION の適用先"))
            # 制約の辺: 制約する条項が変われば、制約される行為に波及する
            if edge.get("from") == target and kind == "CONSTRAINT":
                reached.append((edge["to"], f"{edge_id}: CONSTRAINT {target} → {edge['to']}"))
        # 行為の継承: 上位の行為への波及は、下位の行為にも及ぶ
        for name, body in actions.items():
            if (body or {}).get("subtype_of") == target:
                reached.append((name, f"subtype_of {target}"))
        return reached

    dependents: dict[str, str] = {}
    frontier = [node]
    while frontier:
        following: list[str] = []
        for current in frontier:
            for name, reason in direct(current):
                if name != node and name not in dependents:
                    dependents[name] = reason
                    following.append(name)
        frontier = following

    touched = {node, *dependents}
    cells = [
        (claim["state"], claim["event"], list(claim.get("defined_by") or []))
        for claim in (spec.get("coverage") or {}).get("claims") or []
        if touched & set(claim.get("defined_by") or [])
    ]
    return Impact(node=node, dependents=dict(sorted(dependents.items())), cells=cells)
