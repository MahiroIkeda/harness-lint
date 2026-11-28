"""README の画像（docs/images/demo.svg と demo-wisdom.svg）を作り直す。

harness-lint を実際に実行し、その出力をそのまま SVG に描く。出力の文字列には手を加えない
（幅に収まらない行を折り返すだけ）。このスクリプトが足すのは、実行したコマンドを示す
「$ 」の行と、場面を説明する「# 」の行だけ。

    pip install -e .
    python scripts/make_demo.py

demo.svg（検査）

1. examples/library をそのまま検査する（合格）
2. 掟に値を直接書いた1行を足して検査する（違反1件）

demo-wisdom.svg（教訓の仕組み）

1. 同じ違反を2回起こして直した直後のフックの出力（教訓の登録を求める）
2. 教訓を登録する
3. 同じ違反がもう一度起きたときのフックの出力（指摘のあとに教訓が付く）

どちらも examples/library を一時フォルダに複製して実行し、リポジトリ内のサンプルは
書き換えない。教訓の場面は、サンプルに付いている教訓を外した状態から始める。
標準ライブラリだけで動く。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = Path("examples") / "library"
IMAGES = ROOT / "docs" / "images"

PROGRAM = "harness-lint"
VIOLATION = "同時に借りられるのは5冊までとする。"

# 教訓の場面で使う違反と教訓
GLOSSARY = Path("harness") / "glossary.md"
TERM_BEFORE = "### 在架\n上位: 資料の状態\n関係型: 資料の状態=is-a"
TERM_AFTER = "### 在架\n上位: 所在\n関係型: 所在=is-a"
NOTICE = "編集の通知.json"
LESSON = "上位に置く語は、先に用語集で定義する。"

# 画面の寸法。1桁は半角1文字ぶんの幅で、全角は2桁と数える。桁数は画像ごとに決める
CHECK_COLUMNS = 88
WISDOM_COLUMNS = 92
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

Line = tuple[str, str]


def executable() -> str:
    """harness-lint の実行ファイル。PATH に無ければ、このスクリプトを動かしている環境から探す。"""
    found = shutil.which(PROGRAM) or shutil.which(PROGRAM, path=str(Path(sys.executable).parent))
    if found is None:
        sys.exit("harness-lint が見つからない。先に pip install -e . を実行する")
    return found


def run(cwd: Path, *args: str, stdin: str | None = None) -> str:
    """cwd で harness-lint を実行し、標準出力と標準エラーをそのまま返す。"""
    # フックがプロジェクトの場所を cwd から決めるよう、外から渡された場所の指定は外す
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    completed = subprocess.run(
        [executable(), *args],
        cwd=cwd,
        input=stdin,
        capture_output=True,
        encoding="utf-8",
        env={**env, "PYTHONUTF8": "1"},
        check=False,
    )
    return completed.stdout + completed.stderr


def prompt(*args: str, suffix: str = "") -> Line:
    return ("$ " + " ".join([PROGRAM, *args]) + suffix, "prompt")


def output(text: str) -> list[Line]:
    return [(line, "output") for line in text.splitlines()]


def comment(text: str) -> Line:
    return (f"# {text}", "comment")


BLANK: Line = ("", "output")


def check_scenes() -> list[Line]:
    """検査の場面。合格と、違反1件。"""
    check = ("check", EXAMPLE.as_posix())
    lines = [prompt(*check), *output(run(ROOT, *check))]
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(ROOT / EXAMPLE, Path(tmp) / EXAMPLE)
        norms = Path(tmp) / EXAMPLE / "harness" / "掟.md"
        with norms.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(f"\n{VIOLATION}\n")
        lines += [BLANK, comment(f"掟.md に「{VIOLATION}」の1行を足す"), prompt(*check)]
        lines += output(run(Path(tmp), *check))
    return lines


def wisdom_scenes() -> list[Line]:
    """教訓の場面。登録を求められ、登録し、次の違反で教訓が付く。"""
    hook = ("hook", "--wisdom")
    add = ("wisdom", "add", "--rule", "GLOSSARY-UNDEFINED", "--term", "在架", "--text")
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp) / "library"
        shutil.copytree(ROOT / EXAMPLE, project)
        (project / "harness" / "wisdom.jsonl").unlink()
        glossary = project / GLOSSARY
        original = glossary.read_text(encoding="utf-8")
        if TERM_BEFORE not in original:
            sys.exit(f"{GLOSSARY.as_posix()} に、置き換える箇所が見つからない")
        # エージェントがファイルを編集した直後に、フックへ渡される通知
        notice = json.dumps(
            {
                "hook_event_name": "PostToolUse",
                "tool_name": "Edit",
                "tool_input": {"file_path": GLOSSARY.as_posix()},
            },
            ensure_ascii=False,
        )
        (project / NOTICE).write_text(notice, encoding="utf-8")

        def edit(broken: bool) -> str:
            """用語集を壊す、または元に戻して、フックを1回呼ぶ。"""
            text = original.replace(TERM_BEFORE, TERM_AFTER) if broken else original
            glossary.write_text(text, encoding="utf-8", newline="\n")
            return run(project, *hook, stdin=notice)

        edit(broken=True)
        edit(broken=False)
        edit(broken=True)
        asked = edit(broken=False)
        registered = run(project, *add, LESSON)
        recalled = edit(broken=True)

    call = prompt(*hook, suffix=f" < {NOTICE}")
    return [
        comment("エージェントがファイルを編集すると、フックとして次のように呼ばれる"),
        comment("ここは、同じ違反（「在架」の上位が未定義）を2回起こして、直した直後"),
        call,
        *output(asked),
        BLANK,
        comment("エージェントが教訓を登録する"),
        prompt(*add, f'"{LESSON}"'),
        *output(registered),
        BLANK,
        comment("同じ違反がもう一度起きると、指摘のあとに教訓が付く"),
        call,
        *output(recalled),
    ]


def cells(char: str) -> int:
    """端末での表示幅。幅があいまいな文字は、はみ出さないよう2桁と数える。"""
    return 2 if unicodedata.east_asian_width(char) in "WFA" else 1


def fold(line: str, columns: int) -> list[str]:
    """端末と同じく、columns 桁を超えたところで折り返す。"""
    rows, current, used = [], "", 0
    for char in line:
        if used + cells(char) > columns:
            rows.append(current)
            current, used = "", 0
        current += char
        used += cells(char)
    rows.append(current)
    return rows


def render(lines: list[Line], label: str, columns: int) -> str:
    rows = [(row, kind) for text, kind in lines for row in fold(text, columns)]
    width = round(columns * CELL_WIDTH + PADDING * 2)
    height = len(rows) * LINE_HEIGHT + PADDING * 2
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-label={quoteattr(label)}>',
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
    images = {
        "demo.svg": (check_scenes(), "harness-lint check の実行例", CHECK_COLUMNS),
        "demo-wisdom.svg": (
            wisdom_scenes(),
            "harness-lint の教訓の仕組みの実行例",
            WISDOM_COLUMNS,
        ),
    }
    IMAGES.mkdir(parents=True, exist_ok=True)
    for name, (lines, label, columns) in images.items():
        path = IMAGES / name
        path.write_text(render(lines, label, columns), encoding="utf-8", newline="\n")
        print(f"{path.relative_to(ROOT).as_posix()} を書き出した")


if __name__ == "__main__":
    main()
