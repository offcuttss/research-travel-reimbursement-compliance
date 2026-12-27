# -*- coding: utf-8 -*-
"""Agent 2 · 制度版本匹配工具包（确定性能力）。

契约：费用发生日 + 制度库 -> 制度版本 + 适用条款编号

只做确定性版本匹配，不做合规判断、不审批、不触发支付：
  1. 只按 EXPENSE DATE 落入的生效区间选版本，SUBMISSION DATE 一律忽略；
  2. 列出该版本全部适用条款编号，供 Agent 3 消费；
  3. 制度空档期、日期无效、生效区间重叠或制度库为空等无法唯一确定版本的情况，
     fail-closed 标 PENDING_FINANCE_VERSION（「待财务确认适用版本」）。

治理红线：
  - 只读 policy_library；只写 policy_version 与 clause_ids；
  - 每次匹配记录所用版本与命中规则，支持审计倒查；
  - 不输出「已通过报销」等批准措辞。
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

# 允许从仓库任意工作目录直接运行，复用底座的 Decision / 禁用措辞守卫
_AGENT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(os.path.dirname(_AGENT_DIR))
_SKILLS_DIR = os.path.join(_REPO_ROOT, "skills")
if _SKILLS_DIR not in sys.path:
    sys.path.insert(0, _SKILLS_DIR)

from common import Decision, assert_no_forbidden_content  # noqa: E402

TOOL_SPEC: Dict[str, Any] = {
    "name": "policy_version_matcher",
    "input_contract": "expense_date (YYYY-MM-DD) + policy_library (data/policies.json)",
    "output_contract": "policy_version_key + clause_ids[] + selection_basis",
    "authority": {
        "read": ["policy_library"],
        "write": ["policy_version", "clause_ids"],
    },
    "selection_basis": "expense_date",
    "forbidden_actions": [
        "create_payment",
        "approve_payment",
        "trigger_disbursement",
        "transfer_funds",
        "mark_as_reimbursed",
    ],
    "forbidden_phrases": [
        "已通过报销",
        "approved for reimbursement",
        "payment approved",
        "已批准付款",
        "will be paid",
    ],
    "boundary": (
        "只读制度库、只选制度版本与条款编号；不按提交日选版、不做金额或类别合规判定、"
        "不输出批准措辞、不触发任何支付"
    ),
}

SELECTION_BASIS = "expense_date"

RULE_BY_EXPENSE_DATE = "policy.select.by_expense_date"
RULE_GAP = "policy.select.gap"
RULE_INVALID_DATE = "policy.select.invalid_expense_date"
RULE_EMPTY_LIBRARY = "policy.select.empty_library"
RULE_AMBIGUOUS = "policy.select.overlapping_windows"
RULE_NO_CLAUSES = "policy.select.no_clauses"
RULE_PENDING_VERSION = "policy.pending.finance_version"

ISO_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CAP_PATTERN = re.compile(r"(?i)\b([a-z]+)\s*<=\s*(\d+(?:\.\d+)?)\s*CNY\s*/\s*night\b")
CATEGORY_SPLIT = re.compile(r"[,，/]+")


@dataclass
class PolicyMatchResult:
    """制度版本匹配的结构化结果（含审计所需依据）。"""

    status: str  # matched / gap / invalid_date / empty_library / ambiguous
    decision: Decision
    policy_version_key: Optional[str]
    clause_ids: List[str]
    selection_basis: str = SELECTION_BASIS
    effective_from: Optional[str] = None
    effective_until: Optional[str] = None
    hit_rules: List[str] = field(default_factory=list)
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["decision"] = self.decision.value
        return data


def parse_iso_date(value: Any) -> Optional[date]:
    """只接受严格 YYYY-MM-DD；无法解析时返回 None，绝不猜测日期。"""
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not ISO_DATE_PATTERN.match(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def normalize_policy_library(raw: Any) -> Dict[str, Dict[str, Any]]:
    """兼容两种制度库形状：data/policies.json（含 versions）或 Task.policy_versions。"""
    if not isinstance(raw, dict):
        return {}
    candidate = raw
    for wrapper in ("versions", "policy_versions"):
        if isinstance(raw.get(wrapper), dict):
            candidate = raw[wrapper]
            break
    result: Dict[str, Dict[str, Any]] = {}
    for key, value in candidate.items():
        if isinstance(value, dict) and "effective_from" in value:
            result[str(key)] = value
    return result


def version_window(version: Dict[str, Any]) -> Optional[Tuple[date, Optional[date]]]:
    """解析 [effective_from, effective_until] 闭区间；effective_until 为 null 表示长期有效。"""
    start = parse_iso_date(version.get("effective_from"))
    if start is None:
        return None
    end_raw = version.get("effective_until")
    if end_raw in (None, "", "null", "None"):
        return start, None
    end = parse_iso_date(end_raw)
    if end is None or end < start:
        return None
    return start, end


def extract_clause_ids(version: Dict[str, Any]) -> List[str]:
    """按制度库原顺序取条款编号，支持 dict 条款与纯字符串条款。"""
    clauses = version.get("clauses") or []
    if not isinstance(clauses, (list, tuple)):
        return []
    ids: List[str] = []
    for clause in clauses:
        if isinstance(clause, dict):
            cid = str(clause.get("id") or "").strip()
        else:
            cid = str(clause or "").strip()
        if cid and cid not in ids:
            ids.append(cid)
    return ids


def find_covering_versions(
    versions: Dict[str, Dict[str, Any]], expense_day: date
) -> List[str]:
    """找出生效区间覆盖费用发生日的全部版本（闭区间，含首尾两天）。"""
    matches: List[str] = []
    for key in sorted(versions):
        window = version_window(versions[key])
        if window is None:
            continue
        start, end = window
        if start <= expense_day and (end is None or expense_day <= end):
            matches.append(key)
    return matches


def _pending(
    status: str,
    reason: str,
    extra_rules: List[str],
    *,
    versions: Optional[Dict[str, Dict[str, Any]]] = None,
) -> PolicyMatchResult:
    assert_no_forbidden_content(reason)
    hit_rules = [RULE_BY_EXPENSE_DATE] + extra_rules + [RULE_PENDING_VERSION]
    if versions:
        hit_rules += sorted(versions)
    return PolicyMatchResult(
        status=status,
        decision=Decision.PENDING_FINANCE_VERSION,
        policy_version_key=None,
        clause_ids=[],
        selection_basis=SELECTION_BASIS,
        hit_rules=hit_rules,
        reason=reason,
    )


def select_version_by_expense_date(
    expense_date: Any,
    policy_library: Any,
) -> PolicyMatchResult:
    """按费用发生日唯一确定制度版本与适用条款。

    提交日不参与任何计算；任何无法唯一选版的情形一律标
    PENDING_FINANCE_VERSION（「待财务确认适用版本」），绝不臆选版本。
    """
    versions = normalize_policy_library(policy_library)
    if not versions:
        return _pending(
            "empty_library",
            "制度库为空或无有效生效区间，待财务确认适用版本。",
            [RULE_EMPTY_LIBRARY],
        )

    day = parse_iso_date(expense_date)
    if day is None:
        return _pending(
            "invalid_date",
            "费用发生日缺失或格式不是 YYYY-MM-DD，待财务确认适用版本（提交日不得用于选版）。",
            [RULE_INVALID_DATE],
            versions=versions,
        )

    covering = find_covering_versions(versions, day)
    if not covering:
        return _pending(
            "gap",
            "费用发生日 %s 不在任何制度生效区间内（制度空档期），待财务确认适用版本。"
            % day.isoformat(),
            [RULE_GAP],
            versions=versions,
        )
    if len(covering) > 1:
        return _pending(
            "ambiguous",
            "费用发生日 %s 同时落入多个制度生效区间（%s），待财务确认适用版本。"
            % (day.isoformat(), ", ".join(covering)),
            [RULE_AMBIGUOUS],
            versions=versions,
        )

    key = covering[0]
    version = versions[key]
    start, end = version_window(version)
    clause_ids = extract_clause_ids(version)
    hit_rules = [RULE_BY_EXPENSE_DATE, key] + clause_ids
    if not clause_ids:
        hit_rules.append(RULE_NO_CLAUSES)
    reason = (
        "按费用发生日 %s 命中制度版本 %s（生效期 %s ~ %s，闭区间）；"
        "提交日不参与选版，仅输出预检依据，不代替财务审核。"
        % (
            day.isoformat(),
            key,
            start.isoformat() if start else "?",
            end.isoformat() if end else "长期有效",
        )
    )
    assert_no_forbidden_content(reason)

    return PolicyMatchResult(
        status="matched",
        decision=Decision.PASS_PRECHECK,
        policy_version_key=key,
        clause_ids=clause_ids,
        selection_basis=SELECTION_BASIS,
        effective_from=start.isoformat() if start else None,
        effective_until=end.isoformat() if end else None,
        hit_rules=hit_rules,
        reason=reason,
    )


def build_version_comparison_table(policy_library: Any) -> List[Dict[str, Any]]:
    """生成两版制度版本对照表（验收交付物）。"""
    versions = normalize_policy_library(policy_library)
    rows: List[Dict[str, Any]] = []
    for key in sorted(versions):
        version = versions[key]
        window = version_window(version)
        hotel_cap = None
        allowed_categories: List[str] = []
        header_clause = None
        for clause in version.get("clauses") or []:
            if not isinstance(clause, dict):
                continue
            rule = str(clause.get("rule") or "").strip()
            topic = str(clause.get("topic") or "").strip()
            cap_match = CAP_PATTERN.search(rule)
            if cap_match:
                hotel_cap = float(cap_match.group(2))
            elif topic == "reimbursable_categories":
                allowed_categories = sorted(
                    token.strip().lower()
                    for token in CATEGORY_SPLIT.split(rule)
                    if token.strip().isalpha()
                )
            elif topic == "header_required":
                header_clause = str(clause.get("id") or "").strip() or None
        rows.append(
            {
                "version": key,
                "effective_from": window[0].isoformat() if window and window[0] else None,
                "effective_until": (
                    window[1].isoformat() if window and window[1] else None
                ),  # None 表示长期有效
                "hotel_cap_cny_per_night": hotel_cap,
                "reimbursable_categories": allowed_categories,
                "header_required_clause": header_clause,
                "clause_ids": extract_clause_ids(version),
            }
        )
    return rows


def run_boundary_test_cases(policy_library: Any) -> Dict[str, Any]:
    """执行 data/policies.json 中的跨版本边界测试用例，返回逐条核验结果。"""
    cases = policy_library.get("boundary_test_cases", []) if isinstance(policy_library, dict) else []
    results: List[Dict[str, Any]] = []
    for case in cases:
        if not isinstance(case, dict):
            continue
        match = select_version_by_expense_date(case.get("expense_date"), policy_library)
        actual = match.policy_version_key
        expected = case.get("expected_version")
        results.append(
            {
                "receipt_id": case.get("receipt_id"),
                "expense_date": case.get("expense_date"),
                "submission_date": case.get("submission_date"),
                "expected_version": expected,
                "actual_version": actual,
                "decision": match.decision.value,
                "passed": actual == expected,
                "note": case.get("note", ""),
            }
        )
    return {
        "total": len(results),
        "passed": sum(1 for r in results if r["passed"]),
        "results": results,
    }


__all__ = [
    "TOOL_SPEC",
    "SELECTION_BASIS",
    "PolicyMatchResult",
    "parse_iso_date",
    "normalize_policy_library",
    "version_window",
    "extract_clause_ids",
    "find_covering_versions",
    "select_version_by_expense_date",
    "build_version_comparison_table",
    "run_boundary_test_cases",
]
