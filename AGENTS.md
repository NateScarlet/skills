# AGENTS.md

## Coding standards

Follow the coding and documentation guidelines specified in `CODING_STANDARDS.md`

- **Skill 目录：** 修改 skill 目录下的任何文件前，第一个工具调用必须是读取 `CODING_STANDARDS.md`，然后按其中的规范处理。

## Agent skills

### Issue tracker

Issues are tracked on GitHub. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five canonical labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout: `CONTEXT.md` + `docs/adr/` at repo root. See `docs/agents/domain.md`.

## Git 提交规则

- **提交路径必须等于编辑路径。** 所有编辑操作（Edit/Write）都记录实际修改的文件路径。`git commit` 时只操作这些路径所在的仓库，绝不根据 skill metadata 的 location 字段推断仓库位置。

  **为什么：** location 只是 skill 的声明位置，可能与实际编辑的仓库不一致；据此推断会把改动提交到错误的仓库，污染无关仓库的历史。

  - ✅ 依据 Edit/Write 记录的实际路径定位仓库后提交。
  - ❌ 因为 skill 元数据声称在某个 location，就把改动提交到那个 location 的仓库。
- workspace 内的文件修改（包括全局 skill 在 workspace 的副本）只提交到 workspace 的 git repo，不尝试提交到全局路径。
