# -*- coding: utf-8 -*-
"""Agent 2 · 制度版本匹配 —— 与仓库底座的适配层。

底座契约（见 skills/common.py 与 skills/orchestrator.py）：
    run(step, carry) -> {"decision", "input", "output", "hit_rules", "duration_ms"}

本文件只做三件事：
    1. 从 carry["task"].expense_date 只读费用发生日与制度库（data/policies.json）；
    2. 调用 PolicyMatcherAgent.match() 按发生日唯一确定制度版本与条款编号；
    3. 把结果翻成底座要的形状，output 只写 policy_version_key / clause_ids / selection_basis。

治理红线（不越界）：
    - 版本按费用发生日选，绝不按提交日；
    - 只读 policy_library，只写 policy_version 与 clause_ids；不做合规判定、不触发支付；
    - 制度空档期标 PENDING_FINANCE_VERSION（「待财务确认适用版本」）；
    - 每次运行记录所用版本与命中规则，供审计倒查；不输出「已通过报销」等批准措辞。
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

from common import AgentId, assert_no_forbidden_content  # noqa: E402
from policy_matcher import PolicyMatcherAgent  # noqa: E402

AGENT_ID = "agent2_policy_matcher"


def run(step, carry) -> Dict[str, Any]:
    """底座统一入口：一个 PlanStep + carry，返回 StepTrace 需要的内容。"""
    started = time.perf_counter()
    step_agent = getattr(step, "agent_id", None)
    step_agent = getattr(step_agent, "value", step_agent)
    if step_agent not in (None, AGENT_ID, AgentId.POLICY_MATCHER.value):
        raise ValueError("本适配层只处理 %s，收到 %s" % (AGENT_ID, step_agent))

    carry = carry or {}
    result = PolicyMatcherAgent().match(carry)

    output = result["output"]
    assert_no_forbidden_content(str(output))

    return {
        "decision": result["decision"],
        "input": result["input"],
        "output": output,
        "hit_rules": list(result["hit_rules"]),
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),
    }


__all__ = ["AGENT_ID", "run"]
