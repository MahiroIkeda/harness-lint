"""同じ違反の繰り返しを数え、教訓の登録が必要かどうかを決める。

「同じ違反」は、規則が同じで、関わる用語か条項も同じものを指す。指摘に付いている名前
（Finding.subjects）のうち、用語集の用語か仕様の条項として実在するものを1つずつ鍵にする。
実在する名前が1つも付いていない違反（値の直書きなど）は、規則だけを鍵にする。

回数は「現れた回数」で数える。前回の検査で無かった違反が現れたら1回で、直るまで何度
検査されても増えない。回数が決めた数（既定は2回）に達した違反が直ったとき、その鍵に
合う教訓がまだ無ければ、登録を求める。

ここにあるのは、状態を受け取って次の状態を返す関数だけで、ファイルは読み書きしない。
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, replace

from harness_lint.findings import Finding
from harness_lint.wisdom import Lesson, Vocabulary

STATE_DIR = ".harness-lint"
STATE_FILE = "state.json"
STATE_VERSION = 1
DEFAULT_AFTER = 2

TERM, CLAUSE = "term", "clause"


@dataclass(frozen=True, slots=True, order=True)
class Key:
    """数える単位。kind は subject が用語（term）か条項（clause）かで、規則だけの鍵では空。"""

    rule: str
    kind: str = ""
    subject: str = ""

    @property
    def label(self) -> str:
        return f"{self.rule} / {self.subject}" if self.subject else self.rule

    def covered_by(self, lesson: Lesson) -> bool:
        """この鍵の違反について書かれた教訓か。規則が同じで、用語・条項もタグに含まれている。"""
        if self.rule not in lesson.rules:
            return False
        return not self.subject or self.subject in lesson.subjects

    def add_command(self, extra_args: Iterable[str] = ()) -> str:
        """この鍵に合う教訓を登録するコマンドの書き方。"""
        parts = ["harness-lint wisdom add", *extra_args, f"--rule {self.rule}"]
        if self.subject:
            parts.append(f"--{self.kind} {self.subject}")
        parts.append('--text "（教訓の文章）"')
        return " ".join(parts)


@dataclass(frozen=True, slots=True)
class Record:
    """鍵ごとの記録。count は現れた回数、open はいま発生中か、dismissed は人が取り下げたか。"""

    count: int = 0
    open: bool = False
    dismissed: bool = False


State = dict[Key, Record]


def keys_of(findings: Iterable[Finding], vocabulary: Vocabulary) -> set[Key]:
    """指摘の集まりを、数える単位の集まりにする。検査の規則でない指摘は数えない。"""
    keys: set[Key] = set()
    for finding in findings:
        if finding.rule not in vocabulary.rules:
            continue
        known = [
            Key(finding.rule, TERM if subject in vocabulary.terms else CLAUSE, subject)
            for subject in finding.subjects
            if subject in vocabulary.terms or subject in vocabulary.clauses
        ]
        keys.update(known or [Key(finding.rule)])
    return keys


def advance(state: State, active: set[Key]) -> State:
    """検査1回ぶんを反映する。新しく現れた違反の回数を1つ増やし、消えた違反を解消済みにする。"""
    following = dict(state)
    for key in active:
        record = state.get(key, Record())
        if not record.open:
            following[key] = replace(record, count=record.count + 1, open=True)
    for key, record in state.items():
        if record.open and key not in active:
            following[key] = replace(record, open=False)
    return following


def pending(
    state: State, lessons: Iterable[Lesson], vocabulary: Vocabulary, after: int = DEFAULT_AFTER
) -> list[Key]:
    """教訓の登録を待っている鍵。繰り返して解消した違反のうち、合う教訓がまだ無いもの。

    用語集や仕様から消えた名前の鍵は、タグとして登録できないので求めない。
    """
    lessons = list(lessons)
    taggable = vocabulary.terms | vocabulary.clauses
    return sorted(
        key
        for key, record in state.items()
        if not record.open
        and not record.dismissed
        and record.count >= after
        and (not key.subject or key.subject in taggable)
        and not any(key.covered_by(lesson) for lesson in lessons)
    )


def dismiss(state: State, key: Key) -> State:
    """人の判断で、この鍵については教訓を求めないことにする。"""
    return {**state, key: replace(state[key], dismissed=True)}


def demand(keys: Iterable[Key], state: State, extra_args: Iterable[str] = ()) -> str:
    """教訓の登録を求める文面。"""
    extra_args = list(extra_args)
    lines = [
        "【教訓の登録が必要です】同じ違反を繰り返したあとで解消しました。"
        "次に同じ違反を避けるための教訓を登録してください。"
    ]
    for key in keys:
        lines.append(f"  {key.label}（{state[key].count}回）")
        lines.append(f"    {key.add_command(extra_args)}")
    lines.append(
        "教訓には、何を見落としたかと、次にどうするかを短く書きます。"
        "--rule・--term・--clause は複数付けられるので、1件の教訓で複数の違反をまとめて扱えます。"
    )
    return "\n".join(lines)


def to_json(state: State) -> str:
    """状態を、鍵の順に並べた JSON にする。同じ状態からは同じ文字列ができる。"""
    failures = [
        {
            "rule": key.rule,
            "kind": key.kind,
            "subject": key.subject,
            "count": record.count,
            "open": record.open,
            "dismissed": record.dismissed,
        }
        for key, record in sorted(state.items())
    ]
    document = {"version": STATE_VERSION, "failures": failures}
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def from_json(text: str) -> State:
    """to_json の逆。読めない内容は、記録が無いものとして扱う（数え直しになるだけで害は無い）。"""
    try:
        document = json.loads(text)
        return {
            Key(str(item["rule"]), str(item["kind"]), str(item["subject"])): Record(
                int(item["count"]), bool(item["open"]), bool(item["dismissed"])
            )
            for item in document["failures"]
        }
    except (ValueError, KeyError, TypeError):
        return {}
