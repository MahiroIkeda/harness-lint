"""検査結果の共通の型。

検査器はどれも「入力を受け取り Finding のリストを返す」だけの関数にしてある。
表示・ファイル書き込み・終了コードの決定は呼び出し側（cli / hook）が受け持つ。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum


class Severity(StrEnum):
    """指摘の重さ。

    ERROR: 規約違反。修正が必要。
    GAP:   仕様そのものに空白や衝突がある。書き手（人）の判断が必要で、機械的には埋めない。
    WARN:  確認を促すだけ。終了コードには既定では影響しない。
    """

    ERROR = "ERROR"
    GAP = "GAP"
    WARN = "WARN"

    @property
    def rank(self) -> int:
        return _RANK[self]


_RANK = {Severity.WARN: 0, Severity.GAP: 1, Severity.ERROR: 2}


@dataclass(frozen=True, slots=True)
class Finding:
    """指摘1件。file と line は分かる場合だけ入る。

    subjects は、この指摘に関わる用語・条項・行為の名前。検査器が特定できる場合だけ入れる。
    「同じ用語で同じ違反を繰り返したか」を数える側が使い、合否の判定には使わない。
    """

    rule: str
    severity: Severity
    message: str
    file: str | None = None
    line: int | None = None
    subjects: tuple[str, ...] = ()

    @property
    def location(self) -> str:
        if self.file is None:
            return ""
        return self.file if self.line is None else f"{self.file}:{self.line}"

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["severity"] = self.severity.value
        data["subjects"] = list(self.subjects)
        return data


def fails(findings: list[Finding], threshold: Severity) -> bool:
    """threshold 以上の重さの指摘が1件でもあれば True。"""
    return any(f.severity.rank >= threshold.rank for f in findings)


def unique(findings: list[Finding]) -> list[Finding]:
    """順序を保ったまま重複を除く（複数の検査器が同じ事実を指摘した場合に使う）。"""
    return list(dict.fromkeys(findings))
