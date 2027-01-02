"""Policy snapshot and hashes (v0.1.1): same rules, same hash; no raw markers in the record."""

import json

import pytest

from suyangje.domain.catalog import TargetFile
from suyangje.domain.errors import PolicyRejected
from suyangje.domain.ids import digest
from suyangje.main import ROOT
from suyangje.policy.fingerprint import NO_POLICY, changed_checks, plan, policy_record
from suyangje.policy.registry import ScenarioCatalog

RAW = json.loads((ROOT / "config/target_profiles.example.json").read_text("utf-8"))
CATALOG = ScenarioCatalog.load(ROOT / "config")


def record(target="LAB-CONTROL-A", change=None, text=json.dumps):
    data = json.loads(json.dumps(RAW))
    entry = next(t for t in data["targets"] if t["target_id"] == target)
    if change:
        change(entry)
    profile = next(p for p in TargetFile.model_validate_json(text(data)).targets if p.target_id == target)
    return policy_record(profile, CATALOG.get("SCN-001" if target == "LAB-JUICE" else "SCN-002", "0.1.0"), CATALOG)


def reverse_keys(value):
    if isinstance(value, dict):
        return {k: reverse_keys(value[k]) for k in reversed(list(value))}
    return [reverse_keys(v) for v in value] if isinstance(value, list) else value


def test_key_order_and_whitespace_do_not_change_a_hash():
    plain, shuffled = record(), record(text=lambda d: json.dumps(reverse_keys(d), indent=7))
    assert (plain.criteria_hash, plain.target_config_hash) == (shuffled.criteria_hash, shuffled.target_config_hash)
    assert plain.criteria_hash == digest(plain.snapshot)  # the stored snapshot reproduces its own hash


def test_a_and_b_share_criteria_but_not_configuration():
    a, b = record(), record("LAB-CONTROL-B")
    assert a.criteria_hash == b.criteria_hash and a.target_config_hash != b.target_config_hash


@pytest.mark.parametrize("change,check", [
    (lambda t: t["policies"]["CHECK-002"]["required_headers"].pop(), "CHECK-002"),
    (lambda t: t["policies"]["CHECK-003"].update(marker="OTHER"), "CHECK-003"),
    (lambda t: t["policies"]["CHECK-004"]["cases"][0].update(expected="REJECT"), "CHECK-004"),
    (lambda t: t["policies"].pop("CHECK-005"), "CHECK-005"),
    (lambda t: t["policies"]["CHECK-001"].update(verify_configuration=False), "CHECK-001")])
def test_any_rule_change_is_visible_and_named(change, check):
    old, new = record(), record(change=change)
    assert old.criteria_hash != new.criteria_hash and changed_checks(old.snapshot, new.snapshot) == [check]


def test_a_label_or_description_is_not_a_rule():
    old, new = record(), record(change=lambda t: t.update(policy_version="other", scope_summary="x", name="y"))
    assert (old.criteria_hash, old.target_config_hash) == (new.criteria_hash, new.target_config_hash) and new.policy_version == "other"
    moved = record(change=lambda t: t.update(configuration_version="z"))
    assert moved.criteria_hash == old.criteria_hash and moved.target_config_hash != old.target_config_hash


def test_snapshot_holds_no_marker_address_or_secret():
    r = record()
    text = json.dumps([r.snapshot, r.expected])
    assert "SUYANGJE-LAB" not in text and "127.0.0.1" not in text and "marker_digest" in text
    with pytest.raises(PolicyRejected) as refused:
        record(change=lambda t: t["policies"]["CHECK-002"]["required_headers"][0].update(expected="Bearer abcdef123456"))
    assert refused.value.error_code == "POLICY_CONTAINS_SECRET" and "abcdef" not in refused.value.message


def test_plan_separates_run_undefined_and_out_of_scope():
    juice = next(p for p in TargetFile.model_validate(RAW).targets if p.target_id == "LAB-JUICE")
    rows = {r["check_id"]: r for r in plan(juice, CATALOG.get("SCN-001", "0.1.0"), CATALOG)}
    assert {k: v["status"] for k, v in rows.items()} == {"CHECK-001": "RUN", "CHECK-002": "UNDEFINED", "CHECK-003": "UNDEFINED", "CHECK-004": "OUT_OF_SCOPE", "CHECK-005": "OUT_OF_SCOPE",
                                                      "CHECK-006": "OUT_OF_SCOPE", "CHECK-007": "OUT_OF_SCOPE", "CHECK-008": "OUT_OF_SCOPE", "CHECK-009": "OUT_OF_SCOPE"}
    assert "확인하지 않음" in rows["CHECK-001"]["expected_behavior"] and rows["CHECK-002"]["expected_behavior"] == NO_POLICY
