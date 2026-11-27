from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from harness_lint.cli import main
from harness_lint.findings import Severity
from harness_lint.hook import edited_path, is_watched, resolve_root, run_hook
from harness_lint.runner import Project
from harness_lint.xref import DEFAULT_ID_PATTERN


def payload(file_path: Path | str) -> str:
    """Claude Code が PostToolUse フックに渡す JSON の、検査に使う部分。"""
    return json.dumps(
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "Edit",
            "tool_input": {"file_path": str(file_path)},
        },
        ensure_ascii=False,
    )


def hook(text: str, root: Path, **kwargs) -> tuple[int, str]:
    return run_hook(
        text,
        Project.at(root),
        root,
        threshold=Severity.ERROR,
        id_pattern=DEFAULT_ID_PATTERN,
        **kwargs,
    )


def break_okite(root: Path) -> Path:
    path = root / "harness" / "掟.md"
    path.write_text(path.read_text(encoding="utf-8") + "上限は5冊。\n", encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "text", ["", "not json", "[]", "{}", '{"tool_input": {}}', '{"tool_input": 1}']
)
def test_unreadable_input_never_blocks(library, text):
    assert hook(text, library) == (0, "")


def test_edit_outside_harness_and_spec_is_ignored_even_if_harness_is_broken(library):
    break_okite(library)
    assert hook(payload(library / "src" / "app.py"), library) == (0, "")


def test_clean_edit_passes_silently(library):
    assert hook(payload(library / "harness" / "掟.md"), library) == (0, "")


def test_violation_blocks_with_exit_2_and_explains_what_to_fix(library):
    path = break_okite(library)
    code, message = hook(payload(path), library)
    assert code == 2
    assert message.startswith("【ハーネス検査 FAIL】")
    assert "LAYOUT-NUMBER" in message and "上限は5冊。" in message


def test_spec_edits_are_checked_too(library):
    edges = library / "spec" / "edges.yaml"
    edges.write_text(
        edges.read_text(encoding="utf-8").replace("to: L0-S}", "to: L0-99}", 1), encoding="utf-8"
    )
    code, message = hook(payload(edges), library)
    assert code == 2 and "R1-DANGLING" in message


def test_gap_does_not_block_by_default_threshold(library):
    # 仕様の空白（GAP）は人が判断するものなので、既定ではエージェントを止めない
    edges = library / "spec" / "edges.yaml"
    text = edges.read_text(encoding="utf-8")
    edges.write_text(
        text.replace("    - {state: 在架, event: 貸出, defined_by: [L1-1]}\n", ""), encoding="utf-8"
    )
    assert hook(payload(edges), library) == (0, "")


def test_relative_path_is_resolved_against_root(library):
    break_okite(library)
    code, _ = hook(payload("harness/掟.md"), library)
    assert code == 2


def test_unusable_project_blocks_with_reason(tmp_path):
    code, message = hook(payload(tmp_path / "harness" / "掟.md"), tmp_path)
    assert code == 2 and "実行できません" in message


def test_each_run_is_logged(library, tmp_path):
    log = tmp_path / "checks.jsonl"
    path = library / "harness" / "掟.md"
    hook(payload(path), library, log_path=log)
    break_okite(library)
    hook(payload(path), library, log_path=log)
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [r["status"]["lint"] for r in records] == ["PASS", "FAIL"]
    assert records[1]["trigger"] == "hook"
    assert records[1]["edited_file"].endswith("harness/掟.md")
    assert records[1]["summary"]["ERROR"] == 1


def test_is_watched(library):
    project = Project.at(library)
    assert is_watched(library / "harness" / "glossary.md", project, library)
    assert is_watched(library / "spec" / "edges.yaml", project, library)
    assert not is_watched(library / "README.md", project, library)
    assert not is_watched(library / "harness-old" / "掟.md", project, library)


def test_edited_path_extracts_file_path():
    assert edited_path(payload("/work/harness/掟.md")) == Path("/work/harness/掟.md")


def test_resolve_root_prefers_argument_then_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path / "from-env"))
    assert resolve_root(tmp_path / "explicit") == tmp_path / "explicit"
    assert resolve_root(None) == tmp_path / "from-env"
    monkeypatch.delenv("CLAUDE_PROJECT_DIR")
    assert resolve_root(None) == Path.cwd()


def test_hook_command_reads_stdin_and_writes_stderr(library, monkeypatch, capsys):
    path = break_okite(library)
    stdin = io.TextIOWrapper(io.BytesIO(payload(path).encode("utf-8")), encoding="utf-8")
    monkeypatch.setattr("sys.stdin", stdin)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(library))
    assert main(["hook"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "【ハーネス検査 FAIL】" in captured.err
