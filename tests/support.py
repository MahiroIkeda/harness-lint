"""テストから使う定数と小さな補助関数。"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from harness_lint.findings import Finding

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = REPO_ROOT / "examples" / "library"
SEEDED = REPO_ROOT / "examples" / "seeded"


def rules(findings: Iterable[Finding]) -> set[str]:
    return {f.rule for f in findings}
