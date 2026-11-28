"""README 冒頭の画像（docs/images/demo.svg）を作り直す。

harness-lint を実際に実行し、標準出力をそのまま SVG に描く。出力の文字列には手を加えない
（幅に収まらない行を折り返すだけ）。このスクリプトが足すのは、実行したコマンドを示す
「$ 」の行と、違反を入れたことを示す「# 」の行だけ。

    pip install -e .
    python scripts/make_demo.py

場面は2つ。

1. examples/library をそのまま検査する（合格）
2. examples/library を一時フォルダに複製し、掟に値を直接書いた1行を足して検査する（違反1件）

リポジトリ内のサンプルは書き換えない。標準ライブラリだけで動く。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = Path("examples") / "library"
OUTPUT = ROOT / "docs" / "images" / "demo.svg"

COMMAND = ["harness-lint", "check", EXAMPLE.as_posix()]
VIOLATION = "同時に借りられるのは5冊までとする。"

# 画面の寸法。1桁は半角1文字ぶんの幅で、全角は2桁と数える
COLUMNS = 88
FONT_SIZE = 14
CELL_WIDTH = FONT_SIZE * 0.6
LINE_HEIGHT = 22
PADDING = 20
FONT_FAMILY = (
    "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Noto Sans Mono CJK JP', 'MS Gothic', monospace"
)
STYLES = {
    "output": 'fill="#d4d4d4"',
    "prompt": 'fill="#ffffff" font-weight="bold"',
    "comment": 'fill="#8b949e"',
}


def run(cwd: Path) -> str:
    """cwd で COMMAND を実行し、標準出力をそのまま返す。"""
    executable = shutil.which(COMMAND[0])
    if executable is None:
        sys.exit("harness-lint が見つからない。先に pip install -e . を実行する")
    completed = subprocess.run(
        [executable, *COMMAND[1:]],
        cwd=cwd,
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1"},
        check=False,
    )
    if completed.returncode not in (0, 1):
        sys.exit(f"検査を実行できなかった（終了コード {completed.returncode}）: {completed.stderr}")
    return completed.stdout


def run_with_violation() -> str:
    """サンプルの複製に違反を1つ入れて検査する。"""
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(ROOT / EXAMPLE, Path(tmp) / EXAMPLE)
        norms = Path(tmp) / EXAMPLE / "harness" / "掟.md"
        with norms.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(f"\n{VIOLATION}\n")
        return run(Path(tmp))


def cells(char: str) -> int:
    """端末での表示幅。幅があいまいな文字は、はみ出さないよう2桁と数える。"""
    return 2 if unicodedata.east_asian_width(char) in "WFA" else 1


def fold(line: str) -> list[str]:
    """端末と同じく、COLUMNS 桁を超えたところで折り返す。"""
    rows, current, used = [], "", 0
    for char in line:
        if used + cells(char) > COLUMNS:
            rows.append(current)
            current, used = "", 0
        current += char
        used += cells(char)
    rows.append(current)
    return rows


def render(lines: list[tuple[str, str]]) -> str:
    rows = [(row, kind) for text, kind in lines for row in fold(text)]
    width = round(COLUMNS * CELL_WIDTH + PADDING * 2)
    height = len(rows) * LINE_HEIGHT + PADDING * 2
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" '
        f'aria-label="harness-lint check の実行例">',
        f'<rect width="{width}" height="{height}" rx="8" fill="#161b22"/>',
        # 字下げと連続する空白を保つ
        "<style>text { white-space: pre; }</style>",
        f'<g font-family="{FONT_FAMILY}" font-size="{FONT_SIZE}">',
    ]
    for index, (row, kind) in enumerate(rows):
        y = PADDING + index * LINE_HEIGHT + FONT_SIZE
        parts.append(f'<text x="{PADDING}" y="{y}" {STYLES[kind]}>{escape(row)}</text>')
    parts += ["</g>", "</svg>", ""]
    return "\n".join(parts)


def main() -> None:
    prompt = ("$ " + " ".join(COMMAND), "prompt")
    lines = [prompt]
    lines += [(line, "output") for line in run(ROOT).splitlines()]
    lines += [("", "output"), (f"# 掟.md に「{VIOLATION}」の1行を足す", "comment"), prompt]
    lines += [(line, "output") for line in run_with_violation().splitlines()]

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(render(lines), encoding="utf-8", newline="\n")
    print(f"{OUTPUT.relative_to(ROOT).as_posix()} を書き出した")


if __name__ == "__main__":
    main()
