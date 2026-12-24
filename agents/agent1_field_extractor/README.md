# Agent 1 — Receipt Field Extractor（票据字段提取）

> **Reserved slot · To be implemented by a team member.**
> The team lead provides the three base skills and the web app only; this agent
> is owned by a team member. Do not delete this placeholder — replace it with
> your implementation and update the web page status when done.

## Responsibility（干什么）
从票据影像结构化描述里抽出 **日期、金额、类别、抬头** 这些字段。

## Authority Boundary（权限边界）
- **Read only**: `receipt_structured_description`（票据结构化描述）
- **Write only**: `extracted_fields`, `missing_fields_marker`
- 只写字段、不改金额；**不做任何合规判断**（提取与判定分离）。

## Definition of Done（怎么算合格）
- 字段与票面一致；缺项明确标出。

## On Failure（失败了咋办）
- 关键字段缺失 → 标 `NEEDS_SUPPLEMENT`（「需补件」），不臆造字段。

## Interface Contract（与底座对接）
Implement a callable that matches the orchestrator's `runner` signature:

```python
def run(step, carry):
    # step.agent_id == AgentId.FIELD_EXTRACTOR
    # carry["task"].receipt_description is the structured receipt description
    return {
        "decision": Decision.NEEDS_SUPPLEMENT,   # or Decision.PASS_PRECHECK
        "input": {"receipt_description": ...},
        "output": {
            "fields": {"date": "...", "amount": 0.0, "category": "...", "header": "..."},
            "missing_fields": ["header"],
        },
        "hit_rules": ["extract.header.missing"],
        "duration_ms": 0.0,
    }
```

- Input: structured receipt description (`data/sample_receipts.json`)
- Output: `extracted_fields` + `missing_fields[]` → consumed by Agent 2/3
- Governance: never output approval language, never modify the amount.

## Branch
`agent-m1-field-extractor` → open a PR into `dev`.

## Anti-patterns（别踩）
- 按提交日选制度版本
- 提取字段时顺手判断合规（两个职责混一起）
- 预检提示写成「已通过报销」
