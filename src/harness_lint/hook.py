"""Claude Code の PostToolUse フックとしての入口。

AIエージェントがファイルを編集するたびにこのフックが呼ばれ、編集先がハーネスか仕様なら
検査を走らせる。違反があれば終了コード 2 で終わり、標準エラーの内容がエージェントに渡る。
エージェントはそれを読んで直し、また編集し、また検査される。合格するまでこれが続く。

フックの入力は標準入力の JSON で、編集したファイルは tool_input.file_path に入っている。

教訓の仕組み（WisdomOptions を渡したときだけ動く）:

* 検査のたびに、違反が現れた回数を数える（recurrence.py）
* 同じ違反を繰り返したあとで直ったら、検査に合格していても終了コード 2 で終わり、
  教訓の登録を求める。登録されるまで、編集のたびに求め続ける
* Stop フックとして呼ばれたときも、登録待ちが残っていれば終了コード 2 で終わる
* 違反を差し戻すとき、その違反に関係する教訓を、指摘のあとに添える（recall.py）
"""

from __future__ import annotations

import datetime
import json
import os
from dataclasses import dataclass
from pathlib import Path

from harness_lint import recall, recurrence
from harness_lint.findings import Severity
from harness_lint.layers import SpecFormatError
from harness_lint.layout import HarnessNotFoundError
from harness_lint.report import format_text
from harness_lint.runner import (
    CheckResult,
    Project,
    any_failed,
    blocking_findings,
    load_graph,
    load_lessons,
    load_state,
    load_vocabulary,
    run_all,
    save_state,
    summarize,
)

EXIT_OK = 0
EXIT_BLOCK = 2

# 検査1回の結末。ログに残す
PASS, FAIL, LESSON_REQUIRED = "pass", "fail", "lesson_required"


@dataclass(frozen=True, slots=True)
class WisdomOptions:
    """教訓の仕組みの設定。

    after は、何回目の違反が直ったときに教訓を求めるか。
    limit は、違反の差し戻しに添える教訓の数の上限。
    distance は、用語のつながりを何歩までたどって教訓を探すか。
    command_args は、登録のコマンドを案内するときに添える引数（ルートの場所など）。
    """

    after: int = recurrence.DEFAULT_AFTER
    limit: int = recall.DEFAULT_LIMIT
    distance: int = recall.DEFAULT_DISTANCE
    command_args: tuple[str, ...] = ()


def _payload(payload_text: str) -> dict[str, object]:
    try:
        payload = json.loads(payload_text)
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def edited_path(payload_text: str) -> Path | None:
    """フックの入力から、編集されたファイルのパスを取り出す。読めなければ None。"""
    tool_input = _payload(payload_text).get("tool_input")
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
    log_path: Path,
    trigger: str,
    edited: Path | None,
    results: list[CheckResult],
    extra: dict[str, object] | None = None,
) -> None:
    """検査1回ぶんを JSON Lines で追記する（何回目の編集で合格したかを後から数えるため）。

    extra は、教訓の仕組みを使っているときに足す項目（結末と、登録待ちの一覧）。
    """
    record = {
        "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "trigger": trigger,
        "edited_file": None if edited is None else edited.as_posix(),
        "status": {r.name: r.status.value for r in results},
        "summary": summarize(results),
        **(extra or {}),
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
    wisdom: WisdomOptions | None = None,
) -> tuple[int, str]:
    """フック1回ぶんを実行し、(終了コード, 標準エラーに出す文) を返す。

    関係のない編集や読めない入力では、エージェントの作業を止めないよう 0 を返す。
    wisdom を渡さなければ、教訓の仕組みは動かず、記録のファイルも作らない。
    """
    if wisdom is not None and _payload(payload_text).get("hook_event_name") == "Stop":
        return _run_stop(payload_text, project, root, id_pattern, wisdom)
    edited = edited_path(payload_text)
    if edited is None or not is_watched(edited, project, root):
        return EXIT_OK, ""
    waiting: list[recurrence.Key] = []
    related: list[recall.Candidate] = []
    state: recurrence.State = {}
    try:
        results = run_all(project, threshold, id_pattern)
        if wisdom is not None:
            vocabulary = load_vocabulary(project, id_pattern)
            lessons = load_lessons(project)[0]
            blocking = blocking_findings(results, threshold)
            state = recurrence.advance(load_state(root), recurrence.keys_of(blocking, vocabulary))
            save_state(root, state)
            waiting = recurrence.pending(state, lessons, vocabulary, wisdom.after)
            query = recall.query_of(blocking, vocabulary)
            ranked = recall.rank(lessons, query, load_graph(project), wisdom.distance)
            related = ranked[: max(wisdom.limit, 0)]
    except (HarnessNotFoundError, SpecFormatError) as exc:
        return EXIT_BLOCK, f"【ハーネス検査を実行できません】{exc}"
    failed = any_failed(results)
    if log_path is not None:
        extra: dict[str, object] | None = None
        if wisdom is not None:
            outcome = FAIL if failed else LESSON_REQUIRED if waiting else PASS
            extra = {
                "outcome": outcome,
                "lessons_required": [key.label for key in waiting],
                "lessons_attached": [c.lesson.id for c in related] if failed else [],
            }
        append_log(log_path, "hook", edited, results, extra)
    if failed:
        message = (
            "【ハーネス検査 FAIL】いまの編集で規約違反が生じました。以下を修正してください。\n"
            + format_text(results)
        )
        if related:
            message += "\n" + recall.render(related)
        return EXIT_BLOCK, message
    if wisdom is not None and waiting:
        return EXIT_BLOCK, recurrence.demand(waiting, state, wisdom.command_args)
    return EXIT_OK, ""


def _run_stop(
    payload_text: str, project: Project, root: Path, id_pattern: str, wisdom: WisdomOptions
) -> tuple[int, str]:
    """Stop フックとして呼ばれた場合。教訓の登録待ちが残っていれば、終了を止めて登録を求める。

    検査はしない。すでに一度止めたあとの呼び出し（stop_hook_active）では、止め続けないよう通す。
    """
    if _payload(payload_text).get("stop_hook_active"):
        return EXIT_OK, ""
    try:
        vocabulary = load_vocabulary(project, id_pattern)
    except SpecFormatError:
        return EXIT_OK, ""
    state = load_state(root)
    waiting = recurrence.pending(state, load_lessons(project)[0], vocabulary, wisdom.after)
    if not waiting:
        return EXIT_OK, ""
    return EXIT_BLOCK, recurrence.demand(waiting, state, wisdom.command_args)
