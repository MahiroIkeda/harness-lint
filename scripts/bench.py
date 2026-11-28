"""用語の数を増やしながら、検査にかかる時間を測る。

    pip install -e .
    python scripts/bench.py                       # 結果を表示するだけ
    python scripts/bench.py --out docs/benchmark.md   # 結果を文書に書き出す

測るもの:

* 検査の時間 … `harness-lint check` と同じ4つの検査（runner.run_all）を、同じプロセスの中で
  繰り返し実行した時間。ファイルの読み込みを含む
* コマンドの時間 … `harness-lint check` を別のプロセスとして起動してから終わるまでの時間。
  Python の起動とモジュールの読み込みを含む

合成のハーネスは scripts/make_synthetic.py が作る。計測は一時フォルダで行い、あとに残さない。
書き出す値は、このスクリプトを実行した環境で実際に測った値だけ。
"""

from __future__ import annotations

import argparse
import datetime
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from make_synthetic import make_project

from harness_lint import __version__
from harness_lint.findings import Severity
from harness_lint.runner import Project, run_all
from harness_lint.xref import DEFAULT_ID_PATTERN

ROOT = Path(__file__).resolve().parent.parent

# (つながり方, 用語の数)。chain と cycle は、上位をたどる深さが用語の数と同じになる
CASES = [
    ("tree", 10),
    ("tree", 100),
    ("tree", 1_000),
    ("tree", 10_000),
    ("tree", 50_000),
    ("chain", 1_000),
    ("chain", 20_000),
    ("chain", 50_000),
    ("cycle", 20_000),
]
REPEATS = 7
COMMAND_REPEATS = 5
SHAPE_LABELS = {"tree": "2分木", "chain": "一列", "cycle": "一列で循環"}


@dataclass(frozen=True, slots=True)
class Measurement:
    shape: str
    terms: int
    lines: int
    rules: tuple[str, ...]
    check_median: float
    check_min: float
    command_median: float


def measure_check(project: Project) -> tuple[list[float], tuple[str, ...]]:
    """4つの検査を REPEATS 回実行し、かかった秒数と、出た指摘の規則を返す。"""
    seconds: list[float] = []
    rules: tuple[str, ...] = ()
    for _ in range(REPEATS):
        started = time.perf_counter()
        results = run_all(project, Severity.GAP, DEFAULT_ID_PATTERN)
        seconds.append(time.perf_counter() - started)
        rules = tuple(sorted({f.rule for r in results for f in r.findings}))
    return seconds, rules


def measure_command(root: Path) -> list[float]:
    """`harness-lint check` を別のプロセスで COMMAND_REPEATS 回実行し、かかった秒数を返す。"""
    name = "harness-lint"
    executable = shutil.which(name) or shutil.which(name, path=str(Path(sys.executable).parent))
    if executable is None:
        sys.exit("harness-lint が見つからない。先に pip install -e . を実行する")
    seconds: list[float] = []
    for _ in range(COMMAND_REPEATS):
        started = time.perf_counter()
        completed = subprocess.run(
            [executable, "check", str(root)], capture_output=True, check=False
        )
        seconds.append(time.perf_counter() - started)
        if completed.returncode not in (0, 1):
            sys.exit(f"検査を実行できなかった（終了コード {completed.returncode}）")
    return seconds


def run_case(shape: str, terms: int) -> Measurement:
    with tempfile.TemporaryDirectory() as tmp:
        root = make_project(Path(tmp) / "project", terms, shape)
        lines = len((root / "harness" / "glossary.md").read_text(encoding="utf-8").splitlines())
        checks, rules = measure_check(Project.at(root))
        commands = measure_command(root)
    return Measurement(
        shape=shape,
        terms=terms,
        lines=lines,
        rules=rules,
        check_median=statistics.median(checks),
        check_min=min(checks),
        command_median=statistics.median(commands),
    )


def cpu_name() -> str:
    """CPU の名前。分からなければ、platform が返す文字列。"""
    if sys.platform == "win32":
        import winreg

        key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
                return str(winreg.QueryValueEx(handle, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for line in cpuinfo.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    return platform.processor() or platform.machine()


def environment() -> dict[str, str]:
    return {
        "計測日": datetime.date.today().isoformat(),
        "harness-lint": __version__,
        "Python": f"{platform.python_implementation()} {platform.python_version()}",
        "OS": platform.platform(),
        "CPU": f"{cpu_name()}（論理コア {os.cpu_count()}）",
    }


def milliseconds(seconds: float) -> str:
    return f"{seconds * 1000:,.1f} ms"


def table(measurements: list[Measurement]) -> list[str]:
    rows = [
        "| つながり方 | 用語の数 | 用語集の行数 | 検査の時間（中央値） | 検査の時間（最小） "
        "| コマンドの時間（中央値） | 出た指摘 |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for m in measurements:
        cells = [
            SHAPE_LABELS[m.shape],
            f"{m.terms:,}",
            f"{m.lines:,}",
            milliseconds(m.check_median),
            milliseconds(m.check_min),
            milliseconds(m.command_median),
            "、".join(f"`{rule}`" for rule in m.rules) or "なし",
        ]
        rows.append("| " + " | ".join(cells) + " |")
    return rows


def document(measurements: list[Measurement]) -> str:
    """docs/benchmark.md の本文。"""
    env = environment()
    limit = sys.getrecursionlimit()
    deepest = max(m.terms for m in measurements if m.shape != "tree")
    lines = [
        "# 規模の計測",
        "",
        "用語の数を増やしたときに、検査がどのくらいの時間で終わるかを測った結果です。",
        "このファイルは `scripts/bench.py --out docs/benchmark.md` が書き出しています。",
        "値は、下の環境で実際に測ったものだけです。ほかの環境での値や、見込みの値は含みません。",
        "",
        "## 環境",
        "",
        "| 項目 | 値 |",
        "|---|---|",
        *[f"| {name} | {value} |" for name, value in env.items()],
        "",
        "## 測り方",
        "",
        "- サンプル（`examples/library`）を写し、用語集だけを合成の用語に置き換えたハーネスを"
        "検査します（`scripts/make_synthetic.py`）。仕様と、掟などのほかのファイルは、"
        "サンプルのままです。",
        "- **検査の時間**は、`harness-lint check` と同じ4つの検査を、同じプロセスの中で"
        f"{REPEATS}回実行したときの、1回あたりの時間です（中央値と最小）。"
        "ファイルの読み込みを含みます。",
        "- **コマンドの時間**は、`harness-lint check` を別のプロセスとして起動してから"
        f"終わるまでの時間で、{COMMAND_REPEATS}回の中央値です。"
        "Python の起動とモジュールの読み込みを含みます。",
        "- つながり方は3種類です。「2分木」は上位をたどる深さが浅く、"
        "「一列」は深さが用語の数と同じです。"
        "「一列で循環」は、一列の先頭と末尾をつないで、全体を1つの循環にしたものです。",
        "",
        "## 結果",
        "",
        *table(measurements),
        "",
        "## 読み方",
        "",
        "- 用語集は500行までという規約があるので、用語が多い場合は `LAYOUT-LENGTH` が出ます。"
        "これは規約どおりの指摘で、ここでは時間だけを見ています。",
        "- 「一列で循環」では、循環を検出して `GLOSSARY-CYCLE` を報告します。",
        f"- 「一列」と「一列で循環」は、上位をたどる深さが最大で {deepest:,} になります。"
        f"この環境の Python の再帰の上限は {limit:,} です。"
        "上限を大きく超える深さでも検査が終わるのは、"
        "循環の検出に再帰を使っていないためです（`glossary.find_cycle`）。",
        "- 測ったのは1台だけです。時間は環境によって変わるので、値そのものより、"
        "用語の数に対する増え方を見てください。",
        "",
        "## もう一度測る",
        "",
        "```bash",
        "pip install -e .",
        "python scripts/bench.py --out docs/benchmark.md",
        "```",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="用語の数を増やしながら、検査の時間を測る。")
    parser.add_argument("--out", type=Path, help="結果を書き出す文書（省略時は表示するだけ）")
    args = parser.parse_args()

    measurements = []
    for shape, terms in CASES:
        measurement = run_case(shape, terms)
        measurements.append(measurement)
        check = milliseconds(measurement.check_median)
        command = milliseconds(measurement.command_median)
        print(
            f"{SHAPE_LABELS[shape]} {terms:>7,}語  検査 {check:>12}  コマンド {command:>12}"
            f"  {measurement.rules}"
        )
    if args.out:
        args.out.write_text(document(measurements), encoding="utf-8", newline="\n")
        print(f"{args.out.as_posix()} を書き出した")


if __name__ == "__main__":
    main()
