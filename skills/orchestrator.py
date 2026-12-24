"""Base Skill 1: Orchestration Scheduler (编排调度器).

Contract: Task -> ExecutionPlan
  Input : a reimbursement pre-check Task
  Output: a sequential ExecutionPlan for the 4 agents, with a complete
          six-item delegation contract for every step, explicit failure
          degradation rules, and governance guardrails.

The orchestrator also provides ``run(task, runner)`` which executes the
plan sequentially, merges results, applies degradation rules, and returns
an ExecutionTrace ready for the Audit Logger skill. It never triggers a
payment and never approves reimbursement.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from common import (
    AGENT_ORDER,
    FORBIDDEN_ACTIONS,
    FORBIDDEN_PHRASES,
    AgentId,
    Decision,
    DelegationContract,
    ExecutionPlan,
    ExecutionTrace,
    PlanStep,
    StepStatus,
    StepTrace,
    Task,
    assert_no_forbidden_content,
    select_policy_version,
)
from contract_validator import ContractValidatorSkill


# Fallback / degradation rules keyed by agent, mirroring "失败了咋办".
FALLBACK_RULES: Dict[AgentId, str] = {
    AgentId.FIELD_EXTRACTOR:
        "关键字段缺失 -> 标「需补件」(NEEDS_SUPPLEMENT)，不做合规判断",
    AgentId.POLICY_MATCHER:
        "制度空档期 -> 标「待财务确认适用版本」(PENDING_FINANCE_VERSION)",
    AgentId.COMPLIANCE_JUDGE:
        "判定依据不足 -> 标「待人工核」(PENDING_MANUAL_REVIEW)",
    AgentId.SUPPLEMENT_HINT:
        "生成异常 -> 回退标准清单模板 (FALLBACK_STANDARD_CHECKLIST)",
}

AGENT_TITLES: Dict[AgentId, str] = {
    AgentId.FIELD_EXTRACTOR: "票据字段提取 / Receipt Field Extractor",
    AgentId.POLICY_MATCHER: "制度版本匹配 / Policy Version Matcher",
    AgentId.COMPLIANCE_JUDGE: "合规判定 / Compliance Judge",
    AgentId.SUPPLEMENT_HINT: "补件提示 / Supplement Hint",
}


def _build_contract(agent_id: AgentId, task: Task, version_key: Optional[str]) -> DelegationContract:
    """Produce a complete six-item delegation contract for one agent."""
    common_context = (
        f"task={task.task_id}; receipt={task.receipt_id}; "
        f"expense_date={task.expense_date}; submission_date={task.submission_date}; "
        f"policy_version={version_key or 'GAP'}"
    )

    specs: Dict[AgentId, Dict[str, str]] = {
        AgentId.FIELD_EXTRACTOR: {
            "target": "从票据影像结构化描述中抽取日期、金额、类别、抬头字段；只写字段不做合规判断",
            "context": common_context,
            "authority": "read:receipt_structured_description; write:extracted_fields, missing_fields_marker",
            "expected_output": "structured_fields{date,amount,category,header} + missing_fields[]",
            "completion_criteria": "字段与票面一致，缺项明确标出，不修改金额",
            "failure_behavior": FALLBACK_RULES[AgentId.FIELD_EXTRACTOR],
        },
        AgentId.POLICY_MATCHER: {
            "target": "按费用发生日选择对应版本的报销制度，列出适用条款编号",
            "context": common_context,
            "authority": "read:policy_library; write:policy_version, clause_ids",
            "expected_output": "policy_version_key + clause_ids[] + selection_basis",
            "completion_criteria": "版本按费用发生日而非提交日选择，并记录所用版本",
            "failure_behavior": FALLBACK_RULES[AgentId.POLICY_MATCHER],
        },
        AgentId.COMPLIANCE_JUDGE: {
            "target": "逐项判断金额是否超标、日期是否在出差期内、类别是否可报",
            "context": common_context,
            "authority": "read:extracted_fields, policy_clauses; write:compliance_marks",
            "expected_output": "compliance_marks[] 每项含是否超标/超多少/命中条款",
            "completion_criteria": "超标项写明超出金额与命中条款，依据不足不臆断",
            "failure_behavior": FALLBACK_RULES[AgentId.COMPLIANCE_JUDGE],
        },
        AgentId.SUPPLEMENT_HINT: {
            "target": "把问题合并成一张给申请人的补件清单，用大白话说明怎么改",
            "context": common_context,
            "authority": "read:compliance_marks; write:supplement_hint_draft",
            "expected_output": "supplement_hint_draft{items[],plain_language_notes[]}",
            "completion_criteria": "一次说全、不含黑话、不出现「已通过报销」等批准措辞",
            "failure_behavior": FALLBACK_RULES[AgentId.SUPPLEMENT_HINT],
        },
    }
    spec = specs[agent_id]
    return DelegationContract(agent_id=agent_id, **spec)


class OrchestratorSkill:
    """Sequential pipeline controller for the four agents."""

    name = "orchestration_scheduler"
    pattern = "sequential"
    input_contract = "Task"
    output_contract = "ExecutionPlan"

    def plan(self, task: Task) -> ExecutionPlan:
        version_key = select_policy_version(task)
        steps = [
            PlanStep(
                order=idx,
                agent_id=agent_id,
                contract=_build_contract(agent_id, task, version_key),
                fallback=FALLBACK_RULES[agent_id],
            )
            for idx, agent_id in enumerate(AGENT_ORDER, start=1)
        ]
        return ExecutionPlan(
            task_id=task.task_id,
            receipt_id=task.receipt_id,
            pattern=self.pattern,
            policy_version_key=version_key,
            policy_version_selection_basis="expense_date",
            steps=steps,
            governance={
                "policy_version_selected_by": "expense_date (NOT submission_date)",
                "payment_action": "forbidden",
                "approval_phrase": "forbidden",
                "extraction_and_judgement": "separated",
                "result_nature": "pre-check hint only, does not replace finance review",
                "forbidden_actions": list(FORBIDDEN_ACTIONS),
                "forbidden_phrases": list(FORBIDDEN_PHRASES),
            },
        )

    def __call__(self, task: Task) -> ExecutionPlan:
        return self.plan(task)

    def run(
        self,
        task: Task,
        runner: Callable[[PlanStep, Dict[str, Any]], Dict[str, Any]],
    ) -> ExecutionTrace:
        """Execute a plan sequentially, merging and degrading results.

        ``runner(step, carry)`` returns a dict with optional keys:
          decision (Decision|str), input (dict), output (dict),
          hit_rules (list[str]), duration_ms (float).
        """
        plan = self.plan(task)

        # Fail-closed: refuse to dispatch if any delegation contract is invalid.
        checks = ContractValidatorSkill().validate_all(plan.steps)
        invalid = [c for c in checks if not c.valid]
        if invalid:
            raise ValueError(f"Delegation contract check failed: {[c.to_dict() for c in invalid]}")

        carry: Dict[str, Any] = {
            "task": task,
            "policy_version_key": plan.policy_version_key,
            "extracted_fields": {},
            "compliance_marks": [],
            "supplement_items": [],
        }
        traces: List[StepTrace] = []

        for step in plan.steps:
            try:
                raw = runner(step, carry) or {}
            except Exception as exc:  # noqa: BLE001 - degradation boundary
                decision = Decision.FALLBACK_STANDARD_LIST
                output = {
                    "fallback": step.fallback,
                    "error": str(exc),
                    "standard_checklist": "标准补件清单模板（请核对票据日期/金额/类别/抬头及出差审批单）",
                }
                hit_rules = ["delegation_runtime_exception"]
                step.status = StepStatus.DEGRADED
                input_data = {"carry_keys": sorted(carry.keys())}
                duration_ms = 0.0
            else:
                decision = self._coerce_decision(raw.get("decision"))
                input_data = raw.get("input", {"carry_keys": sorted(carry.keys())})
                output = raw.get("output", {})
                hit_rules = list(raw.get("hit_rules", []))
                duration_ms = float(raw.get("duration_ms", 0.0))
                step.status = (
                    StepStatus.DEGRADED
                    if decision in {
                        Decision.NEEDS_SUPPLEMENT,
                        Decision.PENDING_FINANCE_VERSION,
                        Decision.PENDING_MANUAL_REVIEW,
                        Decision.FALLBACK_STANDARD_LIST,
                    }
                    else StepStatus.SUCCEEDED
                )

            # Guardrail: no result may contain forbidden approval language.
            assert_no_forbidden_content(str(output))

            # Merge outputs into carry so later steps consume earlier outputs.
            self._merge_carry(carry, step.agent_id, output)

            traces.append(
                StepTrace(
                    order=step.order,
                    agent_id=step.agent_id,
                    decision=decision,
                    input_data=input_data,
                    output_data=output,
                    hit_rules=hit_rules,
                    duration_ms=duration_ms,
                )
            )

        return ExecutionTrace(
            task_id=task.task_id,
            receipt_id=task.receipt_id,
            policy_version_key=plan.policy_version_key,
            policy_version_selection_basis=plan.policy_version_selection_basis,
            expense_date=task.expense_date,
            submission_date=task.submission_date,
            steps=traces,
        )

    @staticmethod
    def _coerce_decision(value: Any) -> Decision:
        if isinstance(value, Decision):
            return value
        if value is None:
            return Decision.PASS_PRECHECK
        try:
            return Decision(value)
        except ValueError:
            return Decision.PASS_PRECHECK

    @staticmethod
    def _merge_carry(carry: Dict[str, Any], agent_id: AgentId, output: Dict[str, Any]) -> None:
        if agent_id == AgentId.FIELD_EXTRACTOR:
            carry["extracted_fields"] = output.get("fields", output.get("extracted_fields", {}))
            carry["missing_fields"] = output.get("missing_fields", [])
        elif agent_id == AgentId.POLICY_MATCHER:
            carry["policy_version_key"] = output.get("policy_version_key")
            carry["clause_ids"] = output.get("clause_ids", [])
        elif agent_id == AgentId.COMPLIANCE_JUDGE:
            carry["compliance_marks"] = output.get("compliance_marks", [])
        elif agent_id == AgentId.SUPPLEMENT_HINT:
            carry["supplement_items"] = output.get("items", [])


__all__ = ["OrchestratorSkill", "FALLBACK_RULES", "AGENT_TITLES"]
