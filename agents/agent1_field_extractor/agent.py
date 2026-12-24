# -*- coding: utf-8 -*-
"""Agent 1 · 票据字段提取 —— 与仓库底座的适配层。

底座契约（见 skills/common.py 与 skills/orchestrator.py）：
    run(step, carry) -> {"decision", "input", "output", "hit_rules", "duration_ms"}

本文件只做三件事：
    1. 从 carry["task"].receipt_description 只读票据结构化描述；
    2. 调用 Agent1.extract_receipt_fields() 完成确定性字段提取；
    3. 把结果翻成底座要的形状，output 只写 fields 与 missing_fields。

治理红线（不越界）：
    - 只写 extracted_fields + missing_fields_marker，不改金额；
    - 不做合规判断、不重选制度版本、不触发支付；
    - 关键字段缺失标 NEEDS_SUPPLEMENT（「需补件」），不臆造字段；
    - 不输出「已通过报销」等批准措辞。
"""

from __future__ import annotations

import os
import sys
import time
from typing import Any, Dict

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
SKILLS_DIR = os.path.join(REPO_ROOT, "skills")
if SKILLS_DIR not in sys.path:
    sys.path.insert(0, SKILLS_DIR)

from common import AgentId, Decision, assert_no_forbidden_content  # noqa: E402
import Agent1  # noqa: E402

AGENT_ID = "agent1_field_extractor"


def run(step, carry) -> Dict[str, Any]:
    """底座统一入口：一个 PlanStep + carry，返回 StepTrace 需要的内容。"""
    started = time.perf_counter()
    step_agent = getattr(step, "agent_id", None)
    step_agent = getattr(step_agent, "value", step_agent)
    if step_agent not in (None, AGENT_ID, AgentId.FIELD_EXTRACTOR.value):
        raise ValueError("本适配层只处理 %s，收到 %s" % (AGENT_ID, step_agent))

    carry = carry or {}
    task = carry.get("task")
    description = getattr(task, "receipt_description", None)
    if description is None:
        description = carry.get("receipt_description")
    receipt_id = str(getattr(task, "receipt_id", "") or "")

    result = Agent1.extract_receipt_fields(description)

    # 权限边界：output 只写 fields 与 missing_fields（对应 extracted_fields / missing_fields_marker）
    output = {
        "fields": result["fields"],
        "missing_fields": result["missing_fields"],
    }
    assert_no_forbidden_content(str(output))

    decision = Decision.NEEDS_SUPPLEMENT if result["missing_fields"] else Decision.PASS_PRECHECK
    hit_rules = list(result["hit_rules"])

    return {
        "decision": decision,
        "input": {
            "receipt_description": description,
            "receipt_id": receipt_id,
        },
        "output": output,
        "hit_rules": hit_rules,
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
    }


__all__ = ["AGENT_ID", "run"]
