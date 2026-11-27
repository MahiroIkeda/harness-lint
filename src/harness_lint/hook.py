"""Claude Code の PostToolUse フックとしての入口。

AIエージェントがファイルを編集するたびにこのフックが呼ばれ、編集先がハーネスか仕様なら
検査を走らせる。違反があれば終了コード 2 で終わり、標準エラーの内容がエージェントに渡る。
エージェントはそれを読んで直し、また編集し、また検査される。合格するまでこれが続く。

フックの入力は標準入力の JSON で、編集したファイルは tool_input.file_path に入っている。
"""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path

from harness_lint.findings import Severity
from harness_lint.layers import SpecFormatError
from harness_lint.layout import HarnessNotFoundError
from harness_lint.report import format_text
from harness_lint.runner import CheckResult, Project, any_failed, run_all, summarize

EXIT_OK = 0
EXIT_BLOCK = 2


def edited_path(payload_text: str) -> Path | None:
    """フックの入力から、編集されたファイルのパスを取り出す。読めなければ None。"""
    try:
        payload = json.loads(payload_text)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    file_path = tool_input.get("file_path")
    return Path(file_path) if isinstance(file_path, str) and file_path else None


def resolve_root(explicit: Path | None) -> Path:
    """プロジェクトのルート。指定が無ければ Claude Code が渡す環境変数、それも無ければ現在地。"""
    if explicit is not None:
        return explicit
    from_env = os.environ.get("CLAUDE_PROJECT_DIR")
    return Path(from_env) if from_env else Path.cwd()


def is_watched(path: Path, project: Project, root: Path) -> bool:
    """編集先がハーネスか仕様の中にあるか。"""
    target = (path if path.is_absolute() else root / path).resolve()
    return any(
        target.is_relative_to(directory.resolve())
        for directory in (project.harness_dir, project.spec_dir)
    )


def append_log(
    log_path: Path, trigger: str, edited: Path | None, results: list[CheckResult]
) -> None:
    """検査1回ぶんを JSON Lines で追記する（何回目の編集で合格したかを後から数えるため）。"""
    record = {
        "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "trigger": trigger,
        "edited_file": None if edited is None else edited.as_posix(),
        "status": {r.name: r.status.value for r in results},
        "summary": summarize(results),
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")


def run_hook(
    payload_text: str,
    project: Project,
    root: Path,
    *,
    threshold: Severity,
    id_pattern: str,
    log_path: Path | None = None,
) -> tuple[int, str]:
    """フック1回ぶんを実行し、(終了コード, 標準エラーに出す文) を返す。

    関係のない編集や読めない入力では、エージェントの作業を止めないよう 0 を返す。
    """
    edited = edited_path(payload_text)
    if edited is None or not is_watched(edited, project, root):
        return EXIT_OK, ""
    try:
        results = run_all(project, threshold, id_pattern)
    except (HarnessNotFoundError, SpecFormatError) as exc:
        return EXIT_BLOCK, f"【ハーネス検査を実行できません】{exc}"
    if log_path is not None:
        append_log(log_path, "hook", edited, results)
    if not any_failed(results):
        return EXIT_OK, ""
    message = (
        "【ハーネス検査 FAIL】いまの編集で規約違反が生じました。以下を修正してください。\n"
        + format_text(results)
    )
    return EXIT_BLOCK, message
