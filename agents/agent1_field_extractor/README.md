# Agent 1 — Receipt Field Extractor（票据字段提取）

> **Implemented · 组员 1 负责**. 组长只提供底座与功能框架，本 Agent 及其专属工具包由组员 1 实现。

## Responsibility（干什么）
从票据影像结构化描述里抽出 **日期、金额、类别、抬头** 这些字段；字段与票面一致，缺项明确标出。

## Authority Boundary（权限边界）
- **Read only**: `receipt_structured_description`（票据结构化描述）
- **Write only**: `extracted_fields`, `missing_fields_marker`
- 只写字段、不改金额；**不做任何合规判断**（提取与判定分离）。

## Definition of Done（怎么算合格）
- 字段与票面一致；金额按原值提取，不换算、不四舍五入、不改动；
- 缺项明确标出，不臆造字段。

## On Failure（失败了咋办）
- 关键字段缺失 → 标 `NEEDS_SUPPLEMENT`（「需补件」）并列出 `missing_fields`，不臆造字段、不阻断流水线。

## Interface Contract（与底座对接）

```python
def run(step, carry):
    # step.agent_id == AgentId.FIELD_EXTRACTOR
    # carry["task"].receipt_description is the structured receipt description
    return {
        "decision": Decision.NEEDS_SUPPLEMENT,   # 或 Decision.PASS_PRECHECK（仅预检提示）
        "input": {"receipt_description": ..., "receipt_id": ...},
        "output": {
            "fields": {"date": "2023-06-15", "amount": 720.0, "category": "hotel", "header": "..."},
            "missing_fields": ["header"],
        },
        "hit_rules": ["extract.header.missing"],
        "duration_ms": 0.0,
    }
```

- Input: `receipt_structured_description`（dict 或结构化描述文本，兼容 `data/sample_receipts.json`）
- Output: `fields{date,amount,category,header}`（可选 `nights`）+ `missing_fields[]` → 由底座并入 `carry["extracted_fields"]`，供 Agent 2/3 消费
- 类别归一化为 `hotel / rail / air / taxi / meal / conference`，与 Agent 3 条款类别对齐；原始文本保留在 `raw_fields`
- Governance: 不做合规判断、不重选制度版本、不输出批准措辞、不触发支付

## Tool Package（专属工具包，组员自研）
`Agent1.py::extract_receipt_fields`：`结构化输入 → 票据字段提取所需输出`
- 确定性纯函数：无模型调用、无随机性、无时间依赖，同输入恒同输出；
- `TOOL_SPEC` 声明能力边界与禁止动作；
- 输出 `fields` + `missing_fields` + `raw_fields` + `evidence` + `hit_rules`，便于人工核对「字段与票面一致」；
- 兼容英文结构化描述（`date=...`, `amount=... CNY`, `category=hotel`, `header=(blank)`）与中文票据描述（`费用发生日期：...｜金额：¥...｜类别：...｜抬头：...`）。

## 文件清单

| 文件 | 作用 |
|---|---|
| `Agent1.py` | 自研确定性工具包（字段提取） |
| `agent.py` | 底座适配层，实现 `run(step, carry)` |
| `tests/test_agent1.py` | 工具包、主流程、底座契约集成测试 |

## 本地运行

```bash
python -m unittest discover -s agents/agent1_field_extractor/tests -v
python -m unittest discover -s tests -v
python agents/agent1_field_extractor/Agent1.py
```

## Branch
`agent-m1-field-extractor` → open a PR into `dev`.

## Anti-patterns（别踩）
- 按提交日选制度版本
- 提取字段时顺手判断合规（两个职责混一起）
- 预检提示写成「已通过报销」
