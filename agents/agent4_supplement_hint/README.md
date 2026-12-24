# Agent 4 — Supplement Hint（补件提示）

> **Reserved slot · To be implemented by a team member.**
> The team lead provides the base skills and the web app only; this agent is
> owned by a team member. Replace this placeholder with your implementation.

## Responsibility（干什么）
把问题合并成一张给申请人的补件清单，用大白话说明怎么改。

## Authority Boundary（权限边界）
- **Read only**: `compliance_marks`（Agent 3 输出）
- **Write only**: `supplement_hint_draft`
- 只读合规标记；写提示草稿。

## Definition of Done（怎么算合格）
- **一次说全，不含黑话**。

## On Failure（失败了咋办）
- 生成异常 → 回退标准清单模板（`FALLBACK_STANDARD_LIST`）。

## Interface Contract（与底座对接）

```python
def run(step, carry):
    # step.agent_id == AgentId.SUPPLEMENT_HINT
    # carry["compliance_marks"] from Agent 3
    return {
        "decision": Decision.NEEDS_SUPPLEMENT,
        "input": {"compliance_marks": carry["compliance_marks"]},
        "output": {
            "items": ["请补充发票抬头。", "酒店超标 220 元，请说明原因或提供审批。"],
            "plain_language_notes": [],
        },
        "hit_rules": ["hint.merge_issues", "governance.hint_only"],
        "duration_ms": 0.0,
    }
```

- Input: `compliance_marks[]`
- Output: `supplement_hint_draft{items[], plain_language_notes[]}`
- Governance: pre-check only prompts; **never** phrase as "已通过报销" / "approved for reimbursement".

## Tool Package（专属工具包，成员自研）
为「补件提示」agent 提供可调用的确定性能力：把问题合并成一张给申请人的补件清单，用大白话说明怎么改。
`输入 → 输出：结构化输入 → 补件提示所需输出`

## Deliverables（验收要看到）
- 补件清单模板

## Branch
`agent-m4-supplement-hint` → open a PR into `dev`.
