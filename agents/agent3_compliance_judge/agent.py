# -*- coding: utf-8 -*-
"""Agent 3 · 合规判定 —— 与仓库底座的适配层。

底座契约（见 skills/common.py 与 skills/orchestrator.py）：
    run(step, carry) -> {"decision", "input", "output", "hit_rules", "duration_ms"}

本文件只做三件事：
    1. 从 carry 只读上游字段与 Agent 2 选出的制度版本/条款；
    2. 调用 compliance_judge.run() 完成逐项判定；
    3. 把结果翻成底座要的形状，output 只写 compliance_marks。

治理红线（不越界）：
    - 只用费用发生日对应的制度版本（由 Agent 2 选定），绝不按提交日重选；
    - 只读 extracted_fields + policy_clauses，只写 compliance_marks；
    - 依据不足标「待人工核」，不臆断、不批准付款、不触发支付。
"""

from __future__ import annotations

import os
import sys
import time
from typing import Any, Dict

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

# 允许从仓库任意工作目录运行，复用底座的 Decision / 禁用措辞守卫
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
SKILLS_DIR = os.path.join(REPO_ROOT, "skills")
if SKILLS_DIR not in sys.path:
    sys.path.insert(0, SKILLS_DIR)

from common import assert_no_forbidden_content  # noqa: E402
import compliance_judge  # noqa: E402

AGENT_ID = "agent3_compliance_judge"


def _read_trip_period(carry: Dict[str, Any], fields: Dict[str, Any]) -> Any:
    """只读出差期上下文；没有就返回 None，不臆造。"""
    for source in (carry.get("travel_period"), fields.get("travel_period")):
        if source:
            return source
    task = carry.get("task")
    if task is None:
        return None
    for attr in ("travel_period", "trip_period"):
        value = getattr(task, attr, None)
        if value:
            return value
    start = getattr(task, "trip_start", None) or getattr(task, "travel_start", None)
    end = getattr(task, "trip_end", None) or getattr(task, "travel_end", None)
    if start or end:
        return {"start": start, "end": end}
    return None


def run(step, carry) -> Dict[str, Any]:
    """底座统一入口：一个 PlanStep + carry，返回 StepTrace 需要的内容。"""
    started = time.perf_counter()
    step_agent = getattr(step, "agent_id", None)
    step_agent = getattr(step_agent, "value", step_agent)
    if step_agent not in (None, AGENT_ID):
        raise ValueError("本适配层只处理 %s，收到 %s" % (AGENT_ID, step_agent))

    carry = carry or {}
    task = carry.get("task")
    fields = carry.get("extracted_fields") or {}
    clause_ids = carry.get("clause_ids") or []
    policy_version_key = carry.get("policy_version_key")
    policy_versions = getattr(task, "policy_versions", None) if task is not None else None
    expense_date = getattr(task, "expense_date", None) if task is not None else None
    receipt_id = str(getattr(task, "receipt_id", "") or "")

    result = compliance_judge.ComplianceJudgeAgent().run(
        fields=fields,
        clause_ids=clause_ids,
        policy_version_key=policy_version_key,
        policy_versions=policy_versions,
        trip_period=_read_trip_period(carry, fields),
        expense_date=expense_date,
        receipt_id=receipt_id,
    )

    # 权限边界：output 只写 compliance_marks
    output = {"compliance_marks": result["compliance_marks"]}
    assert_no_forbidden_content(str(output))

    return {
        "decision": result["decision"],
        "input": {
            "fields": fields,
            "clause_ids": list(clause_ids),
            "policy_version_key": policy_version_key,
            "receipt_id": receipt_id,
        },
        "output": output,
        "hit_rules": result["hit_rules"],
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
    }
