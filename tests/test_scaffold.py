from __future__ import annotations

import json

from harness_lint.cli import main
from harness_lint.scaffold import scaffold


def test_fresh_scaffold_passes_lint_and_graph(tmp_path, capsys):
    target = tmp_path / "学習塾"
    assert main(["init", str(target), "--domain", "学習塾の申込"]) == 0
    capsys.readouterr()

    assert main(["check", str(target), "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    status = {c["name"]: c["status"] for c in report["checks"]}
    assert status == {"lint": "PASS", "graph": "PASS", "xref": "SKIP", "layers": "SKIP"}
    assert report["summary"] == {"ERROR": 0, "GAP": 0, "WARN": 0}


def test_scaffold_fills_in_the_domain(tmp_path):
    scaffold(tmp_path, "学習塾の申込")
    assert "# 掟 — 学習塾の申込ハーネス" in (tmp_path / "harness" / "掟.md").read_text(
        encoding="utf-8"
    )
    assert "### 学習塾の申込\n上位: なし" in (tmp_path / "harness" / "glossary.md").read_text(
        encoding="utf-8"
    )


def test_scaffold_registers_the_post_tool_use_hook(tmp_path):
    scaffold(tmp_path, "図書館")
    settings = json.loads((tmp_path / ".claude" / "settings.json").read_text(encoding="utf-8"))
    group = settings["hooks"]["PostToolUse"][0]
    assert group["matcher"] == "Edit|Write"
    assert group["hooks"][0] == {"type": "command", "command": "harness-lint hook", "timeout": 60}


def test_scaffold_can_skip_the_hook(tmp_path):
    scaffold(tmp_path, "図書館", with_hook=False)
    assert not (tmp_path / ".claude").exists()


def test_scaffold_does_not_overwrite_without_force(tmp_path):
    scaffold(tmp_path, "図書館")
    okite = tmp_path / "harness" / "掟.md"
    okite.write_text("# 書きかけの掟\n", encoding="utf-8")

    messages = scaffold(tmp_path, "図書館")
    assert okite.read_text(encoding="utf-8") == "# 書きかけの掟\n"
    assert all(m.startswith("skip") for m in messages)

    scaffold(tmp_path, "図書館", force=True)
    assert okite.read_text(encoding="utf-8").startswith("# 掟 — 図書館ハーネス")
