from __future__ import annotations

import re

from harness_lint.findings import Severity
from harness_lint.xref import (
    DEFAULT_ID_PATTERN,
    check_xref,
    collect_spec_ids,
    is_ready,
    missing_spec_files,
    parse_xref,
    render_mermaid,
)

from .support import rules

ID = re.compile(DEFAULT_ID_PATTERN)
SPEC_IDS = {"L0-1", "L1-1", "L2-1"}

SAMPLE = """\
# コメント
entries:
- from: 掟.md#三
  to: L0-1
  note: 上限の値
- from: glossary.md#延滞
  to: L1-1
"""


def test_parse_reads_entries_with_line_numbers():
    entries = parse_xref(SAMPLE)
    assert [(e.source, e.target, e.note, e.line) for e in entries] == [
        ("掟.md#三", "L0-1", "上限の値", 3),
        ("glossary.md#延滞", "L1-1", None, 6),
    ]
    assert entries[0].source_file == "掟.md"
    assert entries[0].anchor == "三"


def test_parse_accepts_fullwidth_colon_and_missing_anchor():
    entries = parse_xref("- from： 掟.md\n  to： L0-1\n")
    assert (entries[0].source_file, entries[0].anchor, entries[0].target) == ("掟.md", "", "L0-1")


def test_clean_xref_passes():
    assert check_xref(parse_xref(SAMPLE), SPEC_IDS, ID) == []


def test_empty_xref_is_an_error():
    assert rules(check_xref([], SPEC_IDS, ID)) == {"XREF-EMPTY"}


def test_reference_must_start_from_the_harness():
    entries = parse_xref("- from: L1_機能規定.md#貸出\n  to: L0-1\n")
    findings = check_xref(entries, SPEC_IDS, ID)
    assert [(f.rule, f.line) for f in findings] == [("XREF-DIRECTION", 1)]


def test_reference_needs_a_target():
    assert rules(check_xref(parse_xref("- from: 掟.md#一\n"), SPEC_IDS, ID)) == {"XREF-NO-TARGET"}


def test_target_must_look_like_a_clause_id():
    entries = parse_xref("- from: 掟.md#一\n  to: 第3条\n")
    assert rules(check_xref(entries, SPEC_IDS, ID)) == {"XREF-PATTERN"}


def test_target_must_exist_in_the_spec():
    entries = parse_xref("- from: 掟.md#一\n  to: L1-99\n")
    findings = check_xref(entries, SPEC_IDS, ID)
    assert rules(findings) == {"XREF-DANGLING"}
    assert "L1-99" in findings[0].message


def test_no_ids_in_spec_is_a_warning_and_skips_existence_check():
    entries = parse_xref("- from: 掟.md#一\n  to: L1-99\n")
    findings = check_xref(entries, set(), ID)
    assert [(f.rule, f.severity) for f in findings] == [("XREF-NO-IDS", Severity.WARN)]


def test_custom_id_pattern():
    pattern = re.compile(r"INV\d+|L[12]-[a-z]")
    entries = parse_xref("- from: 掟.md#一\n  to: INV1\n- from: 掟.md#二\n  to: L2-a\n")
    assert check_xref(entries, {"INV1", "L2-a"}, pattern) == []


def test_collect_spec_ids_reads_markdown_and_yaml(tmp_path):
    (tmp_path / "L0.md").write_text("### L0-1 上限\n", encoding="utf-8")
    (tmp_path / "edges.yaml").write_text("nodes:\n  L1-2: {}\n", encoding="utf-8")
    (tmp_path / "memo.txt").write_text("L2-9\n", encoding="utf-8")
    assert collect_spec_ids(tmp_path, ID) == {"L0-1", "L1-2"}


def test_is_ready_needs_spec_dir_and_at_least_one_entry(tmp_path):
    spec, xref = tmp_path / "spec", tmp_path / "xref.yaml"
    assert not is_ready(spec, xref)
    spec.mkdir()
    xref.write_text("# まだ空\nentries:\n", encoding="utf-8")
    assert not is_ready(spec, xref)
    xref.write_text(SAMPLE, encoding="utf-8")
    assert is_ready(spec, xref)


def test_missing_spec_files_lists_what_is_absent(library):
    assert missing_spec_files(library / "spec") == []
    (library / "spec" / "L2_例外規定.md").unlink()
    assert [p.name for p in missing_spec_files(library / "spec")] == ["L2_例外規定.md"]


def test_mermaid_draws_harness_file_to_clause_with_anchor_label():
    lines = render_mermaid(parse_xref(SAMPLE)).splitlines()
    assert lines[0] == "graph LR"
    assert '  H0["glossary.md"]' in lines
    assert '  S0(["L0-1"])' in lines
    assert "  H1 -->|三| S0" in lines
    assert "  H0 -->|延滞| S1" in lines
