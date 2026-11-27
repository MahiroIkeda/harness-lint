from __future__ import annotations

import json
import subprocess
import sys

import pytest

from harness_lint import __version__
from harness_lint.cli import main

from .support import SEEDED


def test_check_text_output_lists_each_checker(library, capsys):
    assert main(["check", str(library)]) == 0
    out = capsys.readouterr().out
    assert "[PASS] lint" in out
    assert "[PASS] graph  用語 10語 / 参照 11辺 / ルート 3語" in out
    assert "（is-a 4・has-a 5・制約 2・refine 0）" in out
    assert "[PASS] xref  参照 5件 / 参照先の条項 4種" in out
    assert "[PASS] layers" in out
    assert out.rstrip().endswith("結果: ERROR 0件 / GAP 0件 / WARN 0件")


def test_check_skips_what_is_not_ready(library, capsys):
    (library / "harness" / "xref.yaml").write_text("entries:\n", encoding="utf-8")
    (library / "spec" / "edges.yaml").unlink()
    assert main(["check", str(library)]) == 0
    out = capsys.readouterr().out
    assert "[SKIP] xref" in out and "[SKIP] layers" in out


def test_finding_is_reported_with_path_and_line(library, capsys, monkeypatch):
    monkeypatch.chdir(library)
    path = library / "harness" / "掟.md"
    path.write_text(path.read_text(encoding="utf-8") + "上限は5冊。\n", encoding="utf-8")
    assert main(["lint"]) == 1
    out = capsys.readouterr().out
    line = len(path.read_text(encoding="utf-8").splitlines())
    assert f"harness/掟.md:{line}  ERROR  LAYOUT-NUMBER" in out


def test_json_output_is_machine_readable(library, capsys):
    path = library / "harness" / "constraints.md"
    path.write_text(path.read_text(encoding="utf-8") + "延滞とは、遅れのこと。\n", encoding="utf-8")
    assert main(["check", str(library), "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["version"] == __version__
    assert report["ok"] is True
    assert report["summary"] == {"ERROR": 0, "GAP": 0, "WARN": 1}
    finding = report["checks"][0]["findings"][0]
    assert finding["rule"] == "LAYOUT-DEFINITION"
    assert finding["severity"] == "WARN"
    assert finding["file"].endswith("constraints.md")
    assert isinstance(finding["line"], int)


def test_warning_fails_only_when_asked(library, capsys):
    path = library / "harness" / "constraints.md"
    path.write_text(path.read_text(encoding="utf-8") + "延滞とは、遅れのこと。\n", encoding="utf-8")
    assert main(["lint", str(library)]) == 0
    assert main(["lint", str(library), "--fail-on", "warn"]) == 1
    capsys.readouterr()


def test_github_format_emits_workflow_commands(library, capsys, monkeypatch):
    monkeypatch.chdir(library)
    path = library / "harness" / "掟.md"
    path.write_text(
        path.read_text(encoding="utf-8") + "割合は 100% で、5冊まで。\n", encoding="utf-8"
    )
    assert main(["lint", "--format", "github"]) == 1
    first = capsys.readouterr().out.splitlines()[0]
    assert first.startswith("::error file=harness/掟.md,line=")
    assert ",title=LAYOUT-NUMBER::" in first
    assert "100%25" in first  # 「%」はワークフローコマンドの中ではエスケープする


def test_layers_can_check_another_file(capsys):
    code = main(["layers", "--edges", str(SEEDED / "edges_延滞を追加.yaml"), "--format", "json"])
    report = json.loads(capsys.readouterr().out)
    assert code == 1
    assert [f["rule"] for f in report["checks"][0]["findings"]] == ["R2-CONFLICT"]


def test_graph_prints_mermaid_or_writes_it(library, capsys, tmp_path):
    assert main(["graph", str(library)]) == 0
    assert capsys.readouterr().out.startswith("graph BT\n")

    out_file = tmp_path / "図" / "terms.mmd"
    assert main(["graph", str(library), "--out", str(out_file)]) == 0
    assert out_file.read_text(encoding="utf-8").startswith("graph BT\n")
    assert "graph BT" not in capsys.readouterr().out


def test_graph_json_output_stays_valid_json(library, capsys):
    assert main(["graph", str(library), "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


def test_xref_writes_reference_diagram(library, capsys, tmp_path):
    out_file = tmp_path / "xref.mmd"
    assert main(["xref", str(library), "--out", str(out_file)]) == 0
    assert out_file.read_text(encoding="utf-8").startswith("graph LR\n")
    capsys.readouterr()


def test_xref_reports_missing_spec_files(library, capsys):
    (library / "spec" / "L1_機能規定.md").unlink()
    assert main(["xref", str(library), "--format", "json"]) == 1
    findings = json.loads(capsys.readouterr().out)["checks"][0]["findings"]
    assert [f["rule"] for f in findings] == ["XREF-ENV"]
    assert findings[0]["file"].endswith("L1_機能規定.md")


def test_check_write_graphs_creates_both_diagrams(library, capsys):
    assert main(["check", str(library), "--write-graphs"]) == 0
    assert (library / "harness" / "用語依存グラフ.mmd").is_file()
    assert (library / "harness" / "仕様参照図.mmd").is_file()
    capsys.readouterr()


def test_check_appends_to_log(library, capsys, tmp_path):
    log = tmp_path / "logs" / "checks.jsonl"
    main(["check", str(library), "--log", str(log)])
    main(["check", str(library), "--log", str(log)])
    capsys.readouterr()
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 2
    assert records[0]["trigger"] == "manual"
    assert records[0]["status"] == {
        "lint": "PASS",
        "graph": "PASS",
        "xref": "PASS",
        "layers": "PASS",
    }


def test_impact_lists_dependents(library, capsys):
    assert main(["impact", "L0-1", str(library)]) == 0
    out = capsys.readouterr().out
    assert "「L0-1」を変更したときの波及先（3件）" in out
    assert "L2-1  ← E7: EXCEPTION → L0-1" in out
    assert "（予約済み × 貸出）" in out


def test_impact_unknown_node_exits_2(library, capsys):
    assert main(["impact", "L9-9", str(library)]) == 2
    assert "未定義のID: L9-9" in capsys.readouterr().err


def test_missing_harness_directory_exits_2(tmp_path, capsys):
    assert main(["check", str(tmp_path)]) == 2
    assert "ハーネスのディレクトリがありません" in capsys.readouterr().err


def test_broken_yaml_exits_2(library, capsys):
    (library / "spec" / "edges.yaml").write_text("nodes: [unclosed", encoding="utf-8")
    assert main(["layers", str(library)]) == 2
    assert "YAML として読めません" in capsys.readouterr().err


def test_unknown_command_is_a_usage_error():
    with pytest.raises(SystemExit) as excinfo:
        main(["存在しないコマンド"])
    assert excinfo.value.code == 2


def test_module_is_runnable(library):
    result = subprocess.run(
        [sys.executable, "-m", "harness_lint", "check", str(library)],
        capture_output=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode == 0
    assert "[PASS] lint" in result.stdout


def test_graph_without_glossary_reports_missing_file(library, capsys):
    (library / "harness" / "glossary.md").unlink()
    assert main(["graph", str(library), "--format", "json"]) == 1
    findings = json.loads(capsys.readouterr().out)["checks"][0]["findings"]
    assert [f["rule"] for f in findings] == ["LAYOUT-FILE"]


def test_graph_with_no_terms_cannot_draw(library, capsys):
    (library / "harness" / "glossary.md").write_text("# 用語集\n", encoding="utf-8")
    assert main(["graph", str(library), "--format", "json"]) == 1
    findings = json.loads(capsys.readouterr().out)["checks"][0]["findings"]
    assert [f["rule"] for f in findings] == ["GRAPH-EMPTY"]


def test_xref_without_xref_file_is_an_error(library, capsys):
    (library / "harness" / "xref.yaml").unlink()
    assert main(["xref", str(library), "--format", "json"]) == 1
    findings = json.loads(capsys.readouterr().out)["checks"][0]["findings"]
    assert [f["rule"] for f in findings] == ["XREF-ENV"]
