"""Base Skill 2: Delegation Contract Validator (委托契约校验器).

Contract: DelegationOrder -> ContractCheckResult
  Input : a delegation order (six-item contract + agent_id)
  Output: validation result with missing fields and policy violations

Checks that every delegation spells out all six items:
  target / context / authority / expected_output / completion_criteria /
  failure_behavior
and that the authority stays inside the agent's permission boundary and
contains no payment-related action.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from common import (
    AUTHORITY_WHITELIST,
    FORBIDDEN_ACTIONS,
    FORBIDDEN_PHRASES,
    AgentId,
    ContractCheckResult,
    DelegationContract,
    PlanStep,
    SIX_CONTRACT_FIELDS,
)


NEGATION_MARKERS = (
    "不出现", "不得", "不应", "禁止", "避免", "不含", "勿", "不写", "不输出",
    "forbidden", "must not", "never", "without", "do not", "no ",
)


def _is_negated(text: str, idx: int) -> bool:
    """True when a forbidden term appears inside a prohibition instruction."""
    window = text[max(0, idx - 28):idx].lower()
    return any(marker in window for marker in NEGATION_MARKERS)


def _as_contract(order: Any) -> Tuple[DelegationContract, Optional[AgentId]]:
    """Accept a DelegationContract, a PlanStep, or a plain dict."""
    if isinstance(order, PlanStep):
        return order.contract, order.agent_id
    if isinstance(order, DelegationContract):
        return order, order.agent_id
    if isinstance(order, dict):
        agent_raw = order.get("agent_id")
        try:
            agent_id = AgentId(agent_raw) if agent_raw else None
        except ValueError:
            agent_id = None
        contract = DelegationContract(
            **{k: order.get(k, "") for k in SIX_CONTRACT_FIELDS},
            agent_id=agent_id,
        )
        return contract, agent_id
    raise TypeError(f"Unsupported delegation order type: {type(order)!r}")


def validate_delegation(order: Any) -> ContractCheckResult:
    """Validate a single delegation order against the six-item contract."""
    contract, agent_id = _as_contract(order)
    missing = contract.missing_fields()
    violations: List[str] = []

    blob = " ".join(
        str(getattr(contract, name, "")) for name in SIX_CONTRACT_FIELDS
    ).lower()

    # 1. No forbidden payment actions / approval language anywhere in the order.
    #    Ignore occurrences inside explicit prohibition clauses such as
    #    "不得出现「已通过报销」", which are guardrail instructions, not requests.
    for action in FORBIDDEN_ACTIONS:
        for match in re.finditer(re.escape(action), blob):
            if not _is_negated(blob, match.start()):
                violations.append(f"forbidden_payment_action:{action}")
                break
    for phrase in FORBIDDEN_PHRASES:
        for match in re.finditer(re.escape(phrase.lower()), blob):
            if not _is_negated(blob, match.start()):
                violations.append(f"forbidden_approval_phrase:{phrase}")
                break

    # 2. Authority field must stay within the agent's read/write whitelist.
    if agent_id is not None and "authority" not in missing:
        whitelist = AUTHORITY_WHITELIST.get(agent_id)
        if whitelist is None:
            violations.append("unknown_agent_authority_boundary")
        else:
            allowed = set(whitelist["read"]) | set(whitelist["write"])
            # Tokens are written as "read:xxx / write:yyy" in generated contracts.
            tokens = set(re.findall(r"[a-z_]{3,}", blob))
            referenced = {t for t in tokens if t in {
                *whitelist["read"], *whitelist["write"]
            }}
            # Detect obvious out-of-bound writes such as "write:payment".
            for m in re.finditer(r"write\s*:\s*([a-z_]+)", blob):
                if m.group(1) not in set(whitelist["write"]):
                    violations.append(f"authority_escalation:write:{m.group(1)}")
            # Ensure the declared authority names at least one allowed resource.
            if not referenced and not any(
                word in blob for word in ("只读", "read", "write", "写")
            ):
                violations.append("authority_boundary_not_declared")

    # 3. failure_behavior must describe a degrade/fallback, not "ignore".
    if "failure_behavior" not in missing:
        fb = str(contract.failure_behavior).lower()
        if any(bad in fb for bad in ("忽略", "ignore", "skip silently", "不管")):
            violations.append("failure_behavior_must_degrade_not_ignore")

    return ContractCheckResult(
        valid=(not missing and not violations),
        missing_fields=missing,
        violations=violations,
        agent_id=agent_id,
    )


def validate_plan(steps: Iterable[PlanStep]) -> List[ContractCheckResult]:
    """Validate every delegation in a plan; returns results in step order."""
    return [validate_delegation(step) for step in steps]


class ContractValidatorSkill:
    """Thin OO facade so the skill can be imported as a callable capability."""

    name = "delegation_contract_validator"
    input_contract = "DelegationOrder (six-item contract + agent_id)"
    output_contract = "ContractCheckResult"

    def __call__(self, order: Any) -> ContractCheckResult:
        return validate_delegation(order)

    def validate_all(self, steps: Iterable[PlanStep]) -> List[ContractCheckResult]:
        return validate_plan(steps)


__all__ = [
    "ContractValidatorSkill",
    "validate_delegation",
    "validate_plan",
]
