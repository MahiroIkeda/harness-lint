"""違反の繰り返しを数え、教訓の登録を求める動き。

合格するサンプルを壊しては直し、そのたびにフックを呼ぶ。「教訓を求めるのは、同じ違反を
繰り返して直ったときだけ」であることと、関係のない場面では求めないことの両方を確かめる。
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from harness_lint.cli import main
from harness_lint.findings import Severity
from harness_lint.hook import WisdomOptions, run_hook
from harness_lint.runner import Project
from harness_lint.xref import DEFAULT_ID_PATTERN

Restore = Callable[[], None]

OK = (0, "")
ENABLED = WisdomOptions()


def payload(file_path: Path | str) -> str:
    return json.dumps(
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "Edit",
            "tool_input": {"file_path": str(file_path)},
        },
        ensure_ascii=False,
    )


def stop_payload(*, active: bool = False) -> str:
    return json.dumps({"hook_event_name": "Stop", "stop_hook_active": active})


def hook(root: Path, text: str | None = None, *, wisdom: WisdomOptions | None = ENABLED, **kwargs):
    """ハーネスのファイルを編集した直後のフックを1回呼ぶ。"""
    return run_hook(
        payload(root / "harness" / "glossary.md") if text is None else text,
        Project.at(root),
        root,
        threshold=kwargs.pop("threshold", Severity.ERROR),
        id_pattern=DEFAULT_ID_PATTERN,
        wisdom=wisdom,
        **kwargs,
    )


def _replace(path: Path, old: str, new: str) -> Restore:
    original = path.read_text(encoding="utf-8")
    assert old in original
    path.write_text(original.replace(old, new, 1), encoding="utf-8")
    return lambda: path.write_text(original, encoding="utf-8")


def break_term(root: Path, term: str) -> Restore:
    """用語の上位を、用語集に無い語に変える（GLOSSARY-UNDEFINED。関わる用語は term）。"""
    return _replace(
        root / "harness" / "glossary.md",
        f"### {term}\n上位: 資料の状態\n関係型: 資料の状態=is-a",
        f"### {term}\n上位: 所在\n関係型: 所在=is-a",
    )


def break_okite(root: Path) -> Restore:
    """掟に値を直接書く（LAYOUT-NUMBER。関わる用語・条項は特定できない）。"""
    path = root / "harness" / "掟.md"
    original = path.read_text(encoding="utf-8")
    path.write_text(original + "上限は5冊。\n", encoding="utf-8")
    return lambda: path.write_text(original, encoding="utf-8")


def fail_then_fix(root: Path, break_it: Callable[[Path], Restore], **kwargs) -> tuple[int, str]:
    """違反を1回起こして直す。直した直後のフックの結果を返す。"""
    restore = break_it(root)
    assert hook(root, **kwargs)[0] == 2
    restore()
    return hook(root, **kwargs)


def add_lesson(
    root: Path, *tags: str, text: str = "上位に置く語は、先に用語集で定義する。"
) -> None:
    assert main(["wisdom", "add", str(root), *tags, "--text", text]) == 0


def test_a_violation_fixed_once_asks_for_nothing(library):
    assert fail_then_fix(library, lambda root: break_term(root, "在架")) == OK


def test_the_second_fix_of_the_same_violation_asks_for_a_lesson(library):
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    code, message = fail_then_fix(library, lambda root: break_term(root, "在架"))
    assert code == 2
    assert message.startswith("【教訓の登録が必要です】")
    assert "GLOSSARY-UNDEFINED / 在架（2回）" in message
    assert "harness-lint wisdom add --rule GLOSSARY-UNDEFINED --term 在架 --text" in message
    # 求めるのは繰り返した違反だけ
    assert message.count("harness-lint wisdom add") == 1


def test_it_keeps_asking_until_a_matching_lesson_is_registered(library):
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    assert hook(library)[0] == 2
    add_lesson(library, "--rule", "GLOSSARY-UNDEFINED", "--term", "在架")
    assert hook(library) == OK


@pytest.mark.parametrize(
    "tags",
    [
        pytest.param(["--rule", "GLOSSARY-UNDEFINED", "--term", "貸出"], id="same-rule-other-term"),
        pytest.param(["--rule", "GLOSSARY-CYCLE", "--term", "在架"], id="other-rule-same-term"),
        pytest.param(["--rule", "GLOSSARY-UNDEFINED"], id="same-rule-no-term"),
    ],
)
def test_an_unrelated_lesson_does_not_satisfy_the_request(library, tags):
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    add_lesson(library, *tags)
    assert hook(library)[0] == 2


def break_cycle(root: Path) -> Restore:
    """用語の定義を循環させる（GLOSSARY-CYCLE。関わる用語は 資料 と 貸出 の2つ）。"""
    return _replace(
        root / "harness" / "glossary.md", "### 資料\n上位: なし", "### 資料\n上位: 貸出"
    )


def test_a_violation_about_two_terms_asks_once_per_term(library):
    fail_then_fix(library, break_cycle)
    code, message = fail_then_fix(library, break_cycle)
    assert code == 2
    assert "GLOSSARY-CYCLE / 資料（2回）" in message and "GLOSSARY-CYCLE / 貸出（2回）" in message

    # 片方の用語だけをタグに付けた教訓では、もう片方が残る
    add_lesson(library, "--rule", "GLOSSARY-CYCLE", "--term", "資料", text="上位は一方向に。")
    code, message = hook(library)
    assert code == 2
    assert "GLOSSARY-CYCLE / 貸出" in message and "GLOSSARY-CYCLE / 資料" not in message


def test_one_lesson_tagged_with_every_term_satisfies_all_the_requests(library):
    fail_then_fix(library, break_cycle)
    assert fail_then_fix(library, break_cycle)[0] == 2
    add_lesson(
        library,
        "--rule",
        "GLOSSARY-CYCLE",
        "--term",
        "資料",
        "--term",
        "貸出",
        text="上位は一方向に。",
    )
    assert hook(library) == OK


def test_a_violation_that_stays_across_edits_counts_once(library):
    restore = break_term(library, "在架")
    for _ in range(3):
        assert hook(library)[0] == 2
    restore()
    assert hook(library) == OK


def test_the_same_rule_on_another_term_is_a_different_violation(library):
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    assert fail_then_fix(library, lambda root: break_term(root, "貸出中")) == OK


def test_a_violation_without_a_known_term_is_counted_by_rule_alone(library):
    fail_then_fix(library, break_okite)
    code, message = fail_then_fix(library, break_okite)
    assert code == 2
    assert "  LAYOUT-NUMBER（2回）" in message
    assert 'harness-lint wisdom add --rule LAYOUT-NUMBER --text "' in message
    # 規則だけで数えた違反は、その規則の教訓なら用語が付いていても満たす
    add_lesson(
        library, "--rule", "LAYOUT-NUMBER", "--term", "貸出の上限", text="値は条項を参照する。"
    )
    assert hook(library) == OK


def test_the_number_of_repeats_is_configurable(library):
    options = WisdomOptions(after=3)
    for _ in range(2):
        assert fail_then_fix(library, lambda root: break_term(root, "在架"), wisdom=options) == OK
    code, message = fail_then_fix(library, lambda root: break_term(root, "在架"), wisdom=options)
    assert code == 2 and "（3回）" in message


def test_violations_below_the_threshold_are_not_counted(library):
    # 仕様の空白（GAP）は既定ではエージェントを止めないので、繰り返しにも数えない
    edges = library / "spec" / "edges.yaml"
    claim = "    - {state: 在架, event: 貸出, defined_by: [L1-1]}\n"
    for _ in range(2):
        restore = _replace(edges, claim, "")
        assert hook(library, payload(edges)) == OK
        restore()
        assert hook(library, payload(edges)) == OK


def test_edits_outside_the_harness_and_spec_do_not_count(library):
    for _ in range(2):
        restore = break_term(library, "在架")
        assert hook(library, payload(library / "src" / "app.py")) == OK
        restore()
        assert hook(library, payload(library / "src" / "app.py")) == OK
    assert not (library / ".harness-lint").exists()


def test_while_a_violation_remains_the_fix_comes_first(library):
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    break_okite(library)
    code, message = hook(library)
    assert code == 2
    assert message.startswith("【ハーネス検査 FAIL】") and "教訓の登録" not in message


def test_without_the_option_nothing_is_counted_or_written(library):
    for _ in range(2):
        assert fail_then_fix(library, lambda root: break_term(root, "在架"), wisdom=None) == OK
    assert not (library / ".harness-lint").exists()
    assert hook(library, stop_payload(), wisdom=None) == OK


def test_the_record_is_kept_out_of_version_control(library):
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    directory = library / ".harness-lint"
    assert (directory / ".gitignore").read_text(encoding="utf-8") == "*\n"
    state = json.loads((directory / "state.json").read_text(encoding="utf-8"))
    assert state["failures"] == [
        {
            "rule": "GLOSSARY-UNDEFINED",
            "kind": "term",
            "subject": "在架",
            "count": 1,
            "open": False,
            "dismissed": False,
        }
    ]


def test_a_broken_record_is_treated_as_empty(library):
    (library / ".harness-lint").mkdir()
    (library / ".harness-lint" / "state.json").write_text("{broken", encoding="utf-8")
    assert fail_then_fix(library, lambda root: break_term(root, "在架")) == OK


def test_stop_is_held_only_while_a_lesson_is_pending(library):
    assert hook(library, stop_payload()) == OK
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    code, message = hook(library, stop_payload())
    assert code == 2 and message.startswith("【教訓の登録が必要です】")
    # すでに一度止めたあとは、止め続けない
    assert hook(library, stop_payload(active=True)) == OK
    add_lesson(library, "--rule", "GLOSSARY-UNDEFINED", "--term", "在架")
    assert hook(library, stop_payload()) == OK


def test_log_tells_a_pending_lesson_apart_from_a_violation(library, tmp_path):
    log = tmp_path / "checks.jsonl"
    fail_then_fix(library, lambda root: break_term(root, "在架"), log_path=log)
    fail_then_fix(library, lambda root: break_term(root, "在架"), log_path=log)
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [r["outcome"] for r in records] == ["fail", "pass", "fail", "lesson_required"]
    assert [r["status"]["lint"] for r in records] == ["FAIL", "PASS", "FAIL", "PASS"]
    assert records[3]["lessons_required"] == ["GLOSSARY-UNDEFINED / 在架"]
    assert records[1]["lessons_required"] == []


def test_log_is_unchanged_without_the_option(library, tmp_path):
    log = tmp_path / "checks.jsonl"
    hook(library, wisdom=None, log_path=log)
    record = json.loads(log.read_text(encoding="utf-8"))
    assert set(record) == {"ts", "trigger", "edited_file", "status", "summary"}


def test_pending_lists_and_dismiss_withdraws(library, capsys):
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    fail_then_fix(library, lambda root: break_term(root, "在架"))

    assert main(["wisdom", "pending", str(library), "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"rule": "GLOSSARY-UNDEFINED", "kind": "term", "subject": "在架", "count": 2}
    ]

    assert main(["wisdom", "dismiss", str(library), "--rule", "GLOSSARY-UNDEFINED"]) == 2
    assert "記録に無い違反" in capsys.readouterr().err

    assert (
        main(["wisdom", "dismiss", str(library), "--rule", "GLOSSARY-UNDEFINED", "--term", "在架"])
        == 0
    )
    capsys.readouterr()
    assert main(["wisdom", "pending", str(library)]) == 0
    assert capsys.readouterr().out.strip() == "登録待ち 0件"
    assert hook(library) == OK


def test_a_term_removed_from_the_glossary_is_no_longer_asked_about(library):
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    glossary = library / "harness" / "glossary.md"
    text = glossary.read_text(encoding="utf-8")
    start = text.index("### 在架")
    glossary.write_text(text[:start] + text[text.index("###", start + 1) :], encoding="utf-8")
    # 用語が無くなると、その用語をタグにした教訓は登録できないので、求めない
    assert hook(library) == OK


def test_hook_command_takes_the_options(library, monkeypatch, capsys):
    import io

    fail_then_fix(library, lambda root: break_term(root, "在架"))
    fail_then_fix(library, lambda root: break_term(root, "在架"))
    text = payload(library / "harness" / "glossary.md")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(library))

    def run(*options: str) -> tuple[int, str]:
        stdin = io.TextIOWrapper(io.BytesIO(text.encode("utf-8")), encoding="utf-8")
        monkeypatch.setattr("sys.stdin", stdin)
        code = main(["hook", *options])
        return code, capsys.readouterr().err

    assert run() == (0, "")
    code, err = run("--wisdom")
    assert code == 2 and "【教訓の登録が必要です】" in err
    assert run("--wisdom", "--wisdom-after", "3") == (0, "")
    code, err = run("--wisdom", "--root", str(library))
    assert f"harness-lint wisdom add {library.as_posix()} --rule" in err


def test_init_can_enable_the_mechanism_in_the_hook_settings(tmp_path):
    assert main(["init", str(tmp_path / "a"), "--domain", "学習塾の申込"]) == 0
    plain = json.loads((tmp_path / "a" / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert set(plain["hooks"]) == {"PostToolUse"}
    assert plain["hooks"]["PostToolUse"][0]["hooks"][0]["command"] == "harness-lint hook"

    assert main(["init", str(tmp_path / "b"), "--domain", "学習塾の申込", "--wisdom"]) == 0
    enabled = json.loads((tmp_path / "b" / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert set(enabled["hooks"]) == {"PostToolUse", "Stop"}
    commands = {
        entry["hooks"][0]["command"] for entries in enabled["hooks"].values() for entry in entries
    }
    assert commands == {"harness-lint hook --wisdom"}
