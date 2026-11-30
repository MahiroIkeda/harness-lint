"""用語の数を指定して、合成のハーネスを作る。

    python scripts/make_synthetic.py --terms 1000 --shape tree out/

サンプル（examples/library）を写し、用語集（harness/glossary.md）だけを、指定した数の
合成の用語に置き換える。乱数は使わないので、同じ引数からは同じファイルができる。

用語のつながり方（--shape）:

* tree  … 2分木。用語 i の上位は用語 (i-1)//2。上位をたどる深さは log2(用語数) ほど
* chain … 一列。用語 i の上位は用語 i-1。上位をたどる深さは用語数と同じ
* cycle … chain の先頭の上位を末尾にして、全体を1つの循環にしたもの（循環の検出を測るため）

検査の規模を測る scripts/bench.py が、このモジュールを使う。
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "library"
SHAPES = ("tree", "chain", "cycle")


def term_name(index: int) -> str:
    return f"用語{index:06d}"


def parent_of(index: int, count: int, shape: str) -> int | None:
    """用語 index の上位の番号。上位が無ければ None。"""
    if index == 0:
        return count - 1 if shape == "cycle" and count > 1 else None
    return (index - 1) // 2 if shape == "tree" else index - 1


def glossary_text(count: int, shape: str) -> str:
    """用語を count 語並べた用語集の本文。"""
    blocks = ["# 用語集 — 合成（規模の計測用）\n"]
    for index in range(count):
        parent = parent_of(index, count, shape)
        lines = [f"### {term_name(index)}"]
        if parent is None:
            lines.append("上位: なし")
        else:
            lines += [f"上位: {term_name(parent)}", f"関係型: {term_name(parent)}=is-a"]
        lines.append("定義: 計測のために合成した用語。")
        blocks.append("\n".join(lines) + "\n")
    return "\n".join(blocks)


def make_project(target: Path, count: int, shape: str) -> Path:
    """target に、用語が count 語の合成のハーネスを作る。仕様はサンプルのものを使う。"""
    if shape not in SHAPES:
        raise ValueError(f"shape は {' / '.join(SHAPES)} のいずれか: {shape}")
    for directory in ("harness", "spec"):
        shutil.copytree(EXAMPLE / directory, target / directory, dirs_exist_ok=True)
    wisdom = target / "harness" / "wisdom.jsonl"
    if wisdom.exists():
        # サンプルの教訓は、サンプルの用語をタグにしているので外す
        wisdom.unlink()
    glossary = target / "harness" / "glossary.md"
    glossary.write_text(glossary_text(count, shape), encoding="utf-8", newline="\n")
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description="用語の数を指定して、合成のハーネスを作る。")
    parser.add_argument("target", type=Path, help="作る場所")
    parser.add_argument("--terms", type=int, required=True, help="用語の数")
    parser.add_argument("--shape", choices=SHAPES, default="tree", help="用語のつながり方")
    args = parser.parse_args()
    make_project(args.target, args.terms, args.shape)
    print(f"{args.target.as_posix()} に、用語 {args.terms}語（{args.shape}）のハーネスを作った")


if __name__ == "__main__":
    main()
