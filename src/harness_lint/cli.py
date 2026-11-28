"""コマンドラインの入口。

終了コード:
    0 … 合格（--fail-on で指定した重さ以上の指摘が無い）
    1 … 指摘あり
    2 … 検査を実行できなかった（ディレクトリが無い、YAML が読めない、引数の誤りなど）
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from harness_lint import __version__, glossary, layers, recall, recurrence, wisdom, xref
from harness_lint.findings import Severity
from harness_lint.hook import WisdomOptions, append_log, resolve_root, run_hook
from harness_lint.layers import SpecFormatError
from harness_lint.layout import (
    DEFAULT_MAX_LINES,
    DEFAULT_MAX_LINES_OKITE,
    HarnessNotFoundError,
)
from harness_lint.report import FORMATS, render
from harness_lint.runner import (
    CheckResult,
    Project,
    Status,
    any_failed,
    append_lesson,
    blocking_findings,
    load_glossary,
    load_graph,
    load_lessons,
    load_state,
    load_vocabulary,
    run_all,
    run_graph,
    run_layers,
    run_lint,
    run_wisdom,
    run_xref,
    save_state,
)
from harness_lint.scaffold import scaffold

EXIT_OK, EXIT_FINDINGS, EXIT_UNUSABLE = 0, 1, 2

TERM_GRAPH_FILE = "用語依存グラフ.mmd"
XREF_GRAPH_FILE = "仕様参照図.mmd"

_FAIL_ON = {"error": Severity.ERROR, "gap": Severity.GAP, "warn": Severity.WARN}


def _add_project_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "root", nargs="?", type=Path, default=Path(), help="プロジェクトのルート（既定: 現在地）"
    )
    parser.add_argument("--harness-dir", type=Path, help="ハーネスの場所（既定: ROOT/harness）")
    parser.add_argument("--spec-dir", type=Path, help="仕様の場所（既定: ROOT/spec）")


def _add_output_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--format", choices=FORMATS, default="text", help="出力形式")
    parser.add_argument(
        "--fail-on",
        choices=tuple(_FAIL_ON),
        default="gap",
        help="この重さ以上の指摘があれば終了コード 1 にする（既定: gap）",
    )


def _add_id_pattern(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--id-pattern",
        default=xref.DEFAULT_ID_PATTERN,
        help=f"仕様の条項IDの正規表現（既定: {xref.DEFAULT_ID_PATTERN}）",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="harness-lint",
        description="ハーネス（掟・constraints・glossary）と階層化仕様を決定的に検査する。",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    check = commands.add_parser("check", help="すべての検査をまとめて実行する")
    _add_project_options(check)
    _add_output_options(check)
    _add_id_pattern(check)
    check.add_argument(
        "--write-graphs", action="store_true", help="用語依存グラフと仕様参照図を書き出す"
    )
    check.add_argument("--log", type=Path, help="検査結果を JSON Lines で追記するファイル")

    lint = commands.add_parser("lint", help="レイアウト規約を検査する")
    _add_project_options(lint)
    _add_output_options(lint)
    lint.add_argument("--max-lines", type=int, default=DEFAULT_MAX_LINES)
    lint.add_argument("--max-lines-okite", type=int, default=DEFAULT_MAX_LINES_OKITE)

    graph = commands.add_parser("graph", help="用語の依存関係を検査し、Mermaid の図を出す")
    _add_project_options(graph)
    _add_output_options(graph)
    graph.add_argument("--out", type=Path, help="図の書き出し先（省略時は標準出力）")

    xref_parser = commands.add_parser("xref", help="ハーネス → 仕様の参照表を検査する")
    _add_project_options(xref_parser)
    _add_output_options(xref_parser)
    _add_id_pattern(xref_parser)
    xref_parser.add_argument("--out", type=Path, help="参照図（Mermaid）の書き出し先")

    layers_parser = commands.add_parser("layers", help="階層化仕様（edges.yaml）を検査する")
    _add_project_options(layers_parser)
    _add_output_options(layers_parser)
    layers_parser.add_argument(
        "--edges", type=Path, help="検査するファイル（既定: SPEC/edges.yaml）"
    )

    impact = commands.add_parser("impact", help="条項を変更したときの波及先を列挙する")
    impact.add_argument("node", help="変更しようとしている条項または行為のID")
    _add_project_options(impact)
    impact.add_argument("--edges", type=Path, help="読むファイル（既定: SPEC/edges.yaml）")

    hook = commands.add_parser("hook", help="Claude Code のフック（PostToolUse・Stop）として動く")
    hook.add_argument("--root", type=Path, help="プロジェクトのルート（既定: CLAUDE_PROJECT_DIR）")
    hook.add_argument("--harness-dir", type=Path)
    hook.add_argument("--spec-dir", type=Path)
    hook.add_argument("--fail-on", choices=tuple(_FAIL_ON), default="error")
    hook.add_argument("--log", type=Path, help="検査結果を JSON Lines で追記するファイル")
    _add_id_pattern(hook)
    hook.add_argument(
        "--wisdom",
        action="store_true",
        help="違反の繰り返しを数え、教訓の登録を求め、関係する教訓を指摘に添える",
    )
    _add_after(hook)
    hook.add_argument(
        "--wisdom-limit",
        type=int,
        default=recall.DEFAULT_LIMIT,
        metavar="N",
        help=f"指摘に添える教訓の数の上限（既定: {recall.DEFAULT_LIMIT}）",
    )
    _add_distance(hook)

    _add_wisdom_commands(commands.add_parser("wisdom", help="教訓を登録・検査・一覧する"))

    init = commands.add_parser("init", help="新しいドメインのハーネスの雛形を作る")
    init.add_argument("target", type=Path, help="雛形を作るディレクトリ")
    init.add_argument("--domain", required=True, help="ドメインの名前（例: 図書館蔵書管理）")
    init.add_argument("--force", action="store_true", help="既にあるファイルを上書きする")
    init.add_argument("--no-hook", action="store_true", help=".claude/settings.json を作らない")
    init.add_argument(
        "--wisdom", action="store_true", help="フックの設定で、教訓の仕組みを有効にする"
    )
    return parser


def _add_tag_options(parser: argparse.ArgumentParser, purpose: str) -> None:
    parser.add_argument(
        "--rule", action="append", default=[], metavar="ID", help=f"{purpose}規則ID（複数可）"
    )
    parser.add_argument(
        "--term", action="append", default=[], metavar="NAME", help=f"{purpose}用語（複数可）"
    )
    parser.add_argument(
        "--clause", action="append", default=[], metavar="ID", help=f"{purpose}条項ID（複数可）"
    )


def _add_after(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--wisdom-after",
        type=int,
        default=recurrence.DEFAULT_AFTER,
        metavar="N",
        help=f"N回目の違反が直ったときに教訓を求める（既定: {recurrence.DEFAULT_AFTER}）",
    )


def _add_distance(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--wisdom-distance",
        type=int,
        default=recall.DEFAULT_DISTANCE,
        metavar="N",
        help=f"用語のつながりを何歩までたどって教訓を探すか（既定: {recall.DEFAULT_DISTANCE}）",
    )


def _add_wisdom_commands(parser: argparse.ArgumentParser) -> None:
    commands = parser.add_subparsers(dest="wisdom_command", required=True, metavar="WISDOM_COMMAND")

    add = commands.add_parser("add", help="教訓を検査してから登録する")
    _add_project_options(add)
    _add_id_pattern(add)
    _add_tag_options(add, "タグに付ける")
    add.add_argument("--text", required=True, help=f"教訓の文章（{wisdom.MAX_TEXT}字まで）")

    check = commands.add_parser("check", help="登録済みの教訓をすべて検査する")
    _add_project_options(check)
    _add_output_options(check)
    _add_id_pattern(check)

    listing = commands.add_parser("list", help="登録済みの教訓を一覧する")
    _add_project_options(listing)
    _add_tag_options(listing, "絞り込む")
    listing.add_argument("--format", choices=("text", "json"), default="text", help="出力形式")

    candidates = commands.add_parser(
        "candidates",
        help="違反に関係する教訓の候補を、並べた順に出す（並べ替えの処理をつなぐための出力）",
    )
    _add_project_options(candidates)
    _add_id_pattern(candidates)
    _add_tag_options(candidates, "問い合わせる")
    candidates.add_argument(
        "--from-check",
        action="store_true",
        help="いま検査で見つかる違反を問い合わせにする（--rule などに足される）",
    )
    candidates.add_argument(
        "--fail-on",
        choices=tuple(_FAIL_ON),
        default="error",
        help="--from-check で、この重さ以上の指摘を問い合わせにする（既定: error）",
    )
    _add_distance(candidates)
    candidates.add_argument(
        "--limit", type=int, metavar="N", help="先頭のN件だけ出す（既定: 全件）"
    )
    candidates.add_argument("--format", choices=("text", "json"), default="text", help="出力形式")

    waiting = commands.add_parser("pending", help="教訓の登録を待っている違反を一覧する")
    _add_project_options(waiting)
    _add_id_pattern(waiting)
    _add_after(waiting)
    waiting.add_argument("--format", choices=("text", "json"), default="text", help="出力形式")

    dismiss = commands.add_parser("dismiss", help="ある違反について、教訓を求めないことにする")
    _add_project_options(dismiss)
    dismiss.add_argument("--rule", required=True, metavar="ID", help="規則ID")
    subject = dismiss.add_mutually_exclusive_group()
    subject.add_argument("--term", metavar="NAME", help="用語")
    subject.add_argument("--clause", metavar="ID", help="条項ID")


def _project(args: argparse.Namespace) -> Project:
    return Project.at(args.root, args.harness_dir, args.spec_dir)


def _finish(results: list[CheckResult], fmt: str) -> int:
    print(render(results, fmt))
    return EXIT_FINDINGS if any_failed(results) else EXIT_OK


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _cmd_check(args: argparse.Namespace) -> int:
    project = _project(args)
    results = run_all(project, _FAIL_ON[args.fail_on], args.id_pattern)
    if args.write_graphs:
        if (terms := load_glossary(project)) is not None and terms.terms:
            _write(project.harness_dir / TERM_GRAPH_FILE, glossary.render_mermaid(terms))
        if xref.is_ready(project.spec_dir, project.xref_path):
            entries = xref.parse_xref(project.xref_path.read_text(encoding="utf-8"))
            _write(project.harness_dir / XREF_GRAPH_FILE, xref.render_mermaid(entries))
    if args.log:
        append_log(args.log, "manual", None, results)
    return _finish(results, args.format)


def _cmd_lint(args: argparse.Namespace) -> int:
    result = run_lint(
        _project(args),
        _FAIL_ON[args.fail_on],
        max_lines=args.max_lines,
        max_lines_okite=args.max_lines_okite,
    )
    return _finish([result], args.format)


def _cmd_graph(args: argparse.Namespace) -> int:
    project = _project(args)
    result = run_graph(project, _FAIL_ON[args.fail_on])
    terms = load_glossary(project)
    if terms is not None and terms.terms:
        diagram = glossary.render_mermaid(terms)
        if args.out:
            _write(args.out, diagram)
        elif args.format == "text":
            print(diagram)
    return _finish([result], args.format)


def _cmd_xref(args: argparse.Namespace) -> int:
    project = _project(args)
    result = run_xref(project, _FAIL_ON[args.fail_on], args.id_pattern)
    if args.out and project.xref_path.is_file():
        entries = xref.parse_xref(project.xref_path.read_text(encoding="utf-8"))
        _write(args.out, xref.render_mermaid(entries))
    return _finish([result], args.format)


def _cmd_layers(args: argparse.Namespace) -> int:
    result = run_layers(_project(args), _FAIL_ON[args.fail_on], edges_path=args.edges)
    return _finish([result], args.format)


def _cmd_impact(args: argparse.Namespace) -> int:
    spec = layers.load_spec(args.edges or _project(args).edges_path)
    try:
        result = layers.impact(spec, args.node)
    except KeyError:
        print(f"未定義のID: {args.node}", file=sys.stderr)
        return EXIT_UNUSABLE
    print(f"「{result.node}」を変更したときの波及先（{len(result.dependents)}件）")
    for name, reason in result.dependents.items():
        print(f"  {name}  ← {reason}")
    if result.cells:
        print("定義が影響を受けうる（状態 × イベント）")
        for state, event, defined_by in result.cells:
            print(f"  （{state} × {event}）  defined_by={defined_by}")
    return EXIT_OK


def _wisdom_options(args: argparse.Namespace) -> WisdomOptions:
    # 登録のコマンドを案内するとき、フックと同じ場所を見るように引数を添える
    command_args: list[str] = []
    if args.root is not None:
        command_args.append(args.root.as_posix())
    for option, value in (("--harness-dir", args.harness_dir), ("--spec-dir", args.spec_dir)):
        if value is not None:
            command_args += [option, value.as_posix()]
    if args.id_pattern != xref.DEFAULT_ID_PATTERN:
        command_args += ["--id-pattern", f"'{args.id_pattern}'"]
    return WisdomOptions(
        after=args.wisdom_after,
        limit=args.wisdom_limit,
        distance=args.wisdom_distance,
        command_args=tuple(command_args),
    )


def _cmd_hook(args: argparse.Namespace) -> int:
    root = resolve_root(args.root)
    project = Project.at(root, args.harness_dir, args.spec_dir)
    payload = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    code, message = run_hook(
        payload,
        project,
        root,
        threshold=_FAIL_ON[args.fail_on],
        id_pattern=args.id_pattern,
        log_path=args.log,
        wisdom=_wisdom_options(args) if args.wisdom else None,
    )
    if message:
        print(message, file=sys.stderr)
    return code


def _wisdom_add(args: argparse.Namespace) -> int:
    project = _project(args)
    lessons, findings = load_lessons(project)
    if findings:
        # 壊れた行があると連番を正しく振れないので、先に直してもらう
        print(render([run_wisdom(project, Severity.ERROR, args.id_pattern)], "text"))
        print("登録済みの教訓に問題があります。先に直してください。", file=sys.stderr)
        return EXIT_FINDINGS
    lesson = wisdom.new_lesson(
        lessons, rules=args.rule, terms=args.term, clauses=args.clause, text=args.text
    )
    findings = wisdom.check_lessons([lesson], load_vocabulary(project, args.id_pattern), None)
    if findings:
        print(render([CheckResult("wisdom", Status.FAIL, findings)], "text"))
        print("教訓は登録されていません。指摘を直して、もう一度登録してください。", file=sys.stderr)
        return EXIT_FINDINGS
    append_lesson(project, lesson)
    print(f"登録: {lesson.label}")
    return EXIT_OK


def _wisdom_check(args: argparse.Namespace) -> int:
    result = run_wisdom(_project(args), _FAIL_ON[args.fail_on], args.id_pattern)
    return _finish([result], args.format)


def _wisdom_list(args: argparse.Namespace) -> int:
    lessons, _ = load_lessons(_project(args))
    chosen = wisdom.select(lessons, rules=args.rule, terms=args.term, clauses=args.clause)
    if args.format == "json":
        print(json.dumps([lesson.to_dict() for lesson in chosen], ensure_ascii=False, indent=2))
    else:
        for lesson in chosen:
            print(f"{lesson.label}  {lesson.text}")
        print(f"教訓 {len(chosen)}件")
    return EXIT_OK


def _wisdom_candidates(args: argparse.Namespace) -> int:
    project = _project(args)
    rules, subjects = set(args.rule), {*args.term, *args.clause}
    if args.from_check:
        threshold = _FAIL_ON[args.fail_on]
        found = blocking_findings(run_all(project, threshold, args.id_pattern), threshold)
        query = recall.query_of(found, load_vocabulary(project, args.id_pattern))
        rules |= query.rules
        subjects |= query.subjects
    query = recall.Query(frozenset(rules), frozenset(subjects))
    ranked = recall.rank(load_lessons(project)[0], query, load_graph(project), args.wisdom_distance)
    if args.limit is not None:
        ranked = ranked[: max(args.limit, 0)]
    if args.format == "json":
        document = {
            "version": __version__,
            "query": {"rules": sorted(query.rules), "subjects": sorted(query.subjects)},
            "max_distance": args.wisdom_distance,
            "candidates": [c.to_dict(position) for position, c in enumerate(ranked, 1)],
        }
        print(json.dumps(document, ensure_ascii=False, indent=2))
    else:
        for position, candidate in enumerate(ranked, 1):
            lesson = candidate.lesson
            where = f"階層{candidate.tier}・距離{candidate.distance}"
            print(f"{position}. （{where}）{lesson.label}  {lesson.text}")
        print(f"候補 {len(ranked)}件")
    return EXIT_OK


def _wisdom_pending(args: argparse.Namespace) -> int:
    project = _project(args)
    state = load_state(args.root)
    waiting = recurrence.pending(
        state,
        load_lessons(project)[0],
        load_vocabulary(project, args.id_pattern),
        args.wisdom_after,
    )
    if args.format == "json":
        items = [
            {"rule": k.rule, "kind": k.kind, "subject": k.subject, "count": state[k].count}
            for k in waiting
        ]
        print(json.dumps(items, ensure_ascii=False, indent=2))
    else:
        for key in waiting:
            print(f"{key.label}（{state[key].count}回）")
        print(f"登録待ち {len(waiting)}件")
    return EXIT_OK


def _wisdom_dismiss(args: argparse.Namespace) -> int:
    if args.term:
        key = recurrence.Key(args.rule, recurrence.TERM, args.term)
    elif args.clause:
        key = recurrence.Key(args.rule, recurrence.CLAUSE, args.clause)
    else:
        key = recurrence.Key(args.rule)
    state = load_state(args.root)
    if key not in state:
        print(f"記録に無い違反です: {key.label}", file=sys.stderr)
        return EXIT_UNUSABLE
    save_state(args.root, recurrence.dismiss(state, key))
    print(f"取り下げ: {key.label}")
    return EXIT_OK


_WISDOM_COMMANDS = {
    "add": _wisdom_add,
    "check": _wisdom_check,
    "list": _wisdom_list,
    "candidates": _wisdom_candidates,
    "pending": _wisdom_pending,
    "dismiss": _wisdom_dismiss,
}


def _cmd_wisdom(args: argparse.Namespace) -> int:
    return _WISDOM_COMMANDS[args.wisdom_command](args)


def _cmd_init(args: argparse.Namespace) -> int:
    messages = scaffold(
        args.target,
        args.domain,
        force=args.force,
        with_hook=not args.no_hook,
        with_wisdom=args.wisdom,
    )
    for message in messages:
        print(message)
    print(f"次に: harness-lint check {args.target.as_posix()}")
    return EXIT_OK


_COMMANDS = {
    "check": _cmd_check,
    "lint": _cmd_lint,
    "graph": _cmd_graph,
    "xref": _cmd_xref,
    "layers": _cmd_layers,
    "impact": _cmd_impact,
    "hook": _cmd_hook,
    "wisdom": _cmd_wisdom,
    "init": _cmd_init,
}


def _use_utf8() -> None:
    """Windows の既定の文字コードでも日本語の出力が崩れないようにする。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(ValueError, OSError):
                reconfigure(encoding="utf-8", errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    _use_utf8()
    args = build_parser().parse_args(argv)
    try:
        return _COMMANDS[args.command](args)
    except (HarnessNotFoundError, SpecFormatError) as exc:
        print(f"harness-lint: {exc}", file=sys.stderr)
        return EXIT_UNUSABLE


if __name__ == "__main__":
    sys.exit(main())
