# Agent 3 — Compliance Judge（合规判定）

> **Implemented · 成员 B 负责**. 组长只提供底座与功能框架，本 Agent 及其专属工具包由成员 B 实现。

## Responsibility（干什么）
逐项判断 **金额是否超标、日期是否在出差期内、类别是否可报**，并按适用条款核对发票抬头是否缺失；超标项写明 **超多少、按哪条**。

## Authority Boundary（权限边界）
- **Read only**: `extracted_fields`（Agent 1 输出）+ `policy_clauses`（Agent 2 选出的 `policy_version_key` / `clause_ids` 与 `task.policy_versions` 条款文本）
- **Write only**: `compliance_marks`
- 只读字段 + 条款；只写合规标记，**不重选制度版本、不批准付款、不触发支付**。

## Definition of Done（怎么算合格）
- 超标项写明超出金额与命中条款，金额按 `上限 × 间夜数` 计算；
- 依据不足不臆断，标 `PENDING_MANUAL_REVIEW`。

## On Failure（失败了咋办）
- 依据不足（制度空档期、无条款、字段缺失、无出差起止日期等）→ 标 `PENDING_MANUAL_REVIEW`（「待人工核」），并输出 `待人工核` 标记说明缺什么。

## Interface Contract（与底座对接）

```python
def run(step, carry):
    # step.agent_id == AgentId.COMPLIANCE_JUDGE
    # carry["extracted_fields"], carry["clause_ids"], carry["policy_version_key"]
    return {
        "decision": Decision.NEEDS_SUPPLEMENT,   # 或 PASS_PRECHECK / PENDING_MANUAL_REVIEW
        "input": {"fields": ..., "clause_ids": ..., "policy_version_key": ...},
        "output": {
            "compliance_marks": [
                {"item": "hotel_nightly_cap", "exceeds_by": 220.0,
                 "clause": "V2023-A3", "flag": "超标"}
            ]
        },
        "hit_rules": ["V2023-A3", "compliance.amount.exceeds"],
        "duration_ms": 0.0,
    }
```

每条 `compliance_marks` 同时保留 README 契约字段（`item` / `exceeds_by` / `clause` / `flag`）与下游 Agent 4 适配层支持的字段（`verdict` / `excess` / `rule_ref` / `severity` / `detail` / `amount` / `limit` / `mark_id` / `ticket_no`）。

- Input: `extracted_fields` + `clause_ids` + `policy_version_key`
- Output: `compliance_marks[]` → consumed by Agent 4
- Governance: **only** produce compliance marks; never approve payment.

## Tool Package（专属工具包，成员自研）
`compliance_skill.py::ComplianceSkill`：`结构化输入 → 合规判定所需输出`
- `parse_clauses()`：从 Agent 2 选出的制度版本条款中解析住宿上限、可报类别、抬头要求；
- `judge` 内含确定性核对：超标计算、出差期日期核对、类别可报核对、抬头缺失核对；
- `build_mark()`：统一生成合规标记。

## 文件清单

| 文件 | 作用 |
|---|---|
| `agent.py` | 底座适配层，实现 `run(step, carry)` |
| `compliance_judge.py` | 主流程：输入校验 → 判定 → 治理自检 → 决策 |
| `compliance_skill.py` | 自研确定性工具包 |
| `samples/` | 4 组上游样例（超标 / 跨版本边界 / 全部合规 / 依据不足） |
| `tests/` | 工具包、主流程、底座契约集成测试 |

## 本地运行

```bash
# 从仓库根目录运行全部测试（含底座 12 项）
python -m unittest discover -s tests -v
python -m unittest discover -s agents/agent3_compliance_judge/tests -v
```

## Branch
`agent-m3-compliance-judge` → open a PR into `dev`.
