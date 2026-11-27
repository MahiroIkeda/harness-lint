"""ハーネス本文に対する字句パターン。

ハーネス（掟・constraints・glossary）には数値を書かず、値は仕様の条項に委ねる。
同じ値を2か所に書くと、片方だけ直されて食い違うためである。
ここでは「数値＋単位」を検出し、出典や年号など値ではない数字は除外する。
"""

from __future__ import annotations

import re

UNIT_PATTERN = re.compile(r"[0-9０-９]+\s*(冊|日|件|点|円|週間|時間|分|ヶ月|か月|年|歳|名|人|回)")
EXEMPT_PATTERN = re.compile(r"(https?://|出典|原典|〔|参照:|JIS|ISO|昭和|平成|令和|[0-9]{4}年)")
DEFINITION_PATTERN = re.compile(r"とは[、,]")


def has_bare_number(line: str) -> bool:
    """行に「値としての数値＋単位」が含まれるか。出典・年号・規格番号の行は対象外。"""
    return bool(UNIT_PATTERN.search(line)) and not EXEMPT_PATTERN.search(line)


def looks_like_definition(line: str) -> bool:
    """行が用語の定義文（「〜とは、」）らしいか。"""
    return bool(DEFINITION_PATTERN.search(line))
