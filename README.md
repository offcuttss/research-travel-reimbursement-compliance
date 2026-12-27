# 科研差旅报销与合规审核

> 综合智能体系统 · 期末大项目 · 顺序式（Sequential）多智能体案例
>
> 多人协作规范见 [CONTRIBUTING.md](CONTRIBUTING.md)；分支提交合并教程见 [docs/GIT_BRANCH_MERGE_TUTORIAL.md](docs/GIT_BRANCH_MERGE_TUTORIAL.md)。

---

## 1. 案例背景

研究生出差回来贴了一堆票，财务说这张超标、那张日期对不上会议通知，规则从来没人一次说清。
本案例做**科研差旅报销预检**：制度按**费用发生日**选版本，先做票据字段提取，再对照制度做合规判定，最后出补件提示。

- **模式**：顺序式流水线（Sequential Pipeline）——像流水线，一步接一步，前一步的输出是后一步的输入；顺序本身就是控制手段。
- **治理红线（不可逾越）**：
  1. 预检结论**不代替财务审核，不触发任何支付**；
  2. 制度版本**按费用发生日选，不按提交日**；
  3. 字段提取与合规判定**分开**，提取不做判断；
  4. 每次运行**记录所用制度版本**，支持事后倒查；
  5. 补件提示**绝不写成「已通过报销」**。

> 详细案例说明见 [`docs/CASE_BRIEF.md`](docs/CASE_BRIEF.md)。

---

## 2. 分工与自研 Skill（共 7 个）

每个案例共 **7 个自研 skill**：组长开发 **3 个底座 skill**，4 位组员各开发 **1 个专属工具包**。
`skill` 是给 agent 调用的确定性能力，`agent` 是能自己推理和做决定的；**两者都要组员自己写代码**。

### 组长负责（本仓库已交付）
| # | 底座 Skill | 契约（输入 → 输出） | 代码 |
|---|---|---|---|
| 1 | 编排调度器 Orchestration Scheduler | 任务 → 执行计划（控制 4 agent 顺序、汇合、失败降级） | `skills/orchestrator.py` |
| 2 | 委托契约校验器 Delegation Contract Validator | 委托单 → 校验结果（检查六项契约与权限边界） | `skills/contract_validator.py` |
| 3 | 审计日志 Audit Logger | 执行轨迹 → 审计记录（按 agent 记录，支持事后倒查） | `skills/audit_logger.py` |

另含共享契约 `skills/common.py`、端到端演示 `skills/examples/demo_run.py`、12 项单元测试 `tests/test_base_skills.py`，以及系统网页原型 `web/`（登录 + 权限分级 + 4 个 Agent 独立功能页 + 本地后端真实接入，详见第 5 节）。

### 四位组员负责（组长不动，预留位见 `agents/` 与网页功能页）
| # | Agent | 负责人 | 专属工具包 | 预留目录 / 分支 |
|---|---|---|---|---|
| 1 | 票据字段提取 | 组员 1 | 字段提取工具包 | `agents/agent1_field_extractor/` · `agent-m1-field-extractor` |
| 2 | 制度版本匹配 | 组员 2 | 制度版本匹配工具包 | `agents/agent2_policy_matcher/` · `agent-m2-policy-matcher` |
| 3 | 合规判定 | 组员 3 | 合规判定工具包 | `agents/agent3_compliance_judge/` · `agent-m3-compliance-judge` |
| 4 | 补件提示 | 组员 4 | 补件提示工具包 | `agents/agent4_supplement_hint/` · `agent-m4-supplement-hint` |

每个 Agent 的「干什么 / 权限边界 / 怎么算合格 / 失败了咋办 / 接口契约」都写在对应 `agents/agent*/README.md` 中；网页为 4 个 Agent 各预留了独立功能页，组员按契约实现后接入对应页面即可。

---

## 3. 目录结构

```text
.
├── README.md                          # 本文件：项目说明 + 协作要求
├── .gitignore
├── skills/                            # 【组长】3 个底座 Skill + 共享契约
│   ├── common.py                      # 数据模型、治理红线、权限白名单、按发生日选版
│   ├── orchestrator.py                # 底座 1：编排调度器
│   ├── contract_validator.py          # 底座 2：委托契约校验器（六项契约）
│   ├── audit_logger.py                # 底座 3：审计日志
│   ├── __init__.py
│   └── examples/demo_run.py           # 端到端演示（stub agent）
├── tests/test_base_skills.py          # 【组长】12 项单元测试
├── web/                               # 【组长】系统功能原型（登录 + 权限分级 + 业务闭环 + 真实后端）
│   ├── index.html                      # 登录页与主框架
│   ├── styles.css                      # 页面样式
│   ├── app.js                          # 前端逻辑：角色权限、申请/审核/补件闭环
│   └── server.py                       # 本地后端：真实加载 skills/ 与 4 个 agents/ 代码
├── data/                              # 制度库与样例票据（交付物支撑）
│   ├── policies.json                  # 两版制度对照 + 跨版本边界测试用例
│   └── sample_receipts.json
├── agents/                            # 【组员】4 个 Agent 预留位（含接口契约）
│   ├── agent1_field_extractor/README.md
│   ├── agent2_policy_matcher/README.md
│   ├── agent3_compliance_judge/README.md
│   └── agent4_supplement_hint/README.md
└── docs/
    ├── CASE_BRIEF.md                  # 案例说明（英文为主）
    └── GIT_BRANCH_MERGE_TUTORIAL.md   # 分支提交合并教程（单独 md）
```

---

## 4. Git 分支层级与维护规范

采用**双主干 + 短生命周期功能分支**模型，所有开发都走 Pull Request，**禁止直接向 `main` / `dev` 推送**。

```text
main                     ← 受保护：可交付 / 验收快照（只接收来自 dev 的 PR）
 └── dev                 ← 受保护：集成分支（所有功能 PR 合并到这里）
      ├── lead-base-skills        【组长】3 个底座 skill
      ├── lead-web-frontend       【组长】系统功能原型
      ├── lead-docs               【组长】README / 教程 / 文档
      ├── agent-m1-field-extractor   【组员 1】
      ├── agent-m2-policy-matcher    【组员 2】
      ├── agent-m3-compliance-judge  【组员 3】
      └── agent-m4-supplement-hint   【组员 4】
```

### 分支命名
| 类型 | 命名格式 | 从哪切出 | 合回哪 |
|---|---|---|---|
| 组长功能 | `lead-<topic>` | `dev` | `dev` |
| 组员 Agent | `agent-m<n>-<agent>` | `dev` | `dev` |
| 修复 | `fix/<short-desc>` | `dev` | `dev` |
| 文档 | `docs/<short-desc>` | `dev` | `dev` |

- 分支名只用小写字母、数字、连字符 `-`，不含空格与中文。
- 一个分支只做一件事；分支存活时间尽量短，及时合并删除。

### 提交信息（Conventional Commits）
```text
<type>(<scope>): <简短描述>
```
- `type`：`feat` 新功能 / `fix` 修复 / `docs` 文档 / `test` 测试 / `refactor` 重构 / `chore` 杂项
- `scope`：`orchestrator` / `validator` / `audit` / `web` / `agent1` ~ `agent4` / `docs`
- 示例：`feat(agent3): implement compliance judgement marks`

### 合并流程（人人必须遵守）
1. 从最新的 `dev` 切出自己的分支；
2. 在自己的分支上开发、提交、本地跑测试；
3. `git push -u origin <你的分支>`，在 GitHub 上开 PR，目标分支选 **`dev`**；
4. 至少 1 位其他成员 Review 通过后合并（ Squash and merge 或 Create a merge commit，勿用 Rebase 打乱历史）；
5. 合并后删除远程分支，本地 `git checkout dev && git pull` 同步；
6. 只有当 `dev` 通过整体验收，由组长开 PR 合并到 `main` 并打 tag。

> **完整命令、冲突处理与图示见 [`docs/GIT_BRANCH_MERGE_TUTORIAL.md`](docs/GIT_BRANCH_MERGE_TUTORIAL.md)。**

---

## 5. 本地运行与测试

```bash
# 运行底座端到端演示（含 stub agent，无需组员代码）
python skills/examples/demo_run.py

# 运行全套单元测试（底座 + 4 个 Agent）
python -m unittest discover -s tests -v

# 启动网页后端（真实加载 skills/ 与 agents/ 代码，端口 8765）
python web/server.py 8765
# 浏览器访问 http://127.0.0.1:8765
```

演示与测试已验证通过：制度版本按费用发生日选中 `V2023`（而非提交日对应的 `V2024`），六项契约全部通过校验，审计日志可按 agent / 规则 / 版本倒查。

### 网页功能与业务闭环

网页不是静态数据展示：`web/server.py` 用 `importlib` 真实加载底座 `skills/` 与四位组员的 `agents/` 代码，前端所有合规计算都经 `/api/pipeline`、`/api/agent1`~`/api/agent4` 调用真实逻辑得出。

- **角色权限分级**：申请人、财务审核、系统管理员；申请人只见「我的申请 / 提交报销申请 / 补件提示与提交」，看不到审核工作台与业务 Agent；管理员除财务能力外可在「权限管理」矩阵点击开关各角色权限，改动实时生效并存本机。
- **端到端预检 + 4 个 Agent 功能页**：票据字段提取、制度版本匹配、合规判定、补件提示各自独立可交互，均按真实代码计算，可切换样例。
- **完整审核闭环**（仅合规核定，不触发付款）：
  1. 申请人在「提交报销申请」填表，生成「待审核」单据进入财务工作台；
  2. 财务在「审核工作台」点「审核」，后端跑真实预检给出制度版本、合规标记与补件清单作为依据，财务作两种处置：**退回补件** 或 **完成核定**（审核本身即人工步骤，不设虚构的「转人工」环节）；
  3. 退回补件会把真实补件清单写入单据，申请人「我的申请」出现「去补件」，在「补件提示与提交」按清单补齐发票抬头 / 报销金额并说明后提交，票据描述随之更新、状态回到「待审核」；
  4. 财务按补齐后的票据再次审核，推荐转为「完成核定」，核定后单据为「已核定」终态。
  5. 全过程留痕：审核记录、补件记录、审计记录（可按 agent / 规则 / 版本倒查）。

---

## 6. 验收清单（交付物）

- [ ] 两版制度版本对照表（`data/policies.json`）
- [ ] 按发生日选版本的规则说明（`skills/common.py::select_policy_version` + `docs/CASE_BRIEF.md`）
- [ ] 补件清单模板（`agents/agent4_supplement_hint/README.md` + 演示输出）
- [ ] 跨版本边界日期的测试用例（`data/policies.json` 的 `boundary_test_cases` + `tests/`）
- [ ] 3 个底座 Skill + 12 项测试全绿
- [ ] 4 个 Agent 由 4 位组员各自实现并合入 `dev`
- [ ] 网页登录 + 权限分级可用，4 个 Agent 独立功能页已真实接入后端代码
- [ ] 业务闭环可走通：提交申请 → 财务审核处置（退回补件 / 完成核定）→ 申请人补件 → 再次审核核定，全过程留痕

---

## 7. 首次推送到 GitHub（组长操作）

本仓库已按上述规范完成本地初始化与分支搭建。首次连接远端时：

```bash
# 1. 在 GitHub 新建一个空仓库（不要勾选 README / .gitignore，避免冲突）
#    仓库名建议：research-travel-reimbursement-compliance-en

# 2. 添加远端（把 <URL> 换成你的仓库地址）
git remote add origin https://github.com/<your-username>/research-travel-reimbursement-compliance-en.git

# 3. 推送主干与所有分支
git push -u origin main
git push origin dev
git push origin --all

# 4. 在 GitHub 设置里保护 main 与 dev 分支：
#    Settings → Branches → Branch protection rules → 勾选 main 和 dev，
#    开启 "Require a pull request before merging"，禁止直接 push。
```

推送后，组员按第 4 节和教程克隆、切分支、提 PR 即可协作。
