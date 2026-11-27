from __future__ import annotations

import copy

import pytest
import yaml

from harness_lint.findings import Severity
from harness_lint.layers import (
    SpecFormatError,
    ancestors,
    check_layers,
    impact,
    load_spec,
)

from .support import EXAMPLE, SEEDED, rules


@pytest.fixture
def spec():
    return load_spec(EXAMPLE / "spec" / "edges.yaml")


def test_example_spec_passes(spec):
    assert check_layers(spec) == []


# --- R1 ---------------------------------------------------------------------


@pytest.mark.parametrize("key", ["from", "to"])
def test_r1_edge_endpoint_must_exist(spec, key):
    spec["edges"][0][key] = "L9-9"
    findings = [f for f in check_layers(spec) if f.rule == "R1-DANGLING"]
    assert len(findings) == 1
    assert findings[0].severity is Severity.ERROR
    assert "E1" in findings[0].message and "L9-9" in findings[0].message


def test_r1_applies_to_must_exist(spec):
    exception = next(e for e in spec["edges"] if e["type"] == "EXCEPTION")
    exception["applies_to"] = "無い行為"
    assert "R1-DANGLING" in rules(check_layers(spec))


# --- R2 ---------------------------------------------------------------------


def test_r2_exception_that_does_not_name_a_constraint_is_a_gap():
    seeded = load_spec(SEEDED / "edges_延滞を追加.yaml")
    findings = check_layers(seeded)
    assert [(f.rule, f.severity) for f in findings] == [("R2-CONFLICT", Severity.GAP)]
    assert "取置き貸出" in findings[0].message and "L0-3" in findings[0].message


def test_r2_is_resolved_by_naming_the_constraint_in_overrides():
    seeded = load_spec(SEEDED / "edges_延滞を追加.yaml")
    exception = next(e for e in seeded["edges"] if e["type"] == "EXCEPTION")
    exception["overrides"].append("L0-3")
    assert check_layers(seeded) == []


def test_r2_constraint_on_parent_action_reaches_subtypes(spec):
    exception = next(e for e in spec["edges"] if e["type"] == "EXCEPTION")
    exception["overrides"] = []
    findings = check_layers(spec)
    assert rules(findings) == {"R2-CONFLICT"}
    assert "L0-1" in findings[0].message


def test_r2_ignores_constraints_on_unrelated_actions(spec):
    # 予約にかかる制約（L0-2）は、取置き貸出の例外とは衝突しない
    assert all(f.rule != "R2-CONFLICT" for f in check_layers(spec))


# --- R3 ---------------------------------------------------------------------


def test_r3_reachable_cell_without_a_claim_is_a_gap(spec):
    removed = spec["coverage"]["claims"].pop(0)
    findings = check_layers(spec)
    assert [(f.rule, f.severity) for f in findings] == [("R3-UNCOVERED", Severity.GAP)]
    assert removed["state"] in findings[0].message and removed["event"] in findings[0].message


def test_r3_claim_on_unreachable_cell_is_an_error(spec):
    spec["coverage"]["claims"].append({"state": "在架", "event": "返却", "defined_by": ["L1-2"]})
    findings = check_layers(spec)
    assert [(f.rule, f.severity) for f in findings] == [("R3-COVERAGE", Severity.ERROR)]


def test_r3_claim_must_cite_known_clauses(spec):
    spec["coverage"]["claims"][0]["defined_by"] = ["L1-99"]
    assert rules(check_layers(spec)) == {"R3-COVERAGE"}


def test_r3_default_no_effect_is_an_accepted_claim(spec):
    spec["coverage"]["claims"][0]["defined_by"] = ["default_no_effect"]
    assert check_layers(spec) == []


# --- R4 ---------------------------------------------------------------------


def test_r4_refines_must_point_from_child_to_parent(spec):
    refines = spec["edges"][0]
    refines["from"], refines["to"] = refines["to"], refines["from"]
    findings = check_layers(spec)
    assert rules(findings) == {"R4-LAYER"}
    assert "REFINES" in findings[0].message


def test_r4_refines_within_the_same_layer_is_allowed(spec):
    spec["edges"].append({"id": "E9", "type": "REFINES", "from": "L1-2", "to": "L1-1"})
    assert check_layers(spec) == []


def test_r4_exception_may_only_lift_an_invariant(spec):
    exception = next(e for e in spec["edges"] if e["type"] == "EXCEPTION")
    exception["to"] = "L1-1"
    assert "R4-LAYER" in rules(check_layers(spec))


# --- 行為の継承 ----------------------------------------------------------------


def test_ancestors_follows_subtype_chain():
    actions = {
        "貸出": {},
        "取置き貸出": {"subtype_of": "貸出"},
        "館内貸出": {"subtype_of": "取置き貸出"},
    }
    assert ancestors("館内貸出", actions) == ["館内貸出", "取置き貸出", "貸出"]
    assert ancestors("貸出", actions) == ["貸出"]


def test_ancestors_stops_on_cyclic_subtypes():
    actions = {"甲": {"subtype_of": "乙"}, "乙": {"subtype_of": "甲"}}
    assert ancestors("甲", actions) == ["甲", "乙"]


def test_empty_actions_block_is_tolerated():
    assert check_layers({"nodes": {"L0-S": {"layer": 0}}, "actions": None, "edges": []}) == []


# --- 波及分析 -----------------------------------------------------------------


def test_impact_of_an_invariant_reaches_exception_and_actions(spec):
    result = impact(spec, "L0-1")
    assert list(result.dependents) == ["L2-1", "取置き貸出", "貸出"]
    assert result.dependents["貸出"].startswith("E5: CONSTRAINT")
    assert result.cells == [("予約済み", "貸出", ["L1-1", "L2-1"])]


def test_impact_is_transitive(spec):
    result = impact(spec, "L0-S")
    # L0-S ← L1-1（詳細化）← L2-1（詳細化）と、2段たどって届く
    assert {"L1-1", "L1-2", "L1-3", "L2-1"} <= set(result.dependents)
    assert result.dependents["L2-1"] == "E4: REFINES → L1-1"
    assert len(result.cells) == len(spec["coverage"]["claims"])


def test_impact_of_a_leaf_is_empty_but_lists_its_own_cells(spec):
    result = impact(spec, "L1-2")
    assert result.dependents == {}
    assert result.cells == [("貸出中", "返却", ["L1-2"])]


def test_impact_reaches_subtype_actions(spec):
    assert "取置き貸出" in impact(spec, "貸出").dependents


def test_impact_rejects_unknown_node(spec):
    with pytest.raises(KeyError):
        impact(spec, "L9-9")


def test_impact_does_not_modify_the_spec(spec):
    before = copy.deepcopy(spec)
    impact(spec, "L0-S")
    assert spec == before


# --- 読み込み -----------------------------------------------------------------


def test_load_spec_rejects_missing_file(tmp_path):
    with pytest.raises(SpecFormatError):
        load_spec(tmp_path / "edges.yaml")


@pytest.mark.parametrize("content", ["nodes: [unclosed", "- just\n- a list\n"])
def test_load_spec_rejects_malformed_content(tmp_path, content):
    path = tmp_path / "edges.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(SpecFormatError):
        load_spec(path)


def test_seeded_file_differs_from_example_only_by_the_added_clause():
    base = yaml.safe_load((EXAMPLE / "spec" / "edges.yaml").read_text(encoding="utf-8"))
    seeded = yaml.safe_load((SEEDED / "edges_延滞を追加.yaml").read_text(encoding="utf-8"))
    assert set(seeded["nodes"]) - set(base["nodes"]) == {"L0-3"}
    assert {e["id"] for e in seeded["edges"]} - {e["id"] for e in base["edges"]} == {"E8"}
    assert seeded["coverage"] == base["coverage"]
