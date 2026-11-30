"""教訓（wisdom）の形式と検査。

教訓は、エージェントが同じ違反を繰り返したあとで書く短い文章で、次に関連する違反が
起きたときに指摘と一緒に渡す。文章はエージェントが書くが、保存する前にここで形式と
タグを検査する。タグ（規則ID・用語・条項ID）が実在するものだけを指していれば、
あとで違反から教訓を機械的にたどれる。

保存先は harness/wisdom.jsonl で、1行が教訓1件の JSON::

    {"id": "W-0001", "rules": ["LAYOUT-NUMBER"], "terms": ["貸出の上限"],
     "clauses": ["L0-1"], "text": "上限の値は掟に書かず、L0-1 を参照する。"}

日時は持たせない。同じ操作から同じファイルができるようにするためで、いつ書かれたかは
バージョン管理の履歴で分かる。
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from harness_lint.findings import Finding, Severity
from harness_lint.patterns import has_bare_number

WISDOM_FILE = "wisdom.jsonl"
MAX_TEXT = 400
FIELDS = ("id", "rules", "terms", "clauses", "text")

_ID = re.compile(r"W-(\d{4,})")
_TAG_FIELDS = ("rules", "terms", "clauses")


@dataclass(frozen=True, slots=True)
class Lesson:
    """教訓1件。line はファイルから読んだときの行番号で、同じ教訓かどうかの比較には使わない。"""

    id: str
    rules: tuple[str, ...]
    terms: tuple[str, ...]
    clauses: tuple[str, ...]
    text: str
    line: int | None = field(default=None, compare=False)

    @property
    def subjects(self) -> frozenset[str]:
        """タグのうち、用語と条項。"""
        return frozenset(self.terms) | frozenset(self.clauses)

    @property
    def number(self) -> int:
        """id の連番の部分。新しい教訓ほど大きい。形が崩れている場合は 0。"""
        match = _ID.fullmatch(self.id)
        return int(match.group(1)) if match else 0

    @property
    def label(self) -> str:
        """表示用の見出し。例: W-0001 [LAYOUT-NUMBER / 貸出の上限・L0-1]"""
        tags = "、".join(self.rules)
        if self.terms or self.clauses:
            tags += " / " + "・".join((*self.terms, *self.clauses))
        return f"{self.id} [{tags}]"

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "rules": list(self.rules),
            "terms": list(self.terms),
            "clauses": list(self.clauses),
            "text": self.text,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)


@dataclass(frozen=True, slots=True)
class Vocabulary:
    """タグとして使える名前。規則は規則の一覧、用語は用語集、条項は仕様から集める。"""

    rules: frozenset[str]
    terms: frozenset[str]
    clauses: frozenset[str]


def _is_names(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) and item for item in value)


def parse_lessons(text: str, file: str = WISDOM_FILE) -> tuple[list[Lesson], list[Finding]]:
    """wisdom.jsonl の本文を読む。形の崩れた行は教訓にせず、指摘として返す。"""
    lessons: list[Lesson] = []
    findings: list[Finding] = []

    def add(rule: str, message: str, line: int) -> None:
        findings.append(Finding(rule, Severity.ERROR, message, file, line))

    # JSON Lines の行の区切りは "\n" だけ。splitlines() は U+2028 などでも分けるので使わない。
    for number, raw in enumerate(text.split("\n"), 1):
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            add("WISDOM-FORMAT", "JSON として読めない（1行に教訓1件を書く）", number)
            continue
        if not isinstance(data, dict) or set(data) != set(FIELDS):
            add("WISDOM-FORMAT", f"項目は {'・'.join(FIELDS)} の5つだけを書く", number)
            continue
        if not isinstance(data["id"], str) or not isinstance(data["text"], str):
            add("WISDOM-FORMAT", "id と text は文字列で書く", number)
            continue
        if not all(_is_names(data[name]) for name in _TAG_FIELDS):
            add("WISDOM-FORMAT", "rules・terms・clauses は、空でない文字列の配列で書く", number)
            continue
        lessons.append(
            Lesson(
                id=data["id"],
                rules=tuple(data["rules"]),
                terms=tuple(data["terms"]),
                clauses=tuple(data["clauses"]),
                text=data["text"],
                line=number,
            )
        )
    return lessons, findings


def check_lessons(
    lessons: Iterable[Lesson], vocabulary: Vocabulary, file: str | None = WISDOM_FILE
) -> list[Finding]:
    """教訓の中身を検査する。形式、タグの実在、文章に値が書かれていないこと。"""
    lessons = list(lessons)
    findings: list[Finding] = []
    seen = Counter(lesson.id for lesson in lessons)

    def add(rule: str, message: str, lesson: Lesson, *subjects: str) -> None:
        findings.append(Finding(rule, Severity.ERROR, message, file, lesson.line, subjects))

    for lesson in lessons:
        if not _ID.fullmatch(lesson.id):
            add("WISDOM-FORMAT", f"id『{lesson.id}』が W-0001 の形になっていない", lesson)
        elif seen[lesson.id] > 1:
            add("WISDOM-FORMAT", f"id『{lesson.id}』が重複している", lesson)
        if not lesson.rules:
            add("WISDOM-FORMAT", f"{lesson.id}: 規則IDが1つも付いていない", lesson)
        if not lesson.text.strip():
            add("WISDOM-FORMAT", f"{lesson.id}: 教訓の文章が空", lesson)
        elif len(lesson.text) > MAX_TEXT or "\n" in lesson.text:
            add(
                "WISDOM-FORMAT",
                f"{lesson.id}: 教訓の文章は改行なしで{MAX_TEXT}字まで（いま{len(lesson.text)}字）",
                lesson,
            )
        for kind, names, known in (
            ("規則", lesson.rules, vocabulary.rules),
            ("用語", lesson.terms, vocabulary.terms),
            ("条項", lesson.clauses, vocabulary.clauses),
        ):
            for name in names:
                if name not in known:
                    add("WISDOM-TAG", f"{lesson.id}: {kind}『{name}』が実在しない", lesson, name)
        if has_bare_number(lesson.text):
            add(
                "WISDOM-NUMBER",
                f"{lesson.id}: 教訓の文章に数値＋単位が書かれている。値は仕様の条項IDで参照する",
                lesson,
            )
    return findings


def next_id(lessons: Iterable[Lesson]) -> str:
    """次に振る id。いまある最大の連番の次。"""
    return f"W-{max((lesson.number for lesson in lessons), default=0) + 1:04d}"


def new_lesson(
    existing: Iterable[Lesson],
    *,
    rules: Iterable[str],
    terms: Iterable[str],
    clauses: Iterable[str],
    text: str,
) -> Lesson:
    """登録しようとしている教訓を組み立てる。同じタグの重複は1つにまとめる。"""
    return Lesson(
        id=next_id(existing),
        rules=tuple(dict.fromkeys(rules)),
        terms=tuple(dict.fromkeys(terms)),
        clauses=tuple(dict.fromkeys(clauses)),
        text=text.strip(),
    )


def select(
    lessons: Iterable[Lesson],
    *,
    rules: Iterable[str] = (),
    terms: Iterable[str] = (),
    clauses: Iterable[str] = (),
) -> list[Lesson]:
    """タグで絞り込む。同じ種類のタグはどれか1つ、違う種類のタグはすべてに合うものを残す。"""
    wanted = (set(rules), set(terms), set(clauses))
    return [
        lesson
        for lesson in lessons
        if all(
            not want or want & set(have)
            for want, have in zip(wanted, (lesson.rules, lesson.terms, lesson.clauses), strict=True)
        )
    ]
