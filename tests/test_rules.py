"""規則IDの一覧が、検査器のコードと docs/rules.md の両方と一致していることを確かめる。"""

from __future__ import annotations

import re

from harness_lint import rules

from .support import REPO_ROOT

RULE_ID = r"[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+"


def test_no_rule_belongs_to_two_groups():
    grouped = rules.LINT_RULES + rules.GRAPH_RULES + rules.XREF_RULES + rules.LAYERS_RULES
    assert len(grouped) == len(set(grouped))


def test_registry_matches_the_rules_written_in_the_checkers():
    # 検査器は規則IDを、指摘を作る呼び出しの最初の引数に文字列で書いている
    in_code: set[str] = set()
    for path in (REPO_ROOT / "src" / "harness_lint").glob("*.py"):
        if path.name == "rules.py":
            continue
        in_code.update(
            re.findall(rf'(?:Finding|add)\(\s*"({RULE_ID})"', path.read_text(encoding="utf-8"))
        )
    assert in_code == set(rules.ALL_RULES)


def test_registry_matches_the_documented_rules():
    text = (REPO_ROOT / "docs" / "rules.md").read_text(encoding="utf-8")
    documented = set(re.findall(rf"^\| `({RULE_ID})` \|", text, flags=re.MULTILINE))
    assert documented == set(rules.ALL_RULES)
