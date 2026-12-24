# -*- coding: utf-8 -*-
"""Agent 4 与仓库底座的联调测试（契约层）。

覆盖：
  1. 底座风格的 compliance_marks（英文代码 + 中文 flag）能正确归一；
  2. 决策值、hit_rules、duration_ms 形状符合 skills/orchestrator.py 的期望；
  3. 输出里不会出现「已通过报销」等批准措辞；
  4. 从 Agent 1 到 Agent 4 的整条流水线能跑通；
  5. 上游标记损坏时回退标准清单，不抛异常。

运行（在 agents/agent4_supplement_hint 目录下）：
    python -m unittest discover -s tests -v
"""

import os            # 拼路径
import sys           # 改搜索路径
import unittest      # 测试框架
from types import SimpleNamespace  # 造一个最小的 step 对象

AGENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # agent4 目录
REPO_ROOT = os.path.dirname(os.path.dirname(AGENT_DIR))                          # 仓库根目录
sys.path.insert(0, AGENT_DIR)                                                    # 能 import agent
sys.path.insert(0, os.path.join(REPO_ROOT, "skills"))                            # 能 import 底座模块

import agent                                                                     # 被测的适配层
from common import AgentId, Decision, Task                                       # 底座模型
from orchestrator import OrchestratorSkill                                       # 底座编排器


POLICY_VERSIONS = {
    "V2023": {"effective_from": "2022-01-01", "effective_until": "2023-12-31",
              "clauses": ["V2023-A3: hotel cap 500/night"]},
    "V2024": {"effective_from": "2024-01-01", "effective_until": None,
              "clauses": ["V2024-A3: hotel cap 600/night"]},
}


def make_task():
    # 造一个费用发生在 2023 年、提交在 2024 年的任务，用来验证版本按费用发生日选
    return Task(
        task_id="TASK-2024-001",
        receipt_id="RCP-20230615-089",
        receipt_description={"date": "2023-06-15", "amount": 720.0, "category": "hotel", "header": ""},
        expense_date="2023-06-15",
        submission_date="2024-01-10",
        policy_versions=POLICY_VERSIONS,
    )


def make_step(agent_id=AgentId.SUPPLEMENT_HINT):
    # 底座传进来的是 PlanStep，这里只用到 agent_id
    return SimpleNamespace(agent_id=agent_id)


def make_carry(marks):
    # 模拟 Agent 1-3 跑完之后交过来的 carry
    return {
        "task": make_task(),
        "policy_version_key": "V2023",
        "compliance_marks": marks,
    }


class TestAdapterContract(unittest.TestCase):
    # 适配层本身的契约

    def test_repo_style_marks(self):
        # 底座样例里的标记写法：item 是英文代码，结论写在 flag 里
        marks = [
            {"item": "hotel_nightly_cap", "exceeds_by": 220.0, "clause": "V2023-A3", "flag": "超标"},
            {"item": "header", "flag": "缺字段"},
        ]
        result = agent.run(make_step(), make_carry(marks))
        self.assertEqual(result["decision"], Decision.NEEDS_SUPPLEMENT.value)   # 需要补件
        self.assertEqual(len(result["output"]["items"]), 2)                     # 两条提示
        joined = "".join(result["output"]["items"])
        self.assertIn("住宿费", joined)                                          # 英文代码翻成了人话
        self.assertIn("发票抬头", joined)                                        # 缺字段那条也在
        self.assertIn("V2023-A3", result["hit_rules"])                          # 依据进了 hit_rules
        self.assertIsInstance(result["duration_ms"], float)                     # 耗时是数字

    def test_no_marks_means_pass(self):
        # 没有标记 = 全部通过，但仍只是预检提示
        result = agent.run(make_step(), make_carry([]))
        self.assertEqual(result["decision"], Decision.PASS_PRECHECK.value)      # 通过
        self.assertEqual(result["output"]["items"], [])                        # 没有补件项

    def test_forbidden_phrase_is_cleaned(self):
        # 上游财务原话里带「已通过报销」，输出必须清洗掉，否则底座守门会抛异常
        marks = [{"item": "taxi_cap", "flag": "待人工核", "note": "这张票已通过报销，不用管"}]
        result = agent.run(make_step(), make_carry(marks))
        self.assertNotIn("已通过报销", str(result["output"]))                    # 禁用措辞不出现
        self.assertIn("需财务审核", str(result["output"]))                       # 换成了中性说法

    def test_broken_marks_fall_back(self):
        # 上游标记缺关键字段时回退标准清单，不抛异常
        result = agent.run(make_step(), make_carry([{"flag": "未知结论"}]))
        self.assertEqual(result["decision"], Decision.FALLBACK_STANDARD_LIST.value)  # 回退
        self.assertIn("hint.fallback.standard_checklist", result["hit_rules"])       # 规则里标明回退
        self.assertTrue(result["output"]["items"])                                   # 仍有清单可照做

    def test_wrong_agent_rejected(self):
        # 被错派给别的 agent 要立刻报错，不能悄悄算
        with self.assertRaises(ValueError):
            agent.run(make_step(AgentId.COMPLIANCE_JUDGE), make_carry([]))


class TestPipelineIntegration(unittest.TestCase):
    # 放进真实编排器里跑一遍

    def test_full_pipeline(self):
        def runner(step, carry):
            # Agent 1-3 用最小桩，Agent 4 用我们的真实实现
            if step.agent_id == AgentId.FIELD_EXTRACTOR:
                return {"decision": Decision.PASS_PRECHECK, "output": {"fields": {"date": "2023-06-15", "amount": 720.0}}}
            if step.agent_id == AgentId.POLICY_MATCHER:
                return {"decision": Decision.PASS_PRECHECK, "output": {"policy_version_key": "V2023", "clause_ids": ["V2023-A3"]}}
            if step.agent_id == AgentId.COMPLIANCE_JUDGE:
                return {"decision": Decision.NEEDS_SUPPLEMENT, "output": {"compliance_marks": [
                    {"item": "hotel_nightly_cap", "exceeds_by": 220.0, "clause": "V2023-A3", "flag": "超标"},
                ]}}
            return agent.run(step, carry)                                       # 第 4 步交给适配层

        trace = OrchestratorSkill().run(make_task(), runner)                    # 跑完整 4 步
        self.assertEqual(len(trace.steps), 4)                                  # 四步都跑了
        last = trace.steps[-1]                                                 # 最后一步是补件提示
        self.assertEqual(last.agent_id, AgentId.SUPPLEMENT_HINT)               # 确认是 Agent 4
        self.assertEqual(last.decision, Decision.NEEDS_SUPPLEMENT)             # 结论需要补件
        self.assertIn("住宿费", "".join(last.output_data["items"]))             # 大白话提示
        self.assertEqual(trace.policy_version_key, "V2023")                    # 版本按费用发生日选


if __name__ == "__main__":  # 支持直接运行
    unittest.main(verbosity=2)  # 详细输出
