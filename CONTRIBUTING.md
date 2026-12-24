# 协作指南（Contributing）

> 科研差旅报销与合规审核系统 · 团队多人协作规范
> 项目概览见 [README.md](README.md)；分支提交合并的完整命令见 [docs/GIT_BRANCH_MERGE_TUTORIAL.md](docs/GIT_BRANCH_MERGE_TUTORIAL.md)。

## 1. 分工

| 角色 | 负责内容 | 对应目录 / 分支 |
|---|---|---|
| 组长 | 3 个底座 Skill、登录与权限分级、系统网页原型、仓库与协作文档 | `skills/`、`web/`、`lead-*` |
| 组员 1 | 票据字段提取（Agent 1） | `agents/agent1_field_extractor/`、`agent-m1-field-extractor` |
| 组员 2 | 制度版本匹配（Agent 2） | `agents/agent2_policy_matcher/`、`agent-m2-policy-matcher` |
| 组员 3 | 合规判定（Agent 3） | `agents/agent3_compliance_judge/`、`agent-m3-compliance-judge` |
| 组员 4 | 补件提示（Agent 4） | `agents/agent4_supplement_hint/`、`agent-m4-supplement-hint` |

每个 Agent 的「干什么 / 权限边界 / 怎么算合格 / 失败了咋办 / 接口契约」写在各自 `agents/agent*/README.md`。组长只做底座与功能框架，不实现 Agent 逻辑。

## 2. 协作信息放哪里（重要）

- **协作规则、分支策略、提交规范、交付物、流水线说明** → 只放本文件、`README.md`、`docs/` 的 md 文档。
- **网页 `web/`** → 只放系统本身需要的功能（登录、权限分级、4 个 Agent 独立功能页面），不承载说明文档。

## 3. 分支规则

```text
main（受保护）← dev（受保护，所有功能 PR 合并到这里）
   ├── lead-base-skills / lead-web-frontend / lead-docs
   └── agent-m1-field-extractor ~ agent-m4-supplement-hint
```

- 禁止直接向 `main` / `dev` 推送；一切改动走 PR 合并到 `dev`。
- 分支用无斜杠扁平命名：`lead-<topic>`、`agent-m<1-4>-<agent>`、`fix-<desc>`、`docs-<desc>`。
- 开工前先 `git checkout dev && git pull`，从最新 `dev` 切出自己的分支。

## 4. 提交与合并

- 提交信息：`<type>(<scope>): <简短描述>`，如 `feat(agent1): implement field extraction`。
- push 自己的分支后，在 GitHub 提 PR，base 选 `dev`，至少 1 人 Review 后合并。
- 合并后删除分支并同步 `dev`；`main` 仅在验收通过后由组长从 `dev` 合并。
- 完整命令、冲突处理、急救方案见 [docs/GIT_BRANCH_MERGE_TUTORIAL.md](docs/GIT_BRANCH_MERGE_TUTORIAL.md)。

## 5. 治理红线（所有 Agent 必须遵守）

1. 制度版本按**费用发生日**选，不按提交日；
2. 字段提取与合规判定分开，提取不做判断；
3. 预检只提示，不代替财务审核、不触发任何支付；
4. 每次运行记录所用制度版本，供审计倒查；
5. 补件提示不得写成「已通过报销」。
