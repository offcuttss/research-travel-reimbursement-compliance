# -*- coding: utf-8 -*-
"""Agent 2 · 制度版本匹配 —— 主流程（只读制度库，只写版本与条款）。

输入来源限定：
  - carry["task"].expense_date（费用发生日，唯一选版依据）
  - carry["task"].policy_versions 或仓库 data/policies.json（制度库，只读）

绝不使用 submission_date 选版，绝不读取 extracted_fields / compliance_marks
做合规判断；制度空档期、日期无效、区间重叠或库为空时 fail-closed 标
PENDING_FINANCE_VERSION（「待财务确认适用版本」）。
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, Optional

_AGENT_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(os.path.dirname(_AGENT_DIR))
_SKILLS_DIR = os.path.join(_REPO_ROOT, "skills")
if _SKILLS_DIR not in sys.path:
    sys.path.insert(0, _SKILLS_DIR)
if _AGENT_DIR not in sys.path:
    sys.path.insert(0, _AGENT_DIR)

from common import assert_no_forbidden_content  # noqa: E402
import policy_matcher_skill as skill  # noqa: E402

DEFAULT_POLICY_LIBRARY_PATH = os.path.join(_REPO_ROOT, "data", "policies.json")
ALLOWED_OUTPUT_KEYS = frozenset({"policy_version_key", "clause_ids", "selection_basis"})


def load_default_policy_library() -> Dict[str, Any]:
    """只读加载仓库制度库 data/policies.json；缺失时返回空 dict。"""
    if not os.path.isfile(DEFAULT_POLICY_LIBRARY_PATH):
        return {}
    with open(DEFAULT_POLICY_LIBRARY_PATH, "r", encoding="utf-8") as fp:
        return json.load(fp)


def resolve_policy_library(carry: Dict[str, Any], policy_library: Any = None) -> Any:
    """按优先级只读解析制度库：显式传入 > carry > task.policy_versions > data/policies.json。"""
    if policy_library is not None:
        return policy_library
    injected = carry.get("policy_library")
    if injected:
        return injected
    task = carry.get("task")
    task_versions = getattr(task, "policy_versions", None) if task is not None else None
    if task_versions:
        return task_versions
    return load_default_policy_library()


def resolve_expense_date(carry: Dict[str, Any]) -> Any:
    """只取费用发生日；submission_date 不参与，也不作为兜底。"""
    task = carry.get("task")
    value = getattr(task, "expense_date", None) if task is not None else None
    if value is None:
        value = carry.get("expense_date")
    return value


class PolicyMatcherAgent:
    """Agent 2 主流程：费用发生日 + 制度库 -> 制度版本 + 适用条款。"""

    name = "policy_version_matcher"
    input_contract = "expense_date + policy_library"
    output_contract = "policy_version_key + clause_ids[] + selection_basis"

    def match(
        self,
        carry: Dict[str, Any],
        policy_library: Any = None,
    ) -> Dict[str, Any]:
        """执行一次制度版本匹配，返回底座 runner 所需的字典（不含 duration_ms）。"""
        carry = carry if isinstance(carry, dict) else {}
        expense_date = resolve_expense_date(carry)
        library = resolve_policy_library(carry, policy_library)
        versions = skill.normalize_policy_library(library)
        task = carry.get("task")
        receipt_id = str(getattr(task, "receipt_id", "") or "")

        result = skill.select_version_by_expense_date(expense_date, library)

        # 权限边界：output 只写 policy_version / clause_ids 对应的三项契约字段
        output = {
            "policy_version_key": result.policy_version_key,
            "clause_ids": list(result.clause_ids),
            "selection_basis": result.selection_basis,
        }
        assert_no_forbidden_content(str(output))
        assert set(output) == ALLOWED_OUTPUT_KEYS

        input_data = {
            "expense_date": expense_date,
            "ignored_fields": ["submission_date"],
            "policy_library_versions": sorted(versions),
            "receipt_id": receipt_id,
            "selection_rule": "effective_from <= expense_date <= effective_until (inclusive; open-ended if null)",
            "match_status": result.status,
            "match_reason": result.reason,
        }
        assert_no_forbidden_content(str(input_data))

        return {
            "decision": result.decision,
            "input": input_data,
            "output": output,
            "hit_rules": list(result.hit_rules),
            "status": result.status,
        }

    def match_by_date(self, expense_date: Any, policy_library: Any) -> Dict[str, Any]:
        """纯函数式入口：便于直接按日期与制度库调用。"""
        return self.match({"expense_date": expense_date}, policy_library=policy_library)


__all__ = [
    "ALLOWED_OUTPUT_KEYS",
    "DEFAULT_POLICY_LIBRARY_PATH",
    "PolicyMatcherAgent",
    "load_default_policy_library",
    "resolve_expense_date",
    "resolve_policy_library",
]
