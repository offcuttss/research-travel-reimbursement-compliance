"""Unit tests for the three lead-owned base skills.

Run from the repository root:
    python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills"))

from audit_logger import AuditLoggerSkill, load_audit_log  # noqa: E402
from common import AGENT_ORDER, AgentId, Decision, DelegationContract, Task  # noqa: E402
from contract_validator import ContractValidatorSkill, validate_delegation  # noqa: E402
from orchestrator import OrchestratorSkill  # noqa: E402


POLICIES = {
    "V2023": {"effective_from": "2022-01-01", "effective_until": "2023-12-31", "clauses": ["V2023-A3"]},
    "V2024": {"effective_from": "2024-01-01", "effective_until": None, "clauses": ["V2024-A3"]},
}


def make_task(expense_date: str = "2023-06-15", submission_date: str = "2024-01-10") -> Task:
    return Task(
        task_id="T-1",
        receipt_id="R-1",
        receipt_description={"date": expense_date, "amount": 720.0, "category": "hotel", "header": "Lab"},
        expense_date=expense_date,
        submission_date=submission_date,
        policy_versions=POLICIES,
    )


def stub_runner(step, carry):
    if step.agent_id == AgentId.FIELD_EXTRACTOR:
        return {
            "decision": Decision.NEEDS_SUPPLEMENT,
            "output": {"fields": {"date": "2023-06-15", "amount": 720.0}, "missing_fields": ["header"]},
            "hit_rules": ["extract.header.missing"],
        }
    if step.agent_id == AgentId.COMPLIANCE_JUDGE:
        return {
            "decision": Decision.NEEDS_SUPPLEMENT,
            "output": {"compliance_marks": [{"flag": "超标", "clause": "V2023-A3"}]},
            "hit_rules": ["V2023-A3"],
        }
    if step.agent_id == AgentId.SUPPLEMENT_HINT:
        return {
            "decision": Decision.NEEDS_SUPPLEMENT,
            "output": {"items": ["请补充发票抬头", "请说明酒店超标原因"]},
            "hit_rules": ["hint.merge_issues"],
        }
    return {"decision": Decision.PASS_PRECHECK, "output": {"ok": True}, "hit_rules": []}


class TestOrchestrator(unittest.TestCase):
    def setUp(self):
        self.skill = OrchestratorSkill()

    def test_sequential_order(self):
        plan = self.skill.plan(make_task())
        self.assertEqual([s.agent_id for s in plan.steps], AGENT_ORDER)
        self.assertEqual(plan.pattern, "sequential")

    def test_policy_version_by_expense_date_not_submission_date(self):
        task = make_task(expense_date="2023-06-15", submission_date="2024-01-10")
        plan = self.skill.plan(task)
        self.assertEqual(plan.policy_version_key, "V2023")
        self.assertEqual(plan.policy_version_selection_basis, "expense_date")

    def test_policy_version_gap_returns_none(self):
        task = make_task(expense_date="2024-06-01", submission_date="2024-06-05")
        task.policy_versions = {"V2023": POLICIES["V2023"]}
        self.assertIsNone(self.skill.plan(task).policy_version_key)

    def test_all_generated_contracts_pass_validation(self):
        plan = self.skill.plan(make_task())
        results = ContractValidatorSkill().validate_all(plan.steps)
        self.assertTrue(all(r.valid for r in results), [r.to_dict() for r in results])

    def test_governance_forbids_payment(self):
        plan = self.skill.plan(make_task())
        self.assertEqual(plan.governance["payment_action"], "forbidden")
        self.assertNotIn("approve_payment", [d.value for d in Decision])

    def test_runner_exception_degrades_to_standard_checklist(self):
        def broken_runner(step, carry):
            if step.agent_id == AgentId.SUPPLEMENT_HINT:
                raise RuntimeError("generation failed")
            return stub_runner(step, carry)

        trace = self.skill.run(make_task(), broken_runner)
        last = trace.steps[-1]
        self.assertEqual(last.decision, Decision.FALLBACK_STANDARD_LIST)
        self.assertIn("standard_checklist", last.output_data)


class TestContractValidator(unittest.TestCase):
    def setUp(self):
        self.skill = ContractValidatorSkill()

    def test_complete_contract_is_valid(self):
        contract = DelegationContract(
            target="提取字段",
            context="票据 R-1",
            authority="read:receipt_structured_description; write:extracted_fields",
            expected_output="structured_fields",
            completion_criteria="字段与票面一致",
            failure_behavior="关键字段缺失 -> 标需补件",
            agent_id=AgentId.FIELD_EXTRACTOR,
        )
        self.assertTrue(self.skill(contract).valid)

    def test_missing_fields_are_reported(self):
        contract = DelegationContract(target="提取字段", agent_id=AgentId.FIELD_EXTRACTOR)
        result = self.skill(contract)
        self.assertFalse(result.valid)
        self.assertEqual(len(result.missing_fields), 5)

    def test_authority_escalation_rejected(self):
        contract = DelegationContract(
            target="提取字段",
            context="票据 R-1",
            authority="read:receipt_structured_description; write:payment",
            expected_output="structured_fields",
            completion_criteria="字段与票面一致",
            failure_behavior="标需补件",
            agent_id=AgentId.FIELD_EXTRACTOR,
        )
        result = self.skill(contract)
        self.assertFalse(result.valid)
        self.assertTrue(any("authority_escalation" in v for v in result.violations))

    def test_forbidden_approval_phrase_rejected(self):
        contract = DelegationContract(
            target="给出提示",
            context="合规标记",
            authority="read:compliance_marks; write:supplement_hint_draft",
            expected_output="已通过报销",
            completion_criteria="一次说全",
            failure_behavior="回退标准清单模板",
            agent_id=AgentId.SUPPLEMENT_HINT,
        )
        result = validate_delegation(contract)
        self.assertFalse(result.valid)
        self.assertTrue(any("forbidden_approval_phrase" in v for v in result.violations))


class TestAuditLogger(unittest.TestCase):
    def test_records_and_after_the_fact_queries(self):
        task = make_task()
        trace = OrchestratorSkill().run(task, stub_runner)
        log = AuditLoggerSkill().build(trace)

        self.assertEqual(len(log.records), 4)
        self.assertEqual(len(log.by_agent(AgentId.COMPLIANCE_JUDGE)), 1)
        self.assertEqual(len(log.by_receipt("R-1")), 4)
        self.assertEqual(len(log.by_policy_version("V2023")), 4)
        self.assertEqual([r.agent_id.value for r in log.by_hit_rule("V2023-A3")],
                         ["agent3_compliance_judge"])
        # Every record pins the version and extracted fields for investigation.
        for r in log.records:
            self.assertEqual(r.policy_version_selection_basis, "expense_date")
            self.assertEqual(r.policy_version_key, "V2023")
            self.assertIn("date", r.extracted_fields)

    def test_save_and_reload(self):
        task = make_task()
        log = AuditLoggerSkill().build(OrchestratorSkill().run(task, stub_runner))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audit.json"
            log.save(path)
            reloaded = load_audit_log(path)
            self.assertEqual(len(reloaded.records), 4)
            self.assertEqual(reloaded.to_dicts(), log.to_dicts())


if __name__ == "__main__":
    unittest.main()
