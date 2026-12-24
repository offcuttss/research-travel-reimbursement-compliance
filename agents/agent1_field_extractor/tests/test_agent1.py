# -*- coding: utf-8 -*-
"""Agent 1 单元测试 + 底座契约集成测试。"""

from __future__ import annotations

import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT_DIR = os.path.dirname(HERE)
REPO_ROOT = os.path.dirname(os.path.dirname(AGENT_DIR))
for path in (AGENT_DIR, os.path.join(REPO_ROOT, "skills")):
    if path not in sys.path:
        sys.path.insert(0, path)

import Agent1  # noqa: E402
import agent  # noqa: E402
from common import AgentId, Decision, Task, assert_no_forbidden_content  # noqa: E402


class ToolPackageTests(unittest.TestCase):
    def test_structured_dict_from_sample_receipts(self):
        out = Agent1.extract_receipt_fields({
            "date": "2023-06-15",
            "amount": "720.00 CNY",
            "category": "hotel",
            "nights": 1,
            "header": "(blank)",
        })
        self.assertEqual(out["fields"]["date"], "2023-06-15")
        self.assertEqual(out["fields"]["amount"], 720.0)
        self.assertEqual(out["fields"]["category"], "hotel")
        self.assertEqual(out["fields"]["nights"], 1)
        self.assertNotIn("header", out["fields"])
        self.assertEqual(out["missing_fields"], ["header"])
        self.assertIn("extract.header.missing", out["hit_rules"])

    def test_structured_description_text(self):
        desc = "Structured receipt description: date=2023-12-31, amount=550.00 CNY, category=hotel, nights=1, header=Example University"
        out = Agent1.extract_receipt_fields(desc)
        self.assertEqual(out["fields"]["date"], "2023-12-31")
        self.assertEqual(out["fields"]["amount"], 550.0)
        self.assertEqual(out["fields"]["header"], "Example University")
        self.assertEqual(out["missing_fields"], [])
        self.assertIn("extract.fields.complete", out["hit_rules"])

    def test_chinese_receipt_description(self):
        desc = "电子发票（铁路）｜费用发生日期：2026年3月12日｜金额：¥553.00｜类别：高铁票｜抬头：上海杉达学院"
        out = Agent1.extract_receipt_fields(desc)
        self.assertEqual(out["fields"]["date"], "2026-03-12")
        self.assertEqual(out["fields"]["amount"], 553.0)
        self.assertEqual(out["fields"]["category"], "rail")
        self.assertEqual(out["fields"]["header"], "上海杉达学院")
        self.assertEqual(out["missing_fields"], [])

    def test_amount_unchanged_and_no_compliance_judgement(self):
        out = Agent1.extract_receipt_fields({
            "date": "2023-12-31", "amount": "550.00 CNY", "category": "hotel", "header": "Example University",
        })
        self.assertEqual(out["fields"]["amount"], 550.0)
        self.assertEqual(out["raw_fields"]["amount"], "550.00 CNY")
        # 提取结果里不含任何超标/合规结论
        text = json.dumps(out, ensure_ascii=False)
        for word in ("超标", "合规", "已通过报销", "批准", "V2023", "V2024"):
            self.assertNotIn(word, text)

    def test_missing_key_fields_marked_not_fabricated(self):
        out = Agent1.extract_receipt_fields({"category": "hotel"})
        self.assertEqual(set(out["missing_fields"]), {"date", "amount", "header"})
        self.assertNotIn("date", out["fields"])
        self.assertNotIn("header", out["fields"])

    def test_deterministic(self):
        sample = "Structured receipt description: date=2023-06-15, amount=720.00 CNY, category=hotel, header=(blank)"
        self.assertEqual(Agent1.extract_receipt_fields(sample), Agent1.extract_receipt_fields(sample))


class AdapterTests(unittest.TestCase):
    def _make_task(self, description, receipt_id="RCP-TEST"):
        return Task(
            task_id="TASK-TEST",
            receipt_id=receipt_id,
            receipt_description=description,
            expense_date="2023-06-15",
            submission_date="2024-01-10",
        )

    def test_adapter_needs_supplement(self):
        task = self._make_task({
            "date": "2023-06-15", "amount": "720.00 CNY",
            "category": "hotel", "nights": 1, "header": "(blank)",
        })
        step = type("Step", (), {"agent_id": AgentId.FIELD_EXTRACTOR})()
        out = agent.run(step, {"task": task})
        self.assertEqual(out["decision"], Decision.NEEDS_SUPPLEMENT)
        self.assertEqual(set(out["output"].keys()), {"fields", "missing_fields"})
        self.assertEqual(out["output"]["missing_fields"], ["header"])
        assert_no_forbidden_content(str(out["output"]))

    def test_adapter_complete_fields(self):
        task = self._make_task("Structured receipt description: date=2023-12-31, amount=550.00 CNY, category=hotel, nights=1, header=Example University")
        step = type("Step", (), {"agent_id": AgentId.FIELD_EXTRACTOR})()
        out = agent.run(step, {"task": task})
        self.assertEqual(out["decision"], Decision.PASS_PRECHECK)
        self.assertEqual(out["output"]["fields"]["amount"], 550.0)
        self.assertEqual(out["output"]["missing_fields"], [])

    def test_reject_other_agent_step(self):
        step = type("Step", (), {"agent_id": AgentId.POLICY_MATCHER})()
        with self.assertRaises(ValueError):
            agent.run(step, {"task": self._make_task("")})


class RepoContractTests(unittest.TestCase):
    def test_full_pipeline_contract(self):
        from orchestrator import OrchestratorSkill

        data_path = os.path.join(REPO_ROOT, "data", "policies.json")
        with open(data_path, encoding="utf-8") as fp:
            policies = json.load(fp)
        policy_versions = policies.get("versions", policies.get("policy_versions", policies))

        task = Task(
            task_id="TASK-AGENT1",
            receipt_id="RCP-20230615-089",
            receipt_description={
                "date": "2023-06-15",
                "amount": "720.00 CNY",
                "category": "hotel",
                "nights": 1,
                "header": "(blank)",
            },
            expense_date="2023-06-15",
            submission_date="2024-01-10",
            policy_versions=policy_versions,
        )

        def runner(step, carry):
            if step.agent_id == AgentId.FIELD_EXTRACTOR:
                return agent.run(step, carry)
            return {"decision": Decision.PASS_PRECHECK, "output": {}}

        trace = OrchestratorSkill().run(task, runner)
        self.assertEqual(trace.policy_version_selection_basis, "expense_date")
        self.assertEqual(trace.policy_version_key, "V2023")
        first = trace.steps[0]
        self.assertEqual(first.decision, Decision.NEEDS_SUPPLEMENT)
        self.assertEqual(first.output_data["fields"]["amount"], 720.0)
        self.assertEqual(first.output_data["missing_fields"], ["header"])
        assert_no_forbidden_content(str(trace.to_dict()))


if __name__ == "__main__":
    unittest.main()
