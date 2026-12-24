# -*- coding: utf-8 -*-
"""Agent 3 与底座的端到端契约测试（不改组长与其他组员文件）。"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = AGENT_DIR.parents[1]
sys.path.insert(0, str(AGENT_DIR))
sys.path.insert(0, str(REPO_ROOT / "skills"))
sys.path.insert(0, str(REPO_ROOT / "skills" / "examples"))

from audit_logger import AuditLoggerSkill  # noqa: E402
from common import AgentId, Decision, Task  # noqa: E402
from orchestrator import OrchestratorSkill  # noqa: E402
import agent as agent3  # noqa: E402

POLICIES = json.loads((REPO_ROOT / "data" / "policies.json").read_text(encoding="utf-8"))["versions"]


def make_task():
    return Task(
        task_id="TASK-2024-001",
        receipt_id="RCP-20230615-089",
        receipt_description={"date": "2023-06-15", "amount": 720.0, "category": "hotel", "nights": 1, "header": ""},
        expense_date="2023-06-15",
        submission_date="2024-01-10",   # 提交日在 V2024，发生日在 V2023
        policy_versions=POLICIES,
    )


def pipeline_runner(step, carry):
    """Agent 1/2/4 用 stub 模拟，Agent 3 使用真实实现。"""
    if step.agent_id == AgentId.FIELD_EXTRACTOR:
        return {
            "decision": Decision.NEEDS_SUPPLEMENT,
            "input": {"receipt_description": carry["task"].receipt_description},
            "output": {
                "fields": {"date": "2023-06-15", "amount": 720.0, "category": "hotel", "nights": 1, "header": ""},
                "missing_fields": ["header"],
            },
            "hit_rules": ["extract.header.missing"],
        }
    if step.agent_id == AgentId.POLICY_MATCHER:
        return {
            "decision": Decision.PASS_PRECHECK,
            "input": {"expense_date": carry["task"].expense_date},
            "output": {
                "policy_version_key": carry["policy_version_key"],
                "clause_ids": ["V2023-A3", "V2023-B1", "V2023-C1"],
                "selection_basis": "expense_date",
            },
            "hit_rules": ["policy.select.by_expense_date", "V2023-A3", "V2023-B1", "V2023-C1"],
        }
    if step.agent_id == AgentId.COMPLIANCE_JUDGE:
        return agent3.run(step, carry)
    if step.agent_id == AgentId.SUPPLEMENT_HINT:
        marks = carry.get("compliance_marks") or []
        # 下游 Agent 4 适配层依赖这些契约字段
        for mark in marks:
            for key in ("item", "exceeds_by", "clause", "flag", "verdict", "severity", "excess", "rule_ref"):
                assert key in mark, "compliance_marks 缺少字段: %s" % key
        return {
            "decision": Decision.NEEDS_SUPPLEMENT,
            "input": {"compliance_marks": marks},
            "output": {"items": ["请补充发票抬头。", "酒店超标 220 元，请说明原因或提供审批。"]},
            "hit_rules": ["hint.merge_issues", "governance.hint_only"],
        }
    raise RuntimeError("Unknown agent: %s" % step.agent_id)


class TestFullPipeline(unittest.TestCase):
    def test_full_pipeline_with_real_agent3(self):
        task = make_task()
        orchestrator = OrchestratorSkill()
        plan = orchestrator.plan(task)
        self.assertEqual(plan.policy_version_key, "V2023")
        self.assertEqual(plan.policy_version_selection_basis, "expense_date")

        trace = orchestrator.run(task, pipeline_runner)
        step3 = trace.steps[2]
        self.assertEqual(step3.agent_id, AgentId.COMPLIANCE_JUDGE)
        self.assertEqual(step3.decision, Decision.NEEDS_SUPPLEMENT)
        marks = step3.output_data["compliance_marks"]
        cap = next(m for m in marks if m["item"] == "hotel_nightly_cap")
        self.assertEqual(cap["exceeds_by"], 220.0)
        self.assertEqual(cap["clause"], "V2023-A3")

        # 审计日志可按 agent / 规则 / 版本倒查
        log = AuditLoggerSkill().build(trace)
        self.assertEqual(len(log.records), 4)
        self.assertEqual(len(log.by_agent(AgentId.COMPLIANCE_JUDGE)), 1)
        self.assertTrue(
            any(r.agent_id == AgentId.COMPLIANCE_JUDGE for r in log.by_hit_rule("V2023-A3"))
        )
        self.assertEqual(len(log.by_policy_version("V2023")), 4)
        for record in log.records:
            self.assertEqual(record.policy_version_selection_basis, "expense_date")


if __name__ == "__main__":
    unittest.main()
