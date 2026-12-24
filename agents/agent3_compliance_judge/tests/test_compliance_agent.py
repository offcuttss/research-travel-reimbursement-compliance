# -*- coding: utf-8 -*-
"""Agent 3 主流程与底座适配层测试。"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

AGENT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = AGENT_DIR.parents[1]
sys.path.insert(0, str(AGENT_DIR))
sys.path.insert(0, str(REPO_ROOT / "skills"))

from common import AgentId, Decision  # noqa: E402
import agent as agent3  # noqa: E402
import compliance_judge  # noqa: E402

POLICIES = json.loads((REPO_ROOT / "data" / "policies.json").read_text(encoding="utf-8"))["versions"]


def make_carry(sample_name, **overrides):
    sample = json.loads((AGENT_DIR / "samples" / sample_name).read_text(encoding="utf-8"))
    sample.update(overrides)
    carry = {
        "task": SimpleNamespace(
            task_id=sample["task_id"],
            receipt_id=sample["receipt_id"],
            expense_date=sample["expense_date"],
            submission_date=sample["submission_date"],
            policy_versions=POLICIES,
            travel_period=sample.get("travel_period"),
        ),
        "policy_version_key": sample["policy_version_key"],
        "extracted_fields": sample["extracted_fields"],
        "clause_ids": sample["clause_ids"],
    }
    return carry, sample


class TestAgentAdapter(unittest.TestCase):
    def test_sample_over_cap(self):
        carry, sample = make_carry("s1_hotel_over_cap.json")
        result = agent3.run(SimpleNamespace(agent_id=AgentId.COMPLIANCE_JUDGE), carry)
        marks = result["output"]["compliance_marks"]
        self.assertEqual(result["decision"], Decision.NEEDS_SUPPLEMENT.value)
        self.assertEqual({m["item"] for m in marks}, set(sample["expected_marks"]))
        cap = next(m for m in marks if m["item"] == "hotel_nightly_cap")
        self.assertEqual(cap["exceeds_by"], 220.0)
        self.assertEqual(cap["clause"], "V2023-A3")
        self.assertIn("V2023-A3", result["hit_rules"])
        self.assertIn("compliance.amount.exceeds", result["hit_rules"])

    def test_sample_boundary_v2023_not_submission_date(self):
        carry, sample = make_carry("s2_boundary_v2023.json")
        result = agent3.run(SimpleNamespace(agent_id=AgentId.COMPLIANCE_JUDGE), carry)
        marks = result["output"]["compliance_marks"]
        self.assertEqual(result["decision"], Decision.NEEDS_SUPPLEMENT.value)
        cap = next(m for m in marks if m["item"] == "hotel_nightly_cap")
        self.assertEqual(cap["exceeds_by"], 50.0)
        self.assertEqual(cap["clause"], "V2023-A3")
        # submission_date 落在 V2024，但版本仍按发生日 V2023
        self.assertEqual(result["input"]["policy_version_key"], "V2023")

    def test_sample_v2024_all_pass(self):
        carry, _ = make_carry("s3_v2024_ok.json")
        result = agent3.run(SimpleNamespace(agent_id=AgentId.COMPLIANCE_JUDGE), carry)
        self.assertEqual(result["decision"], Decision.PASS_PRECHECK.value)
        self.assertEqual(result["output"]["compliance_marks"], [])
        self.assertEqual(result["hit_rules"], [])

    def test_sample_insufficient_evidence(self):
        carry, sample = make_carry("s4_insufficient_evidence.json")
        result = agent3.run(SimpleNamespace(agent_id=AgentId.COMPLIANCE_JUDGE), carry)
        marks = result["output"]["compliance_marks"]
        self.assertEqual(result["decision"], Decision.PENDING_MANUAL_REVIEW.value)
        self.assertTrue(set(sample["expected_marks"]).issubset({m["item"] for m in marks}))

    def test_write_boundary_only_compliance_marks(self):
        carry, _ = make_carry("s1_hotel_over_cap.json")
        result = agent3.run(SimpleNamespace(agent_id=AgentId.COMPLIANCE_JUDGE), carry)
        self.assertEqual(list(result["output"].keys()), ["compliance_marks"])

    def test_reject_wrong_agent_dispatch(self):
        carry, _ = make_carry("s1_hotel_over_cap.json")
        with self.assertRaises(ValueError):
            agent3.run(SimpleNamespace(agent_id=AgentId.FIELD_EXTRACTOR), carry)

    def test_no_forbidden_approval_language(self):
        carry, _ = make_carry("s3_v2024_ok.json")
        result = agent3.run(SimpleNamespace(agent_id=AgentId.COMPLIANCE_JUDGE), carry)
        self.assertNotIn("已通过报销", str(result))
        self.assertNotIn("approved for reimbursement", str(result).lower())


class TestDecisionLogic(unittest.TestCase):
    def test_blocking_beats_warning(self):
        marks = [
            {"severity": compliance_judge.SEVERITY_WARNING},
            {"severity": compliance_judge.SEVERITY_BLOCKING},
        ]
        self.assertEqual(compliance_judge.decide(marks), Decision.NEEDS_SUPPLEMENT.value)

    def test_only_warning_is_manual_review(self):
        self.assertEqual(
            compliance_judge.decide([{"severity": compliance_judge.SEVERITY_WARNING}]),
            Decision.PENDING_MANUAL_REVIEW.value,
        )

    def test_empty_marks_is_pass_precheck_hint_only(self):
        self.assertEqual(compliance_judge.decide([]), Decision.PASS_PRECHECK.value)

    def test_empty_fields_fail_closed(self):
        result = compliance_judge.ComplianceJudgeAgent().run(
            fields={}, clause_ids=[], policy_version_key=None, policy_versions=POLICIES
        )
        self.assertEqual(result["decision"], Decision.PENDING_MANUAL_REVIEW.value)
        self.assertTrue(any(m["item"] == "judgement_basis" for m in result["compliance_marks"]))


if __name__ == "__main__":
    unittest.main()
