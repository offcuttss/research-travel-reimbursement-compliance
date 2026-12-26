# -*- coding: utf-8 -*-
"""Agent 2 制度版本匹配：工具包、适配层、跨版本边界与 4 Agent 端到端契约测试。"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import unittest
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT_DIR = os.path.dirname(HERE)
REPO_ROOT = os.path.dirname(os.path.dirname(AGENT_DIR))
for path in (AGENT_DIR, os.path.join(REPO_ROOT, "skills")):
    if path not in sys.path:
        sys.path.insert(0, path)

import policy_matcher_skill as skill  # noqa: E402
from policy_matcher import PolicyMatcherAgent, load_default_policy_library  # noqa: E402
from common import (  # noqa: E402
    AgentId,
    Decision,
    DelegationContract,
    Task,
    assert_no_forbidden_content,
    select_policy_version,
)


def _load_alias(alias: str, file_path: str):
    """按唯一模块名加载同名的 agent.py，避免多 agent 测试互相覆盖 sys.modules。"""
    spec = importlib.util.spec_from_file_location(alias, file_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


agent2_adapter = _load_alias(
    "agent2_policy_matcher_adapter", os.path.join(AGENT_DIR, "agent.py")
)
agent1_adapter = _load_alias(
    "agent1_field_extractor_adapter",
    os.path.join(REPO_ROOT, "agents", "agent1_field_extractor", "agent.py"),
)
agent3_adapter = _load_alias(
    "agent3_compliance_judge_adapter",
    os.path.join(REPO_ROOT, "agents", "agent3_compliance_judge", "agent.py"),
)
agent4_adapter = _load_alias(
    "agent4_supplement_hint_adapter",
    os.path.join(REPO_ROOT, "agents", "agent4_supplement_hint", "agent.py"),
)
from orchestrator import OrchestratorSkill  # noqa: E402
from audit_logger import AuditLoggerSkill  # noqa: E402

LIBRARY = load_default_policy_library()
VERSIONS = LIBRARY["versions"]


def make_task(
    expense_date: str = "2023-12-31",
    submission_date: str = "2024-01-10",
    description: str | None = None,
) -> Task:
    return Task(
        task_id="TASK-A2-TEST",
        receipt_id="RCP-A2-TEST",
        receipt_description=description or {
            "date": expense_date,
            "amount": 550.0,
            "category": "hotel",
            "nights": 1,
            "header": "Example University",
        },
        expense_date=expense_date,
        submission_date=submission_date,
        policy_versions=VERSIONS,
    )


class ToolPackageTests(unittest.TestCase):
    def test_boundary_test_cases_from_policies_json(self):
        report = skill.run_boundary_test_cases(LIBRARY)
        self.assertEqual(report["total"], 4)
        self.assertEqual(report["passed"], 4, report["results"])
        cases = {r["receipt_id"]: r for r in report["results"]}
        self.assertEqual(cases["BT-01"]["actual_version"], "V2023")
        self.assertEqual(cases["BT-02"]["actual_version"], "V2024")
        self.assertEqual(cases["BT-03"]["actual_version"], "V2024")
        self.assertIsNone(cases["BT-04"]["actual_version"])
        self.assertEqual(cases["BT-04"]["decision"], Decision.PENDING_FINANCE_VERSION.value)

    def test_submission_date_is_never_used(self):
        for submission in ("2022-01-01", "2023-12-31", "2024-01-01", "2026-12-27"):
            with self.subTest(submission_date=submission):
                result = skill.select_version_by_expense_date("2023-12-31", LIBRARY)
                self.assertEqual(result.policy_version_key, "V2023")
                self.assertEqual(result.decision, Decision.PASS_PRECHECK)
                self.assertEqual(result.selection_basis, "expense_date")
        # 费用发生日 2023-12-31、提交日 2024-01-10：仍按 V2023
        self.assertEqual(select_policy_version(make_task()), "V2023")
        self.assertEqual(skill.select_version_by_expense_date("2023-12-31", LIBRARY).policy_version_key, "V2023")

    def test_inclusive_window_boundaries(self):
        expected = {
            "2022-01-01": "V2023",  # V2023 生效首日
            "2023-12-31": "V2023",  # V2023 生效末日
            "2024-01-01": "V2024",  # V2024 生效首日
            "2030-05-05": "V2024",  # 长期有效
        }
        for expense_date, version in expected.items():
            with self.subTest(expense_date=expense_date):
                result = skill.select_version_by_expense_date(expense_date, LIBRARY)
                self.assertEqual(result.policy_version_key, version)
                self.assertIn(version, result.hit_rules)
                self.assertIn(skill.RULE_BY_EXPENSE_DATE, result.hit_rules)

    def test_clause_ids_match_selected_version(self):
        r2023 = skill.select_version_by_expense_date("2023-12-31", LIBRARY)
        self.assertEqual(r2023.clause_ids, ["V2023-A3", "V2023-B1", "V2023-C1"])
        r2024 = skill.select_version_by_expense_date("2024-01-01", LIBRARY)
        self.assertEqual(r2024.clause_ids, ["V2024-A3", "V2024-B1", "V2024-C1"])

    def test_gap_returns_pending_finance_version(self):
        result = skill.select_version_by_expense_date("2021-06-01", LIBRARY)
        self.assertEqual(result.status, "gap")
        self.assertEqual(result.decision, Decision.PENDING_FINANCE_VERSION)
        self.assertIsNone(result.policy_version_key)
        self.assertEqual(result.clause_ids, [])
        self.assertIn(skill.RULE_GAP, result.hit_rules)
        self.assertIn(skill.RULE_PENDING_VERSION, result.hit_rules)

    def test_invalid_missing_date_fails_closed(self):
        for bad in (None, "", "2023/12/31", "2023-13-01", "not-a-date", 20231231):
            with self.subTest(expense_date=bad):
                result = skill.select_version_by_expense_date(bad, LIBRARY)
                self.assertEqual(result.status, "invalid_date")
                self.assertEqual(result.decision, Decision.PENDING_FINANCE_VERSION)
                self.assertIsNone(result.policy_version_key)
                self.assertEqual(result.clause_ids, [])

    def test_empty_library_and_overlapping_windows_fail_closed(self):
        empty = skill.select_version_by_expense_date("2024-01-01", {})
        self.assertEqual(empty.status, "empty_library")
        self.assertEqual(empty.decision, Decision.PENDING_FINANCE_VERSION)

        overlapping = {
            "V2023": {"effective_from": "2022-01-01", "effective_until": "2024-06-30", "clauses": []},
            "V2024": {"effective_from": "2024-01-01", "effective_until": None, "clauses": []},
        }
        ambiguous = skill.select_version_by_expense_date("2024-03-01", overlapping)
        self.assertEqual(ambiguous.status, "ambiguous")
        self.assertEqual(ambiguous.decision, Decision.PENDING_FINANCE_VERSION)
        self.assertIsNone(ambiguous.policy_version_key)

    def test_version_comparison_table(self):
        rows = {r["version"]: r for r in skill.build_version_comparison_table(LIBRARY)}
        self.assertEqual(set(rows), {"V2023", "V2024"})
        self.assertEqual(rows["V2023"]["hotel_cap_cny_per_night"], 500.0)
        self.assertEqual(rows["V2024"]["hotel_cap_cny_per_night"], 600.0)
        self.assertEqual(rows["V2023"]["reimbursable_categories"], ["air", "hotel", "rail"])
        self.assertIn("taxi", rows["V2024"]["reimbursable_categories"])
        self.assertEqual(rows["V2023"]["effective_from"], "2022-01-01")
        self.assertEqual(rows["V2023"]["effective_until"], "2023-12-31")
        self.assertEqual(rows["V2024"]["effective_from"], "2024-01-01")
        self.assertIsNone(rows["V2024"]["effective_until"])
        self.assertEqual(rows["V2023"]["header_required_clause"], "V2023-C1")

    def test_deterministic_and_governance(self):
        first = skill.select_version_by_expense_date("2023-12-31", LIBRARY).to_dict()
        second = skill.select_version_by_expense_date("2023-12-31", LIBRARY).to_dict()
        self.assertEqual(first, second)
        assert_no_forbidden_content(str(first))
        self.assertIn("policy_library", skill.TOOL_SPEC["authority"]["read"])
        self.assertEqual(set(skill.TOOL_SPEC["authority"]["write"]), {"policy_version", "clause_ids"})
        self.assertIn("approve_payment", skill.TOOL_SPEC["forbidden_actions"])


class AdapterTests(unittest.TestCase):
    def _contract_step(self):
        from orchestrator import OrchestratorSkill
        plan = OrchestratorSkill().plan(make_task())
        return next(s for s in plan.steps if s.agent_id == AgentId.POLICY_MATCHER)

    def test_run_selects_v2023_by_expense_date(self):
        task = make_task(expense_date="2023-12-31", submission_date="2024-01-10")
        out = agent2_adapter.run(self._contract_step(), {"task": task})
        self.assertEqual(out["decision"], Decision.PASS_PRECHECK)
        self.assertEqual(out["output"]["policy_version_key"], "V2023")
        self.assertEqual(out["output"]["clause_ids"], ["V2023-A3", "V2023-B1", "V2023-C1"])
        self.assertEqual(out["output"]["selection_basis"], "expense_date")
        self.assertEqual(out["input"]["expense_date"], "2023-12-31")
        self.assertIn("submission_date", out["input"]["ignored_fields"])
        self.assertIn("policy.select.by_expense_date", out["hit_rules"])
        self.assertIn("V2023", out["hit_rules"])
        self.assertGreaterEqual(out["duration_ms"], 0.0)
        assert_no_forbidden_content(str(out))

    def test_run_gap_decision(self):
        task = make_task(expense_date="2021-06-01", submission_date="2024-01-10")
        out = agent2_adapter.run(self._contract_step(), {"task": task})
        self.assertEqual(out["decision"], Decision.PENDING_FINANCE_VERSION)
        self.assertIsNone(out["output"]["policy_version_key"])
        self.assertEqual(out["output"]["clause_ids"], [])
        self.assertEqual(out["output"]["selection_basis"], "expense_date")
        self.assertIn("policy.select.gap", out["hit_rules"])

    def test_missing_expense_date_never_falls_back_to_submission_date(self):
        task = make_task()
        task.expense_date = ""
        out = agent2_adapter.run(self._contract_step(), {"task": task})
        self.assertEqual(out["decision"], Decision.PENDING_FINANCE_VERSION)
        self.assertIsNone(out["output"]["policy_version_key"])
        self.assertIn("policy.select.invalid_expense_date", out["hit_rules"])

    def test_output_authority_boundary(self):
        task = make_task()
        out = agent2_adapter.run(self._contract_step(), {"task": task})
        self.assertEqual(set(out["output"]), {"policy_version_key", "clause_ids", "selection_basis"})
        # 不读取提取字段或合规标记
        self.assertNotIn("extracted_fields", out["input"])
        self.assertNotIn("compliance_marks", out["input"])

    def test_rejects_wrong_agent_step(self):
        step = self._contract_step()
        step.agent_id = AgentId.COMPLIANCE_JUDGE
        with self.assertRaises(ValueError):
            agent2_adapter.run(step, {"task": make_task()})

    def test_full_contract_validation(self):
        from contract_validator import ContractValidatorSkill
        contract = DelegationContract(
            agent_id=AgentId.POLICY_MATCHER,
            target="按费用发生日选择对应版本的报销制度，列出适用条款编号",
            context="task=T-1; receipt=R-1; expense_date=2023-12-31",
            authority="read:policy_library; write:policy_version, clause_ids",
            expected_output="policy_version_key + clause_ids[] + selection_basis",
            completion_criteria="版本按费用发生日而非提交日选择，并记录所用版本",
            failure_behavior="制度空档期 -> 标「待财务确认适用版本」(PENDING_FINANCE_VERSION)",
        )
        self.assertTrue(ContractValidatorSkill()(contract).valid)


class PipelineIntegrationTests(unittest.TestCase):
    """用真实底座 + 已合入的 Agent 1/3/4 跑通完整顺序流水线。"""

    def _runner(self, step, carry):
        aid = step.agent_id.value
        if aid == AgentId.FIELD_EXTRACTOR.value:
            return agent1_adapter.run(step, carry)
        if aid == AgentId.POLICY_MATCHER.value:
            return agent2_adapter.run(step, carry)
        if aid == AgentId.COMPLIANCE_JUDGE.value:
            # 给 Agent 3 补出差期上下文（底座 Task 暂无该字段），按费用发生日前后各 2 天
            day = date.fromisoformat(carry["task"].expense_date)
            carry["travel_period"] = {
                "start": (day - timedelta(days=2)).isoformat(),
                "end": (day + timedelta(days=2)).isoformat(),
            }
            return agent3_adapter.run(step, carry)
        if aid == AgentId.SUPPLEMENT_HINT.value:
            return agent4_adapter.run(step, carry)
        raise RuntimeError("Unknown agent: " + aid)

    def _trace_for(self, expense_date: str, submission_date: str = "2024-01-10"):
        task = make_task(expense_date=expense_date, submission_date=submission_date)
        return OrchestratorSkill().run(task, self._runner)

    def test_boundary_2023_12_31_selects_v2023_and_flags_50_cny_excess(self):
        trace = self._trace_for("2023-12-31", "2024-01-10")
        steps = {s.agent_id.value: s for s in trace.steps}
        step2 = steps[AgentId.POLICY_MATCHER.value]
        self.assertEqual(step2.decision, Decision.PASS_PRECHECK)
        self.assertEqual(step2.output_data["policy_version_key"], "V2023")
        self.assertEqual(step2.output_data["clause_ids"], ["V2023-A3", "V2023-B1", "V2023-C1"])
        self.assertEqual(step2.output_data["selection_basis"], "expense_date")

        marks = steps[AgentId.COMPLIANCE_JUDGE.value].output_data["compliance_marks"]
        cap_marks = [m for m in marks if m.get("item") == "hotel_nightly_cap"]
        self.assertEqual(len(cap_marks), 1)
        self.assertEqual(cap_marks[0]["clause"], "V2023-A3")
        self.assertEqual(cap_marks[0]["exceeds_by"], 50.0)

        log = AuditLoggerSkill().build(trace)
        self.assertEqual(len(log.by_policy_version("V2023")), 4)
        self.assertEqual(len(log.by_hit_rule("policy.select.by_expense_date")), 1)
        self.assertEqual(
            log.by_hit_rule("policy.select.by_expense_date")[0].agent_id,
            AgentId.POLICY_MATCHER,
        )
        for record in log.records:
            self.assertEqual(record.policy_version_selection_basis, "expense_date")

    def test_boundary_2024_01_01_selects_v2024_without_cap_excess(self):
        trace = self._trace_for("2024-01-01", "2024-01-10")
        step2 = trace.steps[1]
        self.assertEqual(step2.output_data["policy_version_key"], "V2024")
        self.assertEqual(step2.output_data["clause_ids"], ["V2024-A3", "V2024-B1", "V2024-C1"])
        marks = trace.steps[2].output_data["compliance_marks"]
        self.assertFalse([m for m in marks if m.get("item") == "hotel_nightly_cap"])

    def test_gap_degrades_gracefully_without_fabricating_version(self):
        trace = self._trace_for("2021-06-01", "2024-01-10")
        step2 = trace.steps[1]
        self.assertEqual(step2.decision, Decision.PENDING_FINANCE_VERSION)
        self.assertIsNone(step2.output_data["policy_version_key"])
        self.assertEqual(step2.output_data["clause_ids"], [])
        self.assertEqual(trace.steps[2].decision, Decision.PENDING_MANUAL_REVIEW)
        assert_no_forbidden_content(str(trace.to_dict()))


if __name__ == "__main__":
    unittest.main()
