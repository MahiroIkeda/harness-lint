"""規則IDの一覧。

規則IDは各検査器が指摘を作るときに文字列で書いている。ここには、その全体を
検査の種類ごとにまとめて置く。「この規則IDは実在するか」を確かめる側（教訓のタグの検査など）は
ここを見る。一覧が検査器や docs/rules.md とずれていないことは、テストで確かめている。
"""

from __future__ import annotations

LINT_RULES = (
    "LAYOUT-FILE",
    "LAYOUT-NUMBER",
    "LAYOUT-LENGTH",
    "LAYOUT-DEFINITION",
    "GLOSSARY-FORMAT",
    "GLOSSARY-UNDEFINED",
    "GLOSSARY-CYCLE",
)
GRAPH_RULES = (
    "GRAPH-EMPTY",
    "RELATION-PARENT",
    "RELATION-TYPE",
    "RELATION-MISSING",
)
XREF_RULES = (
    "XREF-ENV",
    "XREF-EMPTY",
    "XREF-DIRECTION",
    "XREF-NO-TARGET",
    "XREF-PATTERN",
    "XREF-DANGLING",
    "XREF-NO-IDS",
)
LAYERS_RULES = (
    "R1-DANGLING",
    "R2-CONFLICT",
    "R3-COVERAGE",
    "R3-UNCOVERED",
    "R4-LAYER",
)

WISDOM_RULES = (
    "WISDOM-FORMAT",
    "WISDOM-TAG",
    "WISDOM-NUMBER",
)

# ハーネスと仕様に対する検査（lint / graph / xref / layers）の規則。教訓のタグに使えるのはこれだけ
CHECK_RULES = frozenset(LINT_RULES + GRAPH_RULES + XREF_RULES + LAYERS_RULES)

ALL_RULES = CHECK_RULES | frozenset(WISDOM_RULES)
