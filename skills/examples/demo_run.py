"""End-to-end demonstration of the three base skills.

Run from the repository root:
    python skills/examples/demo_run.py

This demo uses STUB agent functions only (the four agents themselves are
implemented by the four team members). It shows:
  1. Policy version is chosen by EXPENSE DATE (2023-06-15 -> V2023),
     even though the submission date (2024-01-10) falls under V2024.
  2. Every delegation passes the six-item contract check before dispatch.
  3. Extraction and judgement stay separated, hints never approve payment.
  4. Audit records allow after-the-fact investigation by agent / rule / version.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Allow running as a script from any working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import AgentId, Decision, Task  # noqa: E402
from audit_logger import AuditLoggerSkill  # noqa: E402
from orchestrator import OrchestratorSkill  # noqa: E402


POLICY_VERSIONS = {
    "V2023": {
        "effective_from": "2022-01-01",
        "effective_until": "2023-12-31",
        "clauses": ["V2023-A3: hotel cap ¥500/night", "V2023-B1: category rail/air/hotel"],
    },
    "V2024": {
        "effective_from": "2024-01-01",
        "effective_until": None,
        "clauses": ["V2024-A3: hotel cap ¥600/night", "V2024-B1: category rail/air/hotel/taxi"],
    },
}


def stub_runner(step, carry):
    """Stub stand-ins for the four member-implemented agents."""
    if step.agent_id == AgentId.FIELD_EXTRACTOR:
        return {
            "decision": Decision.NEEDS_SUPPLEMENT,
            "input": {"receipt_description": carry["task"].receipt_description},
            "output": {
                "fields": {"date": "2023-06-15", "amount": 720.0, "category": "hotel", "header": ""},
                "missing_fields": ["header"],
                "note": "字段与票面一致，缺项标出，不做合规判断",
            },
            "hit_rules": ["extract.header.missing"],
            "duration_ms": 2.1,
        }
    if step.agent_id == AgentId.POLICY_MATCHER:
        return {
            "decision": Decision.PASS_PRECHECK,
            "input": {"expense_date": carry["task"].expense_date, "policy_versions": list(POLICY_VERSIONS)},
            "output": {
                "policy_version_key": carry["policy_version_key"],
                "clause_ids": ["V2023-A3", "V2023-B1"],
                "selection_basis": "expense_date",
            },
            "hit_rules": ["policy.select.by_expense_date", "V2023-A3", "V2023-B1"],
            "duration_ms": 1.4,
        }
    if step.agent_id == AgentId.COMPLIANCE_JUDGE:
        return {
            "decision": Decision.NEEDS_SUPPLEMENT,
            "input": {"fields": carry["extracted_fields"], "clause_ids": carry.get("clause_ids", [])},
            "output": {
                "compliance_marks": [
                    {"item": "hotel_nightly_cap", "exceeds_by": 220.0, "clause": "V2023-A3", "flag": "超标"}
                ],
                "note": "超标项写明超多少、按哪条；仅输出合规标记",
            },
            "hit_rules": ["V2023-A3", "compliance.amount.exceeds"],
            "duration_ms": 3.0,
        }
    if step.agent_id == AgentId.SUPPLEMENT_HINT:
        return {
            "decision": Decision.NEEDS_SUPPLEMENT,
            "input": {"compliance_marks": carry["compliance_marks"]},
            "output": {
                "items": [
                    "请补充发票抬头（当前为空）。",
                    "酒店每晚 720 元，超过 V2023 制度每晚 500 元上限 220 元，请说明超标原因或提供审批。",
                ],
                "note": "一次说全、大白话、不含批准措辞；预检只提示，不代替财务审核",
            },
            "hit_rules": ["hint.merge_issues", "governance.hint_only"],
            "duration_ms": 2.6,
        }
    raise RuntimeError(f"Unknown agent: {step.agent_id}")


def main() -> None:
    task = Task(
        task_id="TASK-2024-001",
        receipt_id="RCP-20230615-089",
        receipt_description={"date": "2023-06-15", "amount": 720.0, "category": "hotel", "header": ""},
        expense_date="2023-06-15",
        submission_date="2024-01-10",   # intentionally in V2024 window
        policy_versions=POLICY_VERSIONS,
    )

    orchestrator = OrchestratorSkill()
    plan = orchestrator.plan(task)
    print("=== ExecutionPlan ===")
    print(json.dumps(plan.to_dict(), ensure_ascii=False, indent=2))

    trace = orchestrator.run(task, stub_runner)
    audit_log = AuditLoggerSkill().build(trace)

    print("\n=== AuditLog (summary) ===")
    for r in audit_log.records:
        print(f"  {r.agent_id.value:28s} | {r.decision.value:30s} | rules={r.hit_rules}")

    print("\n=== After-the-fact investigation ===")
    print("by_policy_version('V2023'):", len(audit_log.by_policy_version("V2023")), "records")
    print("by_hit_rule('V2023-A3'):", [r.agent_id.value for r in audit_log.by_hit_rule("V2023-A3")])
    print("by_agent('agent3_compliance_judge'):",
          [r.decision.value for r in audit_log.by_agent(AgentId.COMPLIANCE_JUDGE)])

    assert plan.policy_version_key == "V2023", "Version must follow expense_date, not submission_date"
    assert plan.policy_version_selection_basis == "expense_date"
    assert len(audit_log.records) == 4
    print("\n[OK] All governance assertions passed.")


if __name__ == "__main__":
    main()
