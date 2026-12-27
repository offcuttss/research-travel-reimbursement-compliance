# Agent 2 — Policy Version Matcher（制度版本匹配）

> **Implemented · 组员 2 负责**. 组长只提供底座与功能框架，本 Agent 及其专属工具包由组员 2 实现。

## Responsibility（干什么）
按 **费用发生日** 选对应版本的报销制度，列出适用条款编号，交给 Agent 3 做合规判定。

## Authority Boundary（权限边界）
- **Read only**: `policy_library`（制度库，`data/policies.json` 或 `task.policy_versions`）
- **Write only**: `policy_version`, `clause_ids`
- 只读制度库；只写版本与条款编号。不读取提取字段做合规判断、不按提交日选版、不触发任何支付。

## Definition of Done（怎么算合格）
- 版本按 **费用发生日** 而非 **提交日** 选择：`effective_from <= expense_date <= effective_until`（首尾均含，`effective_until = null` 表示长期有效）；
- 每次运行记录所用制度版本与命中规则（`policy_version_key` / `clause_ids` / `hit_rules`），供审计日志按版本、规则倒查；
- 输出严格限定为 `policy_version_key`、`clause_ids[]`、`selection_basis`，不含「已通过报销」等批准措辞。

## On Failure（失败了咋办）
- **制度空档期**（费用发生日不落入任何版本生效区间）→ 标 `PENDING_FINANCE_VERSION`（「待财务确认适用版本」），`policy_version_key = null`、`clause_ids = []`；
- 同样 fail-closed 的情形：费用发生日缺失或不是 `YYYY-MM-DD`、制度库为空、多个版本生效区间重叠（无法唯一选版）。绝不臆选版本或退而使用提交日。

## Interface Contract（与底座对接）

```python
def run(step, carry):
    # step.agent_id == AgentId.POLICY_MATCHER
    # carry["task"].expense_date decides the version; submission_date must be ignored
    return {
        "decision": Decision.PASS_PRECHECK,   # 命中版本；空档期等无法选版时为 Decision.PENDING_FINANCE_VERSION
        "input": {
            "expense_date": carry["task"].expense_date,
            "ignored_fields": ["submission_date"],
            "policy_library_versions": ["V2023", "V2024"],
            "receipt_id": "...",
            "selection_rule": "effective_from <= expense_date <= effective_until (inclusive; open-ended if null)",
            "match_status": "matched",
            "match_reason": "按费用发生日 ... 命中制度版本 ...；提交日不参与选版，仅输出预检依据，不代替财务审核。",
        },
        "output": {
            "policy_version_key": "V2023",
            "clause_ids": ["V2023-A3", "V2023-B1", "V2023-C1"],
            "selection_basis": "expense_date",
        },
        "hit_rules": ["policy.select.by_expense_date", "V2023", "V2023-A3", "V2023-B1", "V2023-C1"],
        "duration_ms": 0.0,
    }
```

- Input: `expense_date` + `data/policies.json`（复用底座 `skills/common.py::select_policy_version` 的按发生日闭区间规则）
- Output: `policy_version_key` + `clause_ids[]` → 由底座并入 `carry`，供 Agent 3 按条款判定
- 命中版本时 `decision = PASS_PRECHECK`（仅是预检提示，不等于批准报销）；进入空档期等降级路径时为 `PENDING_FINANCE_VERSION`（底座将该步标记为 `degraded`）

## 按发生日选版本的规则说明
1. **唯一依据**：只取 `carry["task"].expense_date`；`submission_date` 只出现在 `input.ignored_fields` 中，不参与任何比较或兜底。
2. **闭区间匹配**：`effective_from <= expense_date <= effective_until`，`effective_until = null` 表示长期有效。
3. **唯一性**：必须恰好命中一个版本；0 个命中 → 制度空档期；>1 个命中 → 区间重叠，两者均标 `PENDING_FINANCE_VERSION`。
4. **可倒查**：`hit_rules` 含 `policy.select.by_expense_date`、版本编号与全部条款编号；审计日志记录 `policy_version_key`、`policy_version_selection_basis = expense_date`。
5. **职责边界**：本 Agent 不判断金额是否超标、类别是否可报；那是 Agent 3 的事。

## 两版制度版本对照表（验收交付物）

| 版本 | 生效区间（闭区间） | 住宿上限 | 可报类别 | 抬头条款 | 全部条款编号 |
|---|---|---|---|---|---|
| **V2023** | 2022-01-01 ~ 2023-12-31 | ¥500 / 晚 | rail, air, hotel | `V2023-C1` | `V2023-A3`, `V2023-B1`, `V2023-C1` |
| **V2024** | 2024-01-01 ~ 长期有效 | ¥600 / 晚 | rail, air, hotel, taxi | `V2024-C1` | `V2024-A3`, `V2024-B1`, `V2024-C1` |

- 主要变化：住宿上限从 ¥500/晚（V2023）提高到 ¥600/晚（V2024）；出租车（taxi）自 V2024 起可报。
- 边界示例：同为 ¥550 住宿，费用发生日 `2023-12-31` 命中 V2023（超上限 ¥50，即使提交日为 `2024-01-10`）；费用发生日 `2024-01-01` 命中 V2024（未超上限）。

## 跨版本边界日期测试用例（验收交付物）
来自 `data/policies.json::boundary_test_cases`，可用 `python run_agent_cli.py --boundary-cases` 一键核验：

| 票据 | 费用发生日 | 提交日 | 期望版本 | 说明 | 本 Agent 决策 |
|---|---|---|---|---|---|
| BT-01 | 2023-12-31 | 2024-01-10 | `V2023` | 跨版本边界：旧版适用 | `PASS_PRECHECK` |
| BT-02 | 2024-01-01 | 2024-01-10 | `V2024` | 跨版本边界：新版适用 | `PASS_PRECHECK` |
| BT-03 | 2025-06-01 | 2025-06-05 | `V2024` | 开放式当前版本 | `PASS_PRECHECK` |
| BT-04 | 2021-06-01 | 2024-01-10 | `null` | 制度空档期 → 待财务确认适用版本 | `PENDING_FINANCE_VERSION` |

## Tool Package（专属工具包，组员自研）
`policy_matcher_skill.py`：`费用发生日 + 制度库 -> 制度版本 + 适用条款编号`
- 确定性纯函数 `select_version_by_expense_date()`：无模型调用、无随机性、无时间依赖，同输入恒同输出；`TOOL_SPEC` 声明能力边界与禁止动作；
- 兼容 `data/policies.json`（含 `versions`）与 `Task.policy_versions` 两种制度库形状；
- `build_version_comparison_table()` 与 `run_boundary_test_cases()` 直接产出对照表与边界核验结果；
- `policy_matcher.py::PolicyMatcherAgent` 为主流程，负责权限边界与制度库只读解析；
- `agent.py::run(step, carry)` 为底座适配层。

## 文件清单

| 文件 | 作用 |
|---|---|
| `policy_matcher_skill.py` | 自研确定性工具包（按发生日选版、条款抽取、对照表、边界用例核验） |
| `policy_matcher.py` | Agent 2 主流程（制度库只读解析、输出权限边界） |
| `agent.py` | 底座适配层，实现 `run(step, carry)` |
| `run_agent_cli.py` | 命令行演示入口（选版 / 对照表 / 边界用例） |
| `tests/test_agent2.py` | 工具包、主流程、跨版本边界与 4 Agent 端到端契约测试 |
| `README.md` | 本文件 |

## 本地运行

```bash
python -m unittest discover -s agents/agent2_policy_matcher/tests -v
python -m unittest discover -s tests -v
python agents/agent2_policy_matcher/run_agent_cli.py --expense-date 2023-12-31 --submission-date 2024-01-10
python agents/agent2_policy_matcher/run_agent_cli.py --comparison
python agents/agent2_policy_matcher/run_agent_cli.py --boundary-cases
```

## Branch & Delivery
`agent-m2-policy-matcher` → PR into `dev`（组员 2 `Serena-studio` 交付分支；Agent 2 实现已通过 PR #4 合入 `dev`/`main`，本提交以 GitHub 关联账号补齐分支与贡献者归属）。

## Anti-patterns（别踩）
- 按提交日选制度版本，或用提交日填补费用发生日缺失
- 制度空档期时随便挑一个版本继续往下走
- 在本 Agent 里判金额是否超标（与 Agent 3 职责混淆）
- 预检提示写成「已通过报销」，或触发支付
