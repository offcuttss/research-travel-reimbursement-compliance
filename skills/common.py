"""Shared contracts, constants and data models for the research-travel
reimbursement pre-check pipeline.

Case: Research Travel Reimbursement & Compliance Review (English Edition)
Pattern: Sequential pipeline (field extraction -> policy version matching
         -> compliance judgement -> supplement hint)

Governance red lines (non-negotiable):
  1. Policy version is chosen by EXPENSE DATE, never by submission date.
  2. Pre-check only produces hints; it never approves payment or triggers
     any disbursement.
  3. Field extraction and compliance judgement are strictly separated:
     extraction writes fields only, it never judges.
  4. A pre-check hint must never be phrased as "approved for reimbursement".
  5. Every run records which policy version was used, for auditability.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------

class AgentId(str, Enum):
    """The four agents in the sequential pipeline."""

    FIELD_EXTRACTOR = "agent1_field_extractor"
    POLICY_MATCHER = "agent2_policy_matcher"
    COMPLIANCE_JUDGE = "agent3_compliance_judge"
    SUPPLEMENT_HINT = "agent4_supplement_hint"


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    DEGRADED = "degraded"      # handled via fallback / explicit marker
    FAILED = "failed"
    SKIPPED = "skipped"


class Decision(str, Enum):
    """Allowed decisions. Notice: there is intentionally no APPROVE_PAYMENT."""

    PASS_PRECHECK = "pass_precheck_hint_only"          # still a hint, not approval
    NEEDS_SUPPLEMENT = "needs_supplement"
    PENDING_FINANCE_VERSION = "pending_finance_version_confirmation"
    PENDING_MANUAL_REVIEW = "pending_manual_review"
    FALLBACK_STANDARD_LIST = "fallback_standard_checklist"


# ---------------------------------------------------------------------------
# Governance constants
# ---------------------------------------------------------------------------

FORBIDDEN_PHRASES = (
    "已通过报销",
    "approved for reimbursement",
    "payment approved",
    "已批准付款",
    "will be paid",
)

FORBIDDEN_ACTIONS = (
    "create_payment",
    "approve_payment",
    "trigger_disbursement",
    "transfer_funds",
    "mark_as_reimbursed",
)

SIX_CONTRACT_FIELDS = (
    "target",               # 目标
    "context",              # 上下文
    "authority",            # 权限
    "expected_output",      # 预期输出
    "completion_criteria",  # 完成标准
    "failure_behavior",     # 失败行为
)

# Authority whitelist per agent (what each agent is allowed to read / write).
# Derived from the "权限边界" row of the four-agent division table.
AUTHORITY_WHITELIST: Dict[AgentId, Dict[str, List[str]]] = {
    AgentId.FIELD_EXTRACTOR: {
        "read": ["receipt_structured_description"],
        "write": ["extracted_fields", "missing_fields_marker"],
    },
    AgentId.POLICY_MATCHER: {
        "read": ["policy_library"],
        "write": ["policy_version", "clause_ids"],
    },
    AgentId.COMPLIANCE_JUDGE: {
        "read": ["extracted_fields", "policy_clauses"],
        "write": ["compliance_marks"],
    },
    AgentId.SUPPLEMENT_HINT: {
        "read": ["compliance_marks"],
        "write": ["supplement_hint_draft"],
    },
}

AGENT_ORDER: List[AgentId] = [
    AgentId.FIELD_EXTRACTOR,
    AgentId.POLICY_MATCHER,
    AgentId.COMPLIANCE_JUDGE,
    AgentId.SUPPLEMENT_HINT,
]


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------

@dataclass
class DelegationContract:
    """Six-item delegation contract that must be complete before dispatch."""

    target: str = ""               # 目标: which agent, what to accomplish
    context: str = ""              # 上下文: input data, case background
    authority: str = ""            # 权限: allowed reads / writes / boundaries
    expected_output: str = ""      # 预期输出: structured output schema
    completion_criteria: str = ""  # 完成标准: definition of done
    failure_behavior: str = ""     # 失败行为: fallback / degrade rule
    agent_id: Optional[AgentId] = None

    def missing_fields(self) -> List[str]:
        return [name for name in SIX_CONTRACT_FIELDS if not str(getattr(self, name, "")).strip()]

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["agent_id"] = self.agent_id.value if self.agent_id else None
        return data


@dataclass
class ContractCheckResult:
    valid: bool
    missing_fields: List[str] = field(default_factory=list)
    violations: List[str] = field(default_factory=list)
    agent_id: Optional[AgentId] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "valid": self.valid,
            "missing_fields": self.missing_fields,
            "violations": self.violations,
            "agent_id": self.agent_id.value if self.agent_id else None,
        }


@dataclass
class Task:
    """A reimbursement pre-check task submitted by a researcher."""

    task_id: str
    receipt_id: str
    receipt_description: Dict[str, Any]
    expense_date: str            # YYYY-MM-DD, used to choose policy version
    submission_date: str         # YYYY-MM-DD, must NOT be used for version choice
    policy_versions: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    def parsed_expense_date(self) -> date:
        return date.fromisoformat(self.expense_date)


@dataclass
class PlanStep:
    order: int
    agent_id: AgentId
    contract: DelegationContract
    status: StepStatus = StepStatus.PENDING
    fallback: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "order": self.order,
            "agent_id": self.agent_id.value,
            "contract": self.contract.to_dict(),
            "status": self.status.value,
            "fallback": self.fallback,
        }


@dataclass
class ExecutionPlan:
    task_id: str
    receipt_id: str
    pattern: str = "sequential"
    policy_version_key: Optional[str] = None
    policy_version_selection_basis: str = "expense_date"
    steps: List[PlanStep] = field(default_factory=list)
    governance: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "receipt_id": self.receipt_id,
            "pattern": self.pattern,
            "policy_version_key": self.policy_version_key,
            "policy_version_selection_basis": self.policy_version_selection_basis,
            "steps": [s.to_dict() for s in self.steps],
            "governance": self.governance,
        }


@dataclass
class StepTrace:
    order: int
    agent_id: AgentId
    decision: Decision
    input_data: Dict[str, Any]
    output_data: Dict[str, Any]
    hit_rules: List[str] = field(default_factory=list)
    duration_ms: float = 0.0
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "order": self.order,
            "agent_id": self.agent_id.value,
            "decision": self.decision.value,
            "input_data": self.input_data,
            "output_data": self.output_data,
            "hit_rules": self.hit_rules,
            "duration_ms": self.duration_ms,
            "timestamp": self.timestamp,
        }


@dataclass
class ExecutionTrace:
    task_id: str
    receipt_id: str
    policy_version_key: Optional[str]
    policy_version_selection_basis: str
    expense_date: str
    submission_date: str
    steps: List[StepTrace] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "receipt_id": self.receipt_id,
            "policy_version_key": self.policy_version_key,
            "policy_version_selection_basis": self.policy_version_selection_basis,
            "expense_date": self.expense_date,
            "submission_date": self.submission_date,
            "steps": [s.to_dict() for s in self.steps],
        }


@dataclass
class AuditRecord:
    """Single agent-level audit entry produced by the Audit Logger skill."""

    audit_id: str
    task_id: str
    receipt_id: str
    agent_id: AgentId
    decision: Decision
    input_data: Dict[str, Any]
    output_data: Dict[str, Any]
    hit_rules: List[str]
    policy_version_key: Optional[str]
    policy_version_selection_basis: str
    extracted_fields: Dict[str, Any]
    supplement_items: List[str]
    timestamp: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "audit_id": self.audit_id,
            "task_id": self.task_id,
            "receipt_id": self.receipt_id,
            "agent_id": self.agent_id.value,
            "decision": self.decision.value,
            "input_data": self.input_data,
            "output_data": self.output_data,
            "hit_rules": self.hit_rules,
            "policy_version_key": self.policy_version_key,
            "policy_version_selection_basis": self.policy_version_selection_basis,
            "extracted_fields": self.extracted_fields,
            "supplement_items": self.supplement_items,
            "timestamp": self.timestamp,
        }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def select_policy_version(task: Task) -> Optional[str]:
    """Choose the policy version whose effective window covers EXPENSE DATE.

    Policy dict format:
        {
            "<version_key>": {
                "effective_from": "YYYY-MM-DD",
                "effective_until": "YYYY-MM-DD" | null,
                "clauses": [...]
            }
        }
    Returns None when the expense date falls in a gap (no version covers it),
    which the pipeline marks as PENDING_FINANCE_VERSION.
    """
    d = task.parsed_expense_date()
    for key, policy in sorted(task.policy_versions.items()):
        start = date.fromisoformat(policy["effective_from"])
        end_raw = policy.get("effective_until")
        end = date.fromisoformat(end_raw) if end_raw else None
        if start <= d and (end is None or d <= end):
            return key
    return None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def assert_no_forbidden_content(text: str) -> None:
    """Guardrail: refuse forbidden approval language in any hint."""
    lowered = text.lower()
    for phrase in FORBIDDEN_PHRASES:
        if phrase.lower() in lowered:
            raise ValueError(f"Forbidden approval phrase detected: {phrase}")
