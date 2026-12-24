# Agent 4 — Supplement Hint（补件提示）

> 实现：组员 4 · 分支 `agent-m4-supplement-hint` → PR 合入 `dev`
> 这一目录同时是 agent 实现、专属工具包、补件清单模板和验收测试的所在地。

## 1. Responsibility（干什么）

把 Agent 3 给出的合规标记合并成**一张**补件清单，用大白话逐条说明申请人该怎么改；
生成异常时回退标准清单模板，不让整条流水线中断。

## 2. Authority Boundary（权限边界）

- **Read only**：`carry["compliance_marks"]`（Agent 3 输出）
- **Write only**：`output`（补件提示草稿）
- 不重判合规、不修改上游标记、不触发任何支付、不替代财务审核
- 输出里不会出现「已通过报销 / approved for reimbursement」等批准措辞（命中即清洗为「需财务审核」）

## 3. Definition of Done（怎么算合格）

- **一次说全**：覆盖率自检 `self_check.coverage` 为 `n/n`，每条输入标记都有归属
- **不含黑话**：`self_check.jargon_free` 为 `true`，按黑话词表自检
- **不越权**：`self_check` 之外还输出 `boundary` 声明，说明读了什么、写了什么

## 4. On Failure（失败了咋办）

| 触发条件 | 处理 |
|---|---|
| 上游标记缺键 / 结论不认识 / severity 非法 | 回退标准清单模板，`decision = fallback_standard_checklist` |
| 上游没有任何标记且未声明全部通过 | 视为输入不完整，回退 |
| 覆盖率不足（有条标记没进清单） | 回退 |
| 生成后仍残留黑话 | 回退 |
| 生成过程抛异常 | 回退；回退本身再出错则用内置最小模板兜底 |

回退时 `output.fallback_reason` 写明原因，`output.mode == "fallback"`，**审计日志必须记录这一项**。

## 5. Interface Contract（与底座对接）

底座调用方式（`skills/orchestrator.py`）：

```python
def run(step, carry):
    # step.agent_id == AgentId.SUPPLEMENT_HINT
    # carry["compliance_marks"] 来自 Agent 3
    return {
        "decision": "needs_supplement",          # 或 pass_precheck_hint_only / fallback_standard_checklist
        "input": {"compliance_marks": [...], "policy_version_key": "V2023"},
        "output": {
            "items": ["住宿费 720 元，比标准多出 220 元。把超过标准的部分改成自费……。"],
            "plain_language_notes": ["财务原话翻译后的版本"],
            "mode": "normal",
            "fallback_reason": "",
            "summary": {...}, "self_check": {...}, "audit": {...}, "boundary": {...},
            "draft": {...},                       # 完整草稿，前端可直接渲染
        },
        "hit_rules": ["hint.merge_issues", "governance.hint_only", "V2023-A3", ...],
        "duration_ms": 3.21,
    }
```

接入方式（组长侧）：

```python
import sys, pathlib
sys.path.insert(0, str(pathlib.Path("agents/agent4_supplement_hint").resolve()))
from agent import run as supplement_hint_run     # 直接作为 step 4 的 runner
```

`step` 只需有 `agent_id`；被错派给其它 agent 时会抛 `ValueError`，避免悄悄算错。

### 字段映射（Agent 3 → 本 agent）

上游写法可能不统一，适配层只做**词汇映射**，不做判断：

| 上游 | 兼容写法 | 本 agent 内部值 |
|---|---|---|
| `verdict` | `flag`；`exceeds` / `over_cap` / `missing_field` / `ok` 等英文别名 | 超标 / 日期不符 / 类别不可报 / 缺字段 / 待人工核 / 合规 |
| `item` | `field` / `category`；`hotel_nightly_cap`、`registration_fee` 等代码 | 住宿费 / 会议注册费 …… |
| `excess` | `exceeds_by` | 差额（数字） |
| `rule_ref` | `clause` | 依据条款 |
| `severity` | `must_fix` / `manual` / `notice` | blocking / warning / info |
| 未写 `severity` | — | 合规→info，待人工核→warning，其余→blocking |
| 未写 `ticket_no` | — | 用 `task.receipt_id` |

## 6. Tool Package（专属工具包，成员自研）

`supplement_skill.py` 提供确定性的可调用能力，`run()` 只是它们的编排：

| 能力 | 函数 | 说明 |
|---|---|---|
| 结构校验 | `validate_marks` | 缺键、类型错、结论不认识、severity 非法，一次说全 |
| 同票归并 | `compose_items` | 同一张票的同一费用项合并成一条，取最重结论 |
| 大白话生成 | `build_item` / `_headline` / `_why` | 问题、原因、动作三层，金额格式化成「780 元」 |
| 黑话翻译 | `speak_plain` / `rewrite_plain` | 财务原话按对照表翻译，二次清洗 |
| 黑话自检 | `find_jargon` / `collect_plain_texts` | 逐句扫描词表，残留即判不合格 |
| 覆盖率校验 | `verify_coverage` / `count_checkable` | 每条需要提示的标记都要落进清单 |
| 模板回退 | `load_standard_template` / `build_fallback_items` | 文件缺失或损坏时用内置最小模板 |

## 7. Deliverables（验收要看到）

- **补件清单模板**：`templates/standard_checklist_template.json`（同时是回退依据）
- **Agent 实现**：`supplement_agent.py`（主流程）+ `agent.py`（底座适配）
- **专属工具包**：`supplement_skill.py`
- **契约样例**：`samples/s1_normal.json`（常规）、`s2_merge.json`（同票归并）、`s3_all_pass.json`（全部通过）、`s4_jargon.json`（黑话清洗）、`s5_broken_upstream.json`（上游异常 → 回退）
- **测试**：`tests/` 共 63 条（agent/工具包 38 + 对话层 19 + 底座契约 6）
- **可选演示**：`chat/` 纯规则对话智能体（本地网页聊天，不接大模型）

## 8. 目录结构

```text
agents/agent4_supplement_hint/
├── agent.py                      # 底座适配层：run(step, carry)
├── supplement_agent.py           # Agent 4 主流程（校验 → 生成 → 自检 → 回退）
├── supplement_skill.py           # 专属工具包（纯函数，可单独测）
├── run_agent_cli.py              # 命令行跑一单：--in 上游.json --out 草稿.json
├── templates/
│   └── standard_checklist_template.json
├── samples/                      # 5 组上游输入
├── tests/
│   ├── test_repo_contract.py     # 与底座契约联调（含整条流水线）
│   ├── test_supplement_agent.py  # agent + 工具包
│   └── test_chat_engine.py       # 对话层
└── chat/                         # 可选：纯规则对话智能体
    ├── dialog_engine.py
    ├── chat_server.py
    └── chat_ui.html
```

## 9. 怎么跑

```powershell
# 在本目录下
python -m unittest discover -s tests -v          # 全部 63 条测试

# 命令行跑一单（不经过底座）
python run_agent_cli.py --in samples\s1_normal.json --out out\s1.json

# 可选：起对话智能体（纯标准库，端口 8130）
cd chat; python chat_server.py
```

## 10. 已知边界（评审时可能被问）

1. **合并键是「票号 + 费用项名」**：同一笔费用若被拆成两个 item 名，不会被合并——需要 Agent 3 保证同名。
2. **不重判合规**：上游标 `warning` 就不升级成「必须先改」，标 `info` 一律不提示。
3. **不做日期合理性复算**：属于 Agent 3 职责，本 agent 只把结论翻译成大白话。
4. **回退时覆盖率写「未校验（已回退）」**，不伪造成 100%。
5. **空字段不编造**：底座 Task 没有申请人和出差期间字段，就留空并给通用文案，不臆测。

## 11. Branch

`agent-m4-supplement-hint` → PR 合入 `dev`。提交信息格式：`feat(agent4): ...`。
