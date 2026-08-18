# project-control

一个面向 Codex、Claude Code 和其他 Agent Skills 兼容 Coding Agent 的 repository-native 项目控制 Skill。

它不替代 Coding Agent 的探索、设计、编码和调试能力，而是为长期开发提供四个容易缺失的部分：持久目标、跨 Session 执行状态、可重跑证据和明确的完成 Gate。

```text
Agent   = Explore + Reason + Plan + Code + Debug
Control = Remember + Align + Reconcile + Verify + Gate
```

## 解决什么问题

- 长期迭代后项目目标逐渐漂移。
- 新需求静默污染当前工作范围。
- 一个 Milestone 完成后被误认为整个 Work 已完成。
- Session 切换后后续阶段、决策和发现丢失。
- 测试全绿，但行为、范围或架构仍未对齐。
- Agent 把仓库中的历史坏模式复制成新模式。
- 完成声明没有与具体 Git revision 和验证命令绑定。

## 核心机制

```text
TRIAGE
  -> CONTEXT SELECT
  -> RECONCILE
  -> CHANGE INTAKE
  -> DURABLE WORK
  -> EXECUTE / VERIFY
  -> GATE
  -> PERSIST
```

- **Fast / Standard / Full**：按风险选择流程重量。
- **PROJECT / SPEC / PLAN / ARCHITECTURE**：分别保存项目意图、行为契约、执行状态和架构约束。
- **STATUS**：可随时重新生成的 Dashboard，不是第二套事实源。
- **Evidence**：绑定验证定义、Acceptance Criteria、Git revision 和影响范围内容指纹。
- **Architecture lifecycle**：`Observed -> Candidate -> Confirmed -> Enforced`。
- **六维 Gate**：Functional、Regression、Scope、Architecture、Evidence、Continuity。

其中 `verify_work.py` 负责产生 Functional/Regression 所需的可重跑证据，`check_drift.py` 机械检查 Scope/Architecture/Evidence/Continuity 并约束状态转换；两者缺一不可。

## 仓库结构

```text
.
├── README.md
├── skills/
│   └── project-control/
│       ├── SKILL.md
│       ├── agents/openai.yaml
│       ├── assets/templates/
│       ├── references/
│       └── scripts/
├── tests/
└── evals/
```

真正安装给 Agent 的目录是 `skills/project-control/`。

## 运行要求

- Git
- Python 3.9 或更高版本
- 不需要第三方 Python 包

`verify_work.py` 会执行 `PLAN.md` 中明确声明的本地验证命令。命令使用 argv 数组并以 `shell=False` 运行；shell `-c`/`/c` 字符串会被拒绝。验证命令必须保持 repository state 只读，若命令改变 Git HEAD、dirty file set 或影响范围内容，验证会失败。

## 安装

本项目的 GitHub 仓库地址为 `Cuimc/project-control-skills`。

### 使用 Agent Skills CLI

支持 `skills` CLI 的环境可以直接安装：

```bash
npx skills add https://github.com/Cuimc/project-control-skills --skill project-control
```

安装到哪些 Agent、使用用户级还是项目级目录，由 CLI 的当前版本和交互选项决定。安装后确认目标目录中存在 `project-control/SKILL.md`。

CLI 说明：[skills CLI reference](https://www.skills.sh/docs/cli)

### Codex

Codex 当前从以下位置发现本地 Skill：

- 用户级：`~/.agents/skills/project-control/SKILL.md`
- 项目级：`<repo>/.agents/skills/project-control/SKILL.md`

可以直接让内置安装器从 GitHub 安装：

```text
$skill-installer install project-control from https://github.com/Cuimc/project-control-skills
```

也可以手动安装到用户级目录：

```bash
git clone https://github.com/Cuimc/project-control-skills.git ~/.local/share/project-control
mkdir -p ~/.agents/skills
ln -s ~/.local/share/project-control/skills/project-control ~/.agents/skills/project-control
```

项目级安装：

```bash
mkdir -p .agents/skills/project-control
cp -R /path/to/project-control/skills/project-control/. .agents/skills/project-control/
```

Codex 通常会自动发现新增 Skill；若未出现，重启 Codex。显式调用：

```text
$project-control initialize project control for this repository
$project-control reconcile the repository and resume the active Work
```

在 Codex CLI 或 IDE 中也可以运行 `/skills` 检查是否已发现。

Codex 官方说明：[Build skills](https://learn.chatgpt.com/docs/build-skills)

### Claude Code

Claude Code 当前从以下位置发现自定义 Skill：

- 用户级：`~/.claude/skills/project-control/SKILL.md`
- 项目级：`<repo>/.claude/skills/project-control/SKILL.md`

用户级安装可以复用同一份 Git clone：

```bash
git clone https://github.com/Cuimc/project-control-skills.git ~/.local/share/project-control
mkdir -p ~/.claude/skills
ln -s ~/.local/share/project-control/skills/project-control ~/.claude/skills/project-control
```

如果已经按 Codex 的步骤完成 clone，只执行后两行即可。

项目级安装：

```bash
mkdir -p .claude/skills/project-control
cp -R /path/to/project-control/skills/project-control/. .claude/skills/project-control/
```

显式调用：

```text
/project-control initialize project control for this repository
/project-control reconcile the repository and resume the active Work
```

Claude Code 会监视已存在的 Skill 目录；如果是在 Session 启动后首次创建顶层 Skill 目录，重启 Claude Code。

Claude Code 官方说明：[Extend Claude with skills](https://code.claude.com/docs/en/skills)

### 其他 Agent Skills 兼容 Agent

把 `skills/project-control/` 复制或链接到该 Agent 的 Skill discovery 目录，并确保目录结构为：

```text
<agent-skill-root>/project-control/SKILL.md
```

Skill 使用开放的 `SKILL.md + scripts + references + assets` 结构；不同 Agent 的显式调用语法和脚本权限可能不同，请以对应 Agent 的当前文档为准。

## 更新

如果采用上面的共享 clone + symlink 安装方式：

```bash
git -C ~/.local/share/project-control pull --ff-only
```

如果采用复制安装，更新源码后重新复制 `skills/project-control/`，并避免产生嵌套的 `project-control/project-control/` 目录。

## 快速开始

下文的 `<skill-dir>` 指本仓库中的 `skills/project-control/`，或安装后的 `project-control/` Skill 目录。

### 1. 初始化项目控制

显式调用 Skill，让 Agent 执行 Bootstrap。也可以手动运行：

```bash
python3 <skill-dir>/scripts/bootstrap_project.py \
  --repo /path/to/target-repository \
  --project-name "My Project"
```

生成：

```text
.project/
├── PROJECT.md
├── ARCHITECTURE.md
├── STATUS.md
├── work/
└── archive/bootstrap-<date>/BASELINE.md
```

Bootstrap 不会自动把代码模式声明为架构规范，也不会自动运行未知的构建或测试命令。

### 2. 创建或恢复 Work

Standard Work 使用：

```text
.project/work/<work-id>/PLAN.md
```

Full Work 额外使用：

```text
.project/work/<work-id>/SPEC.md
```

模板位于 `skills/project-control/assets/templates/`。

### 3. 检查当前现实

```bash
python3 <skill-dir>/scripts/inspect_project.py \
  --repo /path/to/target-repository \
  --format json
```

### 4. 运行验证并生成 Evidence

```bash
python3 <skill-dir>/scripts/verify_work.py \
  --repo /path/to/target-repository \
  --plan .project/work/<work-id>/PLAN.md \
  --format json
```

脚本只输出 Evidence，不会自动修改 PLAN。由 Agent 审查后把紧凑 Evidence 写回 PLAN。

默认只运行映射到当前 Active Milestone 的验证；显式 `--all` 才运行整个 Work 的验证集。

### 5. 检查 Drift 与完成条件

```bash
python3 <skill-dir>/scripts/check_drift.py \
  --repo /path/to/target-repository \
  --plan .project/work/<work-id>/PLAN.md \
  --transition milestone \
  --format json
```

最后一个 Milestone 完成后，先保持 Work 为 `active`，将所有 Milestone 置为 `done`，并把 `active_milestone`、`next` 置为 `null`，再执行 Work 预转换 Gate：

```bash
python3 <skill-dir>/scripts/check_drift.py \
  --repo /path/to/target-repository \
  --plan .project/work/<work-id>/PLAN.md \
  --transition work \
  --format json
```

只有 Gate 返回 `PASS` 后才能把 Work 改为 `done`。不带 `--transition` 时仅审计当前已持久化状态。

### 6. 重建 STATUS

```bash
python3 <skill-dir>/scripts/inspect_project.py \
  --repo /path/to/target-repository \
  --write-status
```

## 脚本退出码

| Code | 含义 |
|---|---|
| `0` | 操作或 Gate 通过 |
| `1` | 验证失败、状态过期、Drift 或需要决策 |
| `2` | 参数或 Project Control schema 无效 |
| `3` | Git 等必要环境能力不可用 |

## 安全边界

- 不自动 commit、push、merge 或切换分支。
- 不自动删除或覆盖已有 `.project/`。
- 不修改用户已有 dirty changes。
- 不访问网络。
- 不隐式通过 shell 解释 PLAN 命令，并拒绝 shell `-c`/`/c` 命令字符串。
- `inspect_project.py` 默认只读；只有显式 `--write-status` 会重建派生 STATUS。
- `verify_work.py` 和 `check_drift.py` 可能执行 PLAN/ARCHITECTURE 中明确声明的本地命令，应像审查项目脚本一样审查这些定义。

## 开发与验证

运行测试：

```bash
python3 -m unittest discover -s tests -v
```

验证 Skill 结构：

```bash
python3 /path/to/skill-creator/scripts/quick_validate.py skills/project-control
```

Eval case 位于 `evals/`，覆盖触发准确性、小改动不过度流程化、跨 Session 恢复、Scope 插入、Evidence 失效和 false DONE 等场景。

## 发布到 GitHub 前

- 确认安装示例仍指向 `Cuimc/project-control-skills`。
- 根据你的发布策略选择并添加 `LICENSE`；本仓库不预设许可证。
- 在仓库根目录运行单元测试和 Skill 结构验证。
- 确认 GitHub 仓库保留 `skills/project-control/` 这一层目录；安装目标是其中的 Skill，而不是整个仓库根目录。

## V1 边界

V1 不包含数据库、daemon、MCP runtime、Issue Tracker 双向同步、CI provider adapter、多 Active Work 并行控制或自动架构审美判断。只有真实使用证明某类确定性工作反复出现后，才应增加新的自动化。
