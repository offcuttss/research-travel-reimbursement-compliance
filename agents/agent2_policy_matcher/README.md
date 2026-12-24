# Agent 2 — Policy Version Matcher（制度版本匹配）

> **Reserved slot · To be implemented by a team member.**
> The team lead provides the base skills and the web app only; this agent is
> owned by a team member. Replace this placeholder with your implementation.

## Responsibility（干什么）
按 **费用发生日** 选对应版本的报销制度，列出适用条款。

## Authority Boundary（权限边界）
- **Read only**: `policy_library`（制度库，`data/policies.json`）
- **Write only**: `policy_version`, `clause_ids`
- 只读制度库；写版本与条款编号。

## Definition of Done（怎么算合格）
- 版本按 **发生日** 而非 **提交日** 选择；记录每次使用了哪一版制度。

## On Failure（失败了咋办）
- 制度空档期 → 标 `PENDING_FINANCE_VERSION`（「待财务确认适用版本」）。

## Interface Contract（与底座对接）

```python
def run(step, carry):
    # step.agent_id == AgentId.POLICY_MATCHER
    # carry["task"].expense_date decides the version; submission_date must be ignored
    return {
        "decision": Decision.PASS_PRECHECK,
        "input": {"expense_date": carry["task"].expense_date},
        "output": {
            "policy_version_key": "V2023",
            "clause_ids": ["V2023-A3", "V2023-B1"],
            "selection_basis": "expense_date",
        },
        "hit_rules": ["policy.select.by_expense_date", "V2023-A3"],
        "duration_ms": 0.0,
    }
```

- Input: `expense_date` + `data/policies.json`
- Output: `policy_version_key` + `clause_ids[]` → consumed by Agent 3
- Reuse helper: `skills/common.py::select_policy_version(task)` implements the exact date-window rule.

## Branch
`agent-m2-policy-matcher` → open a PR into `dev`.

## Deliverables（验收要看到）
- 两版制度版本对照表
- 按发生日选版本的规则说明
- 跨版本边界日期的测试用例（`data/policies.json` 中 `boundary_test_cases`）
