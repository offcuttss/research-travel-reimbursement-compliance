# Agent 3 — Compliance Judge（合规判定）

> **Reserved slot · To be implemented by a team member.**
> The team lead provides the base skills and the web app only; this agent is
> owned by a team member. Replace this placeholder with your implementation.

## Responsibility（干什么）
逐项判断 **金额是否超标、日期是否在出差期内、类别是否可报**。

## Authority Boundary（权限边界）
- **Read only**: `extracted_fields`（Agent 1 输出）+ `policy_clauses`（Agent 2 输出）
- **Write only**: `compliance_marks`
- 只读字段 + 条款；写合规标记。

## Definition of Done（怎么算合格）
- 超标项写明 **超多少、按哪条**；依据不足不臆断。

## On Failure（失败了咋办）
- 判定依据不足 → 标 `PENDING_MANUAL_REVIEW`（「待人工核」）。

## Interface Contract（与底座对接）

```python
def run(step, carry):
    # step.agent_id == AgentId.COMPLIANCE_JUDGE
    # carry["extracted_fields"], carry["clause_ids"], carry["policy_version_key"]
    return {
        "decision": Decision.NEEDS_SUPPLEMENT,
        "input": {"fields": carry["extracted_fields"], "clause_ids": carry.get("clause_ids", [])},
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

- Input: `extracted_fields` + `clause_ids`
- Output: `compliance_marks[]` → consumed by Agent 4
- Governance: **only** produce compliance marks; never approve payment.

## Tool Package（专属工具包，成员自研）
为「合规判定」agent 提供可调用的确定性能力：逐项判断金额是否超标、日期是否在出差期内、类别是否可报。
`输入 → 输出：结构化输入 → 合规判定所需输出`

## Branch
`agent-m3-compliance-judge` → open a PR into `dev`.
