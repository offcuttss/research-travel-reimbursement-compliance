# 分支 · 提交 · 合并 操作教程

> 面向本仓库全体组员（4 位 Agent 负责人 + 组长）。
> 目标：每个人只在自己的分支写代码，通过 Pull Request 合并到 `dev`，绝不直接改 `main` / `dev`。

---

## 0. 先记住这张图

```text
main   ●────────────────────────────────●──────────▶  受保护：验收快照
        \                              /
dev      ●────●──────────●────────────●────────────▶  受保护：集成分支
              \          /            \
               ●──●──●──┘              ●──●──●──┐
          agent-m1-field-extractor   agent-m2-policy-matcher   （其余组员同理）
            （组员 1 开发）            （组员 2 开发）
```

- **主干**：`main`（发布）、`dev`（集成）——受保护，只能由 PR 合并。
- **分支**：每个人从 `dev` 切自己的功能分支，开发完提 PR 合回 `dev`。
- **合并方向**：`自己的分支 → dev → main`，不反向、不跨级。

---

## 1. 首次准备（只做一次）

### 1.1 安装与配置 Git
```bash
git --version
git config --global user.name  "你的名字"
git config --global user.email "你的邮箱"
```

### 1.2 克隆仓库
```bash
git clone https://github.com/<your-username>/research-travel-reimbursement-compliance-en.git
cd research-travel-reimbursement-compliance-en
```

### 1.3 查看分支
```bash
git branch -a          # 本地 + 远程所有分支
git status             # 当前状态
```

---

## 2. 日常开发完整流程（每次都按这个来）

### 第 1 步：同步最新的 dev
```bash
git checkout dev
git pull origin dev
```
> 开工前必须先同步，避免基于旧代码开发导致大量冲突。

### 第 2 步：从 dev 切出自己的分支
```bash
# 组员 1 示例（换成你自己的分支名）
git checkout -b agent-m1-field-extractor
```
分支命名对照：

| 你是 | 分支名 |
|---|---|
| 组员 1（票据字段提取） | `agent-m1-field-extractor` |
| 组员 2（制度版本匹配） | `agent-m2-policy-matcher` |
| 组员 3（合规判定） | `agent-m3-compliance-judge` |
| 组员 4（补件提示） | `agent-m4-supplement-hint` |
| 组长 | `lead-<topic>` |

### 第 3 步：写代码、提交（commit）
```bash
git status                       # 看改了哪些文件
git add agents/agent1_field_extractor/   # 暂存指定文件/目录
# 或 git add .                   # 暂存全部改动（注意别把临时文件加进来）

git commit -m "feat(agent1): implement field extraction toolkit"
```
提交信息格式：`<type>(<scope>): <简短描述>`
- `feat` 新功能 / `fix` 修复 / `docs` 文档 / `test` 测试 / `refactor` 重构
- `scope`：`agent1`~`agent4` / `orchestrator` / `validator` / `audit` / `web` / `docs`

> 建议**小步多次提交**，每次提交只做一件事，方便回退和 Review。

### 第 4 步：推送分支到 GitHub
```bash
git push -u origin agent-m1-field-extractor
```
`-u` 只需第一次用，之后直接 `git push` 即可。

### 第 5 步：在 GitHub 上提 Pull Request
1. 打开仓库页面 → 点 **Pull requests** → **New pull request**；
2. **base** 选 `dev`，**compare** 选你的分支（如 `agent-m1-field-extractor`）；
3. 填标题和说明：做了什么、怎么测试、是否影响其他 Agent 的接口；
4. 点 **Create pull request**；
5. 请至少 1 位其他组员 Review；根据意见修改后继续 `git add` + `git commit` + `git push`，PR 会自动更新；
6. Review 通过后由组长或有权限者合并（推荐 **Squash and merge** 或 **Create a merge commit**）。

### 第 6 步：合并后清理
```bash
git checkout dev
git pull origin dev
git branch -d agent-m1-field-extractor      # 删除本地分支
# 远程分支可在 GitHub PR 页面点 "Delete branch"
```

---

## 3. 开发途中同步 dev（避免落后太多）

你的分支开发期间，别人可能已经合并了新代码到 `dev`。定期把 `dev` 合进自己的分支：

```bash
git checkout agent-m1-field-extractor
git fetch origin
git merge origin/dev
```
如果没有冲突，会生成一个合并提交；有冲突则按第 4 节处理。

---

## 4. 冲突怎么处理（最重要的一节）

**冲突原因**：你和别人改了同一个文件的同一处，或一方删除了另一方修改的文件。

### 4.1 发现冲突
`git merge` 或 `git pull` 时提示：
```text
CONFLICT (content): Merge conflict in skills/common.py
Automatic merge failed; fix conflicts and then commit the result.
```

### 4.2 查看冲突文件
```bash
git status          # 红色 "both modified" 就是冲突文件
```
打开冲突文件，会看到标记：
```text
<<<<<<< HEAD
（你当前分支的内容）
=======
（dev / 对方分支的内容）
>>>>>>> origin/dev
```

### 4.3 手动解决
1. 删除 `<<<<<<<`、`=======`、`>>>>>>>` 这几行标记；
2. 保留正确的最终内容（必要时和对方沟通，把两边的改动合理合并）；
3. 保存文件。

### 4.4 标记已解决并完成合并
```bash
git add skills/common.py      # 告诉 Git 这个文件已解决
git commit                    # 完成合并提交（可不改默认信息）
git push                      # 更新你的远程分支，PR 会自动刷新
```

### 4.5 冲突解决原则（本团队）
- **接口契约（`skills/common.py`、各 `agents/*/README.md`）以底座定义为准**，组员需要扩展接口时先在群里说一声，由组长统一改，避免大面积冲突。
- 每个人**只改自己 `agents/agent<你的编号>_*/` 目录**，不要动别人的目录和 `skills/`。
- 拿不准时**别硬覆盖**，先 `git status` 看清楚，再找组长/对方确认。

---

## 5. 常见错误与急救

| 场景 | 急救命令 |
|---|---|
| 改错了想撤销未暂存的改动 | `git restore <文件>` |
| 提交信息写错了（还没 push） | `git commit --amend -m "新信息"` |
| 手滑在 `dev` 上直接提交了 | 别 push！`git reset --soft HEAD~1` 后切到自己的分支重新 commit |
| 想看当前在哪个分支 | `git branch --show-current` |
| 想临时保存未完成的改动 | `git stash` / 回来 `git stash pop` |
| push 被拒绝（non-fast-forward） | 先 `git pull --rebase origin <分支>` 再 `git push`（或按第 3/4 节合并） |
| 误把大文件 / `__pycache__` 加进来 | 已在 `.gitignore` 忽略；若已提交需 `git rm --cached <文件>` |

---

## 6. 命令速查表

```bash
git status                        # 看状态
git branch -a                     # 看所有分支
git checkout dev                  # 切到 dev
git checkout -b <分支名>           # 从当前分支新建并切换
git add <文件> / git add .        # 暂存
git commit -m "type(scope): msg"  # 提交
git fetch origin                  # 拉取远程更新（不合并）
git pull origin dev               # 拉取并合并远程 dev
git merge origin/dev              # 把远程 dev 合进当前分支
git push -u origin <分支名>        # 首次推送
git push                          # 后续推送
git log --oneline --graph --all   # 图形化看提交历史
```

---

## 7. 四条铁律

1. **禁止直推 `main` / `dev`** —— 一切改动走 PR。
2. **先同步再动手** —— 开工前 `git checkout dev && git pull`。
3. **只改自己的目录** —— 底座接口找组长统一改。
4. **提交信息写清楚** —— `type(scope): 描述`，方便事后倒查。
