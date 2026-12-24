"""Base Skill 3: Audit Logger (审计日志).

Contract: ExecutionTrace -> AuditRecord[]
  Input : the execution trace produced by the orchestrator
  Output: per-agent audit records that capture input, output, decision and
          hit rules, supporting after-the-fact investigation of which
          boundary caused a problem.

Every record pins down: receipt_id, extracted_fields, policy_version_key
(and the fact that it was selected by expense_date), hit_rules and
supplement_items -- matching the "执行日志" requirements of the case.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from common import (
    AgentId,
    AuditRecord,
    Decision,
    ExecutionTrace,
    utc_now_iso,
)


class AuditLog:
    """Queryable collection of audit records."""

    def __init__(self, records: Optional[List[AuditRecord]] = None) -> None:
        self.records: List[AuditRecord] = list(records or [])

    def add(self, record: AuditRecord) -> None:
        self.records.append(record)

    def by_agent(self, agent_id: AgentId | str) -> List[AuditRecord]:
        target = AgentId(agent_id) if isinstance(agent_id, str) else agent_id
        return [r for r in self.records if r.agent_id == target]

    def by_receipt(self, receipt_id: str) -> List[AuditRecord]:
        return [r for r in self.records if r.receipt_id == receipt_id]

    def by_policy_version(self, policy_version_key: str) -> List[AuditRecord]:
        return [r for r in self.records if r.policy_version_key == policy_version_key]

    def by_hit_rule(self, rule: str) -> List[AuditRecord]:
        return [r for r in self.records if rule in r.hit_rules]

    def by_decision(self, decision: Decision | str) -> List[AuditRecord]:
        target = Decision(decision) if isinstance(decision, str) else decision
        return [r for r in self.records if r.decision == target]

    def to_dicts(self) -> List[Dict[str, Any]]:
        return [r.to_dict() for r in self.records]

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dicts(), ensure_ascii=False, indent=indent)

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.to_json(), encoding="utf-8")
        return target


class AuditLoggerSkill:
    """Turns an ExecutionTrace into audit records."""

    name = "audit_logger"
    input_contract = "ExecutionTrace"
    output_contract = "AuditRecord[] / AuditLog"

    def __call__(self, trace: ExecutionTrace) -> AuditLog:
        return self.build(trace)

    def build(self, trace: ExecutionTrace) -> AuditLog:
        extracted_fields: Dict[str, Any] = {}
        supplement_items: List[str] = []
        log = AuditLog()

        for step in trace.steps:
            if step.agent_id == AgentId.FIELD_EXTRACTOR:
                extracted_fields = step.output_data.get(
                    "fields", step.output_data.get("extracted_fields", {})
                )
                supplement_items.extend(step.output_data.get("missing_fields", []))
            if step.agent_id == AgentId.SUPPLEMENT_HINT:
                supplement_items.extend(step.output_data.get("items", []))

            record = AuditRecord(
                audit_id=f"{trace.task_id}-{step.order:02d}-{step.agent_id.value}",
                task_id=trace.task_id,
                receipt_id=trace.receipt_id,
                agent_id=step.agent_id,
                decision=step.decision,
                input_data=step.input_data,
                output_data=step.output_data,
                hit_rules=step.hit_rules,
                policy_version_key=trace.policy_version_key,
                policy_version_selection_basis=trace.policy_version_selection_basis,
                extracted_fields=extracted_fields,
                supplement_items=sorted(set(supplement_items)),
                timestamp=step.timestamp or utc_now_iso(),
            )
            log.add(record)
        return log


def load_audit_log(path: str | Path) -> AuditLog:
    """Rehydrate an AuditLog from a JSON file for later investigation."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    records: List[AuditRecord] = []
    for item in data:
        records.append(
            AuditRecord(
                audit_id=item["audit_id"],
                task_id=item["task_id"],
                receipt_id=item["receipt_id"],
                agent_id=AgentId(item["agent_id"]),
                decision=Decision(item["decision"]),
                input_data=item["input_data"],
                output_data=item["output_data"],
                hit_rules=item["hit_rules"],
                policy_version_key=item["policy_version_key"],
                policy_version_selection_basis=item["policy_version_selection_basis"],
                extracted_fields=item["extracted_fields"],
                supplement_items=item["supplement_items"],
                timestamp=item["timestamp"],
            )
        )
    return AuditLog(records)


__all__ = ["AuditLoggerSkill", "AuditLog", "load_audit_log"]
